import json
import subprocess
import sys
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import pytest

from cold_storage_ml.beef_training import (
    FEATURE_COLUMNS, exposure_features, load_training_csv, save_training_outputs,
    train_quality_model, validate_data,
)


def series(name="A", size=120):
    return pd.DataFrame({
        "product_id": "beef", "series_id": name, "minute": np.arange(1, size + 1),
        "temperature_c": np.linspace(30, 35, size),
        "quality_class": ["excellent", "good", "acceptable", "spoiled"] * (size // 4),
    })


def test_exposure_is_causal_grouped_and_excludes_labels_and_gas():
    original = pd.concat([series("A"), series("B")], ignore_index=True)
    original["TVC"] = 999
    original["MQ135"] = -999
    data = validate_data(original, "beef")
    features = exposure_features(data)
    changed = data.copy()
    changed.loc[60:119, "temperature_c"] = 70
    changed["quality_class"] = "spoiled"
    pd.testing.assert_frame_equal(features.iloc[:60], exposure_features(changed).iloc[:60])
    assert features.iloc[0]["elapsed_minutes"] == 1
    assert features.iloc[0]["degree_hours_above_4c"] == pytest.approx(26 / 60)
    assert features.iloc[120]["degree_hours_above_4c"] == pytest.approx(26 / 60)
    assert list(features.columns) == FEATURE_COLUMNS
    assert "TVC" not in data and "MQ135" not in data


@pytest.mark.parametrize("column,value", [
    ("temperature_c", float("nan")), ("temperature_c", float("inf")),
    ("temperature_c", 81), ("minute", 1.5), ("quality_class", "unknown"),
    ("product_id", "poultry"), ("series_id", " "),
])
def test_rejects_invalid_training_rows(column, value):
    data = series()
    if column == "minute":
        data[column] = data[column].astype(float)
    data.loc[0, column] = value
    with pytest.raises(ValueError):
        validate_data(data, "beef")


def test_rejects_gaps_duplicate_minutes_and_non_starting_history():
    for data in (series().drop(index=3), series().iloc[::-1], series().iloc[1:]):
        with pytest.raises(ValueError, match="consecutive"):
            validate_data(data, "beef")


def test_training_rejects_product_identifiers_too_long_for_serving():
    product_id = "b" * 129
    with pytest.raises(ValueError, match="128"):
        validate_data(series().assign(product_id=product_id), product_id)


def test_rejects_leaking_batches_and_single_training_class():
    with pytest.raises(ValueError, match="disjoint"):
        train_quality_model(series(), series(), "beef", {})
    train = series()
    train["quality_class"] = "good"
    with pytest.raises(ValueError, match="two"):
        train_quality_model(train, series("B"), "beef", {})


def test_training_roundtrip_and_scaler_fit_train_only(tmp_path):
    train, validation = series(), series("B")
    validation["temperature_c"] += 10
    bundle, report, predictions = train_quality_model(train, validation, "beef", {"source": "fixture"})
    assert report["feature_columns"] == FEATURE_COLUMNS
    assert set(report["models"]) == {"logistic_regression", "random_forest"}
    assert report["train_series"] == ["A"] and report["validation_series"] == ["B"]
    assert set(predictions["quality_class"]) == {"excellent", "good", "acceptable", "spoiled"}
    save_training_outputs(bundle, report, predictions, tmp_path / "artifacts", tmp_path / "results")
    restored = joblib.load(tmp_path / "artifacts" / "quality_classifier.joblib")
    features = exposure_features(validate_data(validation, "beef"))
    np.testing.assert_array_equal(restored["model"].predict(features), bundle["model"].predict(features))
    assert json.loads((tmp_path / "results" / "validation_metrics.json").read_text())["product_id"] == "beef"
    if report["selected_model"] == "logistic_regression":
        expected = exposure_features(validate_data(train, "beef")).mean().to_numpy()
        np.testing.assert_allclose(bundle["model"][0].mean_, expected)


def test_new_product_csv_keeps_identifiers_and_records_hash(tmp_path):
    data = series()
    data["product_id"] = "001"
    data["series_id"] = "002"
    path = tmp_path / "new_product.csv"
    data.to_csv(path, index=False)
    frame, provenance = load_training_csv(path)
    assert validate_data(frame, "001")["series_id"].unique().tolist() == ["002"]
    assert len(provenance["sha256"]) == 64


def test_generic_training_cli_and_existing_run_protection(tmp_path):
    train, validation = series(), series("B")
    for frame in (train, validation):
        frame["product_id"] = "example_product"
    train_path, validation_path = tmp_path / "train.csv", tmp_path / "validation.csv"
    train.to_csv(train_path, index=False)
    validation.to_csv(validation_path, index=False)
    script = Path(__file__).resolve().parents[1] / "scripts" / "train_product_quality.py"
    command = [
        sys.executable, str(script), "--train-csv", str(train_path),
        "--validation-csv", str(validation_path), "--product-id", "example_product",
        "--artifact-dir", str(tmp_path / "artifacts"), "--results-dir", str(tmp_path / "results"),
    ]
    result = subprocess.run(command, capture_output=True, text=True, check=True)
    assert json.loads(result.stdout)["product_id"] == "example_product"
    assert (tmp_path / "artifacts" / "quality_classifier.joblib").is_file()
    repeated = subprocess.run(command, capture_output=True, text=True)
    assert repeated.returncode != 0
    assert "Output already exists" in repeated.stderr
