import copy
import hashlib
import importlib

import joblib
import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from cold_storage_ml.beef_training import (
    exposure_features, save_training_outputs, train_quality_model,
)
from cold_storage_ml.quality_inference import QualityModelUnavailable, QualityService

api = importlib.import_module("cold_storage_ml.app")


@pytest.fixture(scope="module")
def trained(tmp_path_factory):
    directory = tmp_path_factory.mktemp("quality")
    train = pd.DataFrame({
        "product_id": "beef", "series_id": "train", "minute": np.arange(1, 121),
        "temperature_c": np.linspace(30, 35, 120),
        "quality_class": np.repeat(["excellent", "good", "acceptable", "spoiled"], 30),
    })
    validation = train.assign(series_id="validation")
    bundle, report, predictions = train_quality_model(train, validation, "beef", {})
    save_training_outputs(bundle, report, predictions, directory, directory / "results")
    return directory / "quality_classifier.joblib", train


@pytest.fixture
def client(monkeypatch, trained):
    monkeypatch.setenv("QUALITY_ARTIFACT_PATH", str(trained[0]))
    api.get_quality_service.cache_clear()
    with TestClient(api.app) as client:
        yield client
    api.get_quality_service.cache_clear()


def request_body(trained, size=60):
    rows = trained[1].iloc[:size]
    return {
        "product_id": "beef", "storage_start_known": True,
        "history": rows[["minute", "temperature_c"]].to_dict("records"),
    }


def inference_events(collection):
    return [
        event for call in collection.insert_many.call_args_list for event in call.args[0]
        if event["source"] == "ml.predict_quality"
    ]


def test_saved_model_matches_shared_features_and_is_audited(client, trained, audit_collection):
    response = client.post("/api/v1/predictions/quality", json=request_body(trained))
    assert response.status_code == 200, response.text
    result = response.json()
    bundle = joblib.load(trained[0])
    expected_features = exposure_features(trained[1].iloc[:60]).iloc[[-1]]
    assert result["quality_class"] == bundle["model"].predict(expected_features)[0]
    assert result["observed_factors"] == expected_features.iloc[0].to_dict()
    assert result["model"]["version"] == hashlib.sha256(trained[0].read_bytes()).hexdigest()
    assert result["task"] == "quality_classification"
    assert "shelf_life_hours" not in result and "probability" not in result
    assert result["limitations"] and "not causal" in result["factor_note"]
    expected_flag = bundle["metadata"]["selected_minus_age_only_macro_f1"] <= 0
    assert ("AGE_ONLY_BASELINE_NOT_OUTPERFORMED" in result["flags"]) == expected_flag
    events = inference_events(audit_collection)
    assert len(events) == 1
    assert events[0]["eventType"] == "ML_INFERENCE_SUCCEEDED"
    assert events[0]["details"]["qualityClass"] == result["quality_class"]
    assert "history" not in events[0]["details"]
    assert "ML_THRESHOLD_WARNING" not in [event["eventType"] for event in events]


def test_readiness_lists_product_support_without_requiring_forecast_artifacts(client, trained):
    response = client.get("/api/v1/quality/ready")
    assert response.status_code == 200
    ready = response.json()
    assert ready["product_id"] == "beef"
    assert ready["maximum_history_minutes"] == 120
    assert ready["training_feature_ranges"] == joblib.load(trained[0])["metadata"]["training_feature_ranges"]
    assert client.get("/api/v1/health").status_code == 200


@pytest.mark.parametrize("changes", [
    {"product_id": "poultry"}, {"product_id": " beef "}, {"storage_start_known": False},
    {"interval_minutes": 5}, {"interval_minutes": True}, {"task": "remaining_shelf_life"},
    {"model_path": "untrusted.joblib"}, {"history": []},
])
def test_rejects_unsupported_request(client, trained, audit_collection, changes):
    body = {**request_body(trained), **changes}
    response = client.post("/api/v1/predictions/quality", json=body)
    assert response.status_code == 422, response.text
    event = inference_events(audit_collection)[-1]
    assert event["eventType"] == "ML_INFERENCE_FAILED"
    assert event["error"]["code"] == "HTTP_422"


@pytest.mark.parametrize("mutation", [
    "gap", "duplicate", "reverse", "truncated", "cold", "earlier_cold", "too_hot",
    "missing_temperature", "missing_start", "missing_product", "fractional_minute",
    "string_temperature", "label", "null",
])
def test_rejects_bad_history_and_training_features(client, trained, mutation):
    body = request_body(trained)
    history = body["history"]
    if mutation == "gap":
        del history[4]
    elif mutation == "duplicate":
        history[4]["minute"] = 4
    elif mutation == "reverse":
        history.reverse()
    elif mutation == "truncated":
        del history[0]
    elif mutation in ("cold", "too_hot"):
        history[-1]["temperature_c"] = 4 if mutation == "cold" else 45
    elif mutation == "earlier_cold":
        history[0]["temperature_c"] = 4
    elif mutation == "missing_temperature":
        del history[0]["temperature_c"]
    elif mutation == "missing_start":
        del body["storage_start_known"]
    elif mutation == "missing_product":
        del body["product_id"]
    elif mutation == "fractional_minute":
        history[0]["minute"] = 1.5
    elif mutation == "string_temperature":
        history[0]["temperature_c"] = "30"
    elif mutation == "label":
        history[0]["quality_class"] = "excellent"
    elif mutation == "null":
        history[0]["temperature_c"] = None
    response = client.post("/api/v1/predictions/quality", json=body)
    assert response.status_code == 422, response.text


