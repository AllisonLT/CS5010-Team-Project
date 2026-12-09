import hashlib
import importlib
import json
import subprocess
import sys
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import joblib
import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from cold_storage_ml import beef_baseline
from cold_storage_ml.beef_remaining_life import (
    ARTIFACT_FILENAME, FUTURE_ASSUMPTION, evaluate_final_test,
    remaining_targets, save_remaining_outputs, train_remaining_life,
)
from cold_storage_ml.beef_training import exposure_features
from cold_storage_ml.remaining_life_inference import RemainingLifeRequest, RemainingLifeService

api = importlib.import_module("cold_storage_ml.app")


def cut(name, event=81, size=120):
    minute = np.arange(1, size + 1)
    return pd.DataFrame({
        "product_id": "beef", "series_id": name, "minute": minute,
        "temperature_c": np.linspace(30, 35, size),
        "quality_class": np.where(minute < event, "acceptable", "spoiled"),
    })


@pytest.fixture(scope="module")
def trained(tmp_path_factory):
    directory = tmp_path_factory.mktemp("remaining_time")
    train = pd.concat([cut("TS1", 71), cut("TS2", 81), cut("TS3", 91)], ignore_index=True)
    bundle, report, predictions = train_remaining_life(train, cut("TS4"), {"source": "fixture"})
    save_remaining_outputs(bundle, report, predictions, directory, directory / "results")
    return directory / ARTIFACT_FILENAME, train


@pytest.fixture
def client(monkeypatch, trained):
    monkeypatch.setenv("BEEF_REMAINING_LIFE_ARTIFACT_PATH", str(trained[0]))
    api.get_remaining_life_service.cache_clear()
    with TestClient(api.app) as client:
        yield client
    api.get_remaining_life_service.cache_clear()


def body(size=60):
    return {
        "product_id": "beef", "storage_start_known": True,
        "history": cut("request").iloc[:size][["minute", "temperature_c"]].to_dict("records"),
    }


def test_target_is_time_to_label_boundary_and_zero_after_event():
    data = pd.concat([cut("TS1", event=61), cut("TS2", event=91)], ignore_index=True)
    target, events = remaining_targets(data)
    assert target.iloc[0] == 1
    assert target.iloc[59] == pytest.approx(1 / 60)
    assert target.iloc[60] == 0 and target.iloc[119] == 0
    assert target.iloc[120] == 1.5
    assert [row["first_spoiled_minute"] for row in events] == [61, 91]
    assert "remaining_hours" not in exposure_features(data)
    assert "quality_class" not in exposure_features(data)


@pytest.mark.parametrize("kind", ["right_censored", "initially_spoiled", "reversal", "overlap"])
def test_rejects_ambiguous_events_or_leaking_cuts(kind):
    train, validation = cut("TS1"), cut("TS4")
    if kind == "right_censored":
        train["quality_class"] = "acceptable"
    elif kind == "initially_spoiled":
        train["quality_class"] = "spoiled"
    elif kind == "reversal":
        train.loc[110, "quality_class"] = "acceptable"
    else:
        validation["series_id"] = "TS1"
    with pytest.raises(ValueError):
        train_remaining_life(train, validation, {})


def test_saved_model_uses_training_only_and_final_test_cannot_change_selection(trained):
    bundle = joblib.load(trained[0])
    metadata = bundle["metadata"]
    assert metadata["train_series"] == ["TS1", "TS2", "TS3"]
    assert metadata["validation_series"] == ["TS4"]
    assert metadata["median_event_countdown"]["training_median_spoilage_minute"] == 81
    expected = min(metadata["models"], key=lambda name: (
        metadata["models"][name]["before_spoiled_label"]["mae_hours"],
        metadata["models"][name]["all_minutes"]["rmse_hours"], name,
    ))
    assert metadata["selected_model"] == expected
    before_bytes = joblib.hash(bundle)
    report, predictions = evaluate_final_test(bundle, cut("TS5"))
    assert report["selected_model"] == metadata["selected_model"]
    assert report["selected_model_metrics"]["before_spoiled_label"]["rows"] == 80
    assert report["test_used_for_training_or_selection"] is False
    assert len(predictions) == 120
    assert joblib.hash(bundle) == before_bytes
    with pytest.raises(ValueError, match="TS5"):
        evaluate_final_test(bundle, cut("TS4"))


def test_final_evaluation_reports_extrapolation_without_discarding_rows(trained):
    test = cut("TS5")
    test["temperature_c"] = 4
    report, predictions = evaluate_final_test(joblib.load(trained[0]), test)
    assert report["rows_outside_training_feature_bounds"] == 120
    assert report["selected_model_metrics"]["all_minutes"]["rows"] == 120
    assert predictions["outside_training_feature_bounds"].all()


def test_validation_events_do_not_change_fitted_weights_or_preprocessing():
    train = cut("TS1")
    first, _, _ = train_remaining_life(train, cut("TS4", 71), {})
    second, _, _ = train_remaining_life(train, cut("TS4", 101), {})
    features = exposure_features(cut("request")).iloc[[0, 59, 119]]
    np.testing.assert_array_equal(
        first["age_only_model"].predict(features),
        second["age_only_model"].predict(features),
    )
    for bundle in (first, second):
        if bundle["metadata"]["selected_model"] == "ridge":
            np.testing.assert_allclose(
                bundle["model"][0].mean_, exposure_features(train).mean().to_numpy())
    assert first["metadata"]["training_feature_ranges"] == second["metadata"]["training_feature_ranges"]


def test_remaining_api_matches_artifact_and_records_no_raw_history(client, trained, audit_collection):
    response = client.post("/api/v1/predictions/remaining-life", json=body())
    assert response.status_code == 200, response.text
    result = response.json()
    model = joblib.load(trained[0])["model"]
    features = exposure_features(cut("request").iloc[:60]).iloc[[-1]]
    expected = max(0, float(model.predict(features)[0]))
    assert result["estimated_hours_to_spoiled_label"] == pytest.approx(expected)
    assert result["future_assumption"] == FUTURE_ASSUMPTION
    assert result["target_unit"] == "hours"
    assert result["active_predictors"] == joblib.load(trained[0])["metadata"]["active_predictors"]
    assert result["observed_factors"] == features.iloc[0].to_dict()
    assert "EXPERIMENTAL_FIVE_CUT_DATASET" in result["flags"]
    assert "remaining_shelf_life_hours" not in result
    events = [event for call in audit_collection.insert_many.call_args_list for event in call.args[0]
              if event["source"] == "ml.predict_remaining_life"]
    assert events[-1]["eventType"] == "ML_INFERENCE_SUCCEEDED"
    assert "history" not in events[-1]["details"]
    ready = client.get("/api/v1/remaining-life/ready")
    assert ready.status_code == 200 and ready.json()["target_unit"] == "hours"


@pytest.mark.parametrize("changes", [
    {"product_id": "poultry"}, {"storage_start_known": False},
    {"future_temperature_c": 4}, {"future_assumption": "constant_4c"},
    {"task": "quality_classification"}, {"quality_class": "spoiled"},
    {"history": [{"minute": 2, "temperature_c": 31}]},
    {"history": [{"minute": 1, "temperature_c": 4}]},
    {"history": [{"minute": 1, "temperature_c": None}]},
])
def test_remaining_api_rejects_unsupported_predictions(client, changes, audit_collection):
    response = client.post("/api/v1/predictions/remaining-life", json={**body(), **changes})
    assert response.status_code == 422, response.text
    events = [event for call in audit_collection.insert_many.call_args_list for event in call.args[0]
              if event["source"] == "ml.predict_remaining_life"]
    assert events[-1]["eventType"] == "ML_INFERENCE_FAILED"


def test_nonfinite_body_is_a_serializable_422(client):
    response = client.post(
        "/api/v1/predictions/remaining-life",
        content='{"product_id":"beef","storage_start_known":true,'
                '"history":[{"minute":1,"temperature_c":NaN}]}',
        headers={"content-type": "application/json"},
    )
    assert response.status_code == 422