@pytest.mark.parametrize("value", ["NaN", "Infinity", "-Infinity"])
def test_rejects_nonfinite_temperatures(client, value):
    body = ('{"product_id":"beef","storage_start_known":true,'
            '"history":[{"minute":1,"temperature_c":' + value + '}]}')
    # Nonstandard JSON numbers are rejected either by JSON decoding or validation.
    response = client.post("/api/v1/predictions/quality", content=body,
                           headers={"content-type": "application/json"})
    assert response.status_code == 422


def test_rejects_age_extrapolation_and_cumulative_exposure_extrapolation(client, trained):
    body = request_body(trained, size=120)
    body["history"].append({"minute": 121, "temperature_c": 35})
    response = client.post("/api/v1/predictions/quality", json=body)
    assert response.status_code == 422 and "duration" in response.json()["detail"]
    body = request_body(trained, size=120)
    for row in body["history"]:
        row["temperature_c"] = 35
    response = client.post("/api/v1/predictions/quality", json=body)
    assert response.status_code == 422 and "range" in response.json()["detail"]


@pytest.mark.parametrize("kind", ["missing", "corrupt", "legacy", "runtime", "features",
                                 "classes", "task", "range", "model_identity"])
def test_unavailable_artifact_returns_503_and_failed_audit(
        client, trained, tmp_path, monkeypatch, audit_collection, kind):
    path = tmp_path / "model.joblib"
    if kind == "corrupt":
        path.write_bytes(b"not a joblib model")
    elif kind != "missing":
        bundle = joblib.load(trained[0])
        metadata = bundle["metadata"]
        if kind == "legacy":
            del metadata["training_feature_ranges"]
        elif kind == "runtime":
            metadata["runtime"]["scikit-learn"] = "0.0.0"
        elif kind == "features":
            metadata["feature_columns"] = list(reversed(metadata["feature_columns"]))
        elif kind == "classes":
            metadata["class_labels"] = ["safe", "unsafe"]
        elif kind == "task":
            metadata["task"] = "shelf_life_regression"
        elif kind == "range":
            metadata["training_feature_ranges"]["elapsed_minutes"] = [1, float("inf")]
        elif kind == "model_identity":
            metadata["selected_model"] = (
                "random_forest" if metadata["selected_model"] == "logistic_regression"
                else "logistic_regression")
        joblib.dump(bundle, path)
    monkeypatch.setenv("QUALITY_ARTIFACT_PATH", str(path))
    assert client.get("/api/v1/quality/ready").status_code == 503
    response = client.post("/api/v1/predictions/quality", json=request_body(trained))
    assert response.status_code == 503, response.text
    event = inference_events(audit_collection)[-1]
    assert event["eventType"] == "ML_INFERENCE_FAILED"
    assert event["error"]["code"] == "HTTP_503"


@pytest.mark.parametrize("output", [None, np.array([]), np.array(["unknown"]),
                                  np.array([["good"]]), np.array(["good", "spoiled"])])
def test_malformed_estimator_output_is_not_a_prediction(client, trained, monkeypatch, output):
    service = api.get_quality_service()
    monkeypatch.setattr(service.model, "predict", lambda features: output)
    response = client.post("/api/v1/predictions/quality", json=request_body(trained))
    assert response.status_code == 500
    assert "quality_class" not in response.json()


def test_estimator_failure_is_not_reported_as_invalid_user_input(
        client, trained, monkeypatch, audit_collection):
    def broken(features):
        raise ValueError("invalid estimator state")
    monkeypatch.setattr(api.get_quality_service().model, "predict", broken)
    response = client.post("/api/v1/predictions/quality", json=request_body(trained))
    assert response.status_code == 500
    assert inference_events(audit_collection)[-1]["error"]["code"] == "HTTP_500"


def test_metadata_cannot_override_actual_estimator_features(trained, tmp_path):
    bundle = copy.deepcopy(joblib.load(trained[0]))
    # A legitimate fitted model with a different input contract must not load.
    model = bundle["model"]
    if hasattr(model, "steps"):
        model[0].feature_names_in_ = np.array(["wrong"] * 5)
    else:
        model.feature_names_in_ = np.array(["wrong"] * 5)
    path = tmp_path / "wrong_features.joblib"
    joblib.dump(bundle, path)
    with pytest.raises(QualityModelUnavailable, match="features"):
        QualityService(path)