@pytest.mark.parametrize("kind", ["missing", "corrupt", "wrong_target", "classifier"])
def test_remaining_api_refuses_unavailable_or_wrong_model(
        client, trained, tmp_path, monkeypatch, kind):
    path = tmp_path / "model.joblib"
    if kind == "corrupt":
        path.write_bytes(b"bad pickle")
    elif kind == "wrong_target":
        bundle = joblib.load(trained[0])
        bundle["metadata"]["target_definition"] = "guessed shelf life"
        joblib.dump(bundle, path)
    elif kind == "classifier":
        bundle = joblib.load(trained[0])
        bundle["metadata"]["task"] = "product_quality_classification"
        joblib.dump(bundle, path)
    monkeypatch.setenv("BEEF_REMAINING_LIFE_ARTIFACT_PATH", str(path))
    assert client.get("/api/v1/remaining-life/ready").status_code == 503
    assert client.post("/api/v1/predictions/remaining-life", json=body()).status_code == 503


@pytest.mark.parametrize("value", [np.array([np.nan]), np.array([np.inf]),
                                  np.array(["three"]), np.array([1j]), np.array([])])
def test_invalid_regression_output_is_not_returned(client, monkeypatch, value):
    service = api.get_remaining_life_service()
    monkeypatch.setattr(service.model, "predict", lambda features: value)
    assert client.post("/api/v1/predictions/remaining-life", json=body()).status_code == 500


def test_training_and_serving_use_identical_nonnegative_postprocessing(trained, monkeypatch):
    service = RemainingLifeService(trained[0])
    monkeypatch.setattr(service.model, "predict", lambda features: np.array([-0.5]))
    result = service.predict(RemainingLifeRequest.model_validate(body()))
    assert result["estimated_hours_to_spoiled_label"] == 0
    assert "NONNEGATIVE_FLOOR_APPLIED" in result["flags"]


def test_archive_training_never_parses_ts5_and_final_test_only_parses_ts5(tmp_path, monkeypatch):
    content = BytesIO()
    with ZipFile(content, "w") as archive:
        for i in range(1, 6):
            frame = cut(f"TS{i}")
            frame = frame.rename(columns={"temperature_c": "Temperature", "quality_class": "class"})
            frame["TVC"], frame["Humidity"] = 5, 70
            archive.writestr(f"TS{i}.csv", frame.drop(columns=["product_id", "series_id"]).to_csv(index=False))
    path = tmp_path / "beef.zip"
    path.write_bytes(content.getvalue())
    monkeypatch.setattr(beef_baseline, "ARCHIVE_SHA256", hashlib.sha256(path.read_bytes()).hexdigest())
    calls = []
    original = beef_baseline.load_series

    def tracking(data, name):
        calls.append(name)
        return original(data, name)

    monkeypatch.setattr(beef_baseline, "load_series", tracking)
    beef_baseline.load_development_series(path)
    assert calls == ["TS1", "TS2", "TS3", "TS4"]
    calls.clear()
    beef_baseline.load_dataset_series(path, ("TS5",))
    assert calls == ["TS5"]


def test_cli_refuses_existing_outputs_before_reading_any_archive(trained, tmp_path):
    scripts = Path(__file__).resolve().parents[1] / "scripts"
    artifact_dir = tmp_path / "artifact"
    artifact_dir.mkdir()
    (artifact_dir / ARTIFACT_FILENAME).write_bytes(trained[0].read_bytes())
    command = [sys.executable, str(scripts / "train_beef_remaining_life.py"),
               "--beef-archive", str(tmp_path / "does_not_exist.zip"),
               "--artifact-dir", str(artifact_dir), "--results-dir", str(tmp_path / "results")]
    result = subprocess.run(command, capture_output=True, text=True)
    assert result.returncode != 0 and "Output already exists" in result.stderr
    results_dir = tmp_path / "test"
    results_dir.mkdir()
    (results_dir / "test_metrics.json").write_text(json.dumps({}))
    command = [sys.executable, str(scripts / "evaluate_beef_remaining_life.py"),
               "--beef-archive", str(tmp_path / "does_not_exist.zip"),
               "--artifact-path", str(trained[0]), "--results-dir", str(results_dir)]
    result = subprocess.run(command, capture_output=True, text=True)
    assert result.returncode != 0 and "do not repeatedly evaluate" in result.stderr
