"""Offline, single-product quality classification with causal exposure features."""
from __future__ import annotations

import hashlib
import json
import platform
from importlib.metadata import version
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from cold_storage_ml.beef_baseline import CLASSES, classification_metrics, evaluate_majority

FEATURE_COLUMNS = [
    "elapsed_minutes", "temperature_c", "mean_temperature_c",
    "peak_temperature_c", "degree_hours_above_4c",
]
REQUIRED_COLUMNS = ["product_id", "series_id", "minute", "temperature_c", "quality_class"]


def validate_data(frame: pd.DataFrame, product_id: str) -> pd.DataFrame:
    if not product_id.strip() or product_id != product_id.strip() or len(product_id) > 128:
        raise ValueError("Product ID must be nonempty, unpadded, and at most 128 characters")
    missing = set(REQUIRED_COLUMNS) - set(frame.columns)
    if missing:
        raise ValueError(f"Missing training columns: {sorted(missing)}")
    data = frame[REQUIRED_COLUMNS].copy()
    if data.empty or data.isna().any().any():
        raise ValueError("Training data cannot be empty or contain missing required values")
    if not data["product_id"].eq(product_id).all():
        raise ValueError("Each training run must contain exactly the requested product ID")
    if not data["quality_class"].isin(CLASSES).all():
        raise ValueError(f"Quality classes must be chosen from {CLASSES}")
    if not data["series_id"].map(
        lambda value: isinstance(value, str) and bool(value.strip()) and value == value.strip()
    ).all():
        raise ValueError("Series IDs must be nonempty unpadded strings")
    for column in ("minute", "temperature_c"):
        data[column] = pd.to_numeric(data[column], errors="raise")
        if not np.isfinite(data[column]).all():
            raise ValueError(f"{column} must be finite")
    if not data["temperature_c"].between(-40, 80).all():
        raise ValueError("Temperature must be Celsius in the supported input range -40 to 80")
    for series, rows in data.groupby("series_id"):
        if not np.array_equal(rows["minute"].to_numpy(), np.arange(1, len(rows) + 1)):
            raise ValueError(f"{series}: minutes must be consecutive from 1, beginning at storage start")
    return data.reset_index(drop=True)


def exposure_features(data: pd.DataFrame) -> pd.DataFrame:
    """Each row is one completed minute from a known storage start."""
    features = pd.DataFrame(index=data.index, columns=FEATURE_COLUMNS, dtype=float)
    for _, rows in data.groupby("series_id", sort=False):
        temperature = rows["temperature_c"]
        features.loc[rows.index, "elapsed_minutes"] = rows["minute"]
        features.loc[rows.index, "temperature_c"] = temperature
        features.loc[rows.index, "mean_temperature_c"] = temperature.expanding().mean()
        features.loc[rows.index, "peak_temperature_c"] = temperature.cummax()
        features.loc[rows.index, "degree_hours_above_4c"] = (temperature - 4).clip(lower=0).cumsum() / 60
    return features


def train_quality_model(train: pd.DataFrame, validation: pd.DataFrame,
                        product_id: str, provenance: dict) -> tuple[dict, dict, pd.DataFrame]:
    train = validate_data(train, product_id)
    validation = validate_data(validation, product_id)
    if set(train["series_id"]) & set(validation["series_id"]):
        raise ValueError("Training and validation series must be disjoint")
    if train["quality_class"].nunique() < 2:
        raise ValueError("Training requires at least two observed quality classes")
    xtrain, xvalidation = exposure_features(train), exposure_features(validation)
    models = {
        "logistic_regression": make_pipeline(
            StandardScaler(), LogisticRegression(max_iter=2000, random_state=42)),
        "random_forest": RandomForestClassifier(
            n_estimators=100, max_depth=8, min_samples_leaf=30, random_state=42, n_jobs=1),
    }
    results = {}
    predictions = validation[["product_id", "series_id", "minute", "quality_class"]].copy()
    for name, model in models.items():
        model.fit(xtrain, train["quality_class"])
        predicted = model.predict(xvalidation)
        results[name] = classification_metrics(validation["quality_class"], predicted)
        predictions[name] = predicted
    age_only = RandomForestClassifier(
        n_estimators=100, max_depth=8, min_samples_leaf=30, random_state=42, n_jobs=1)
    age_only.fit(xtrain[["elapsed_minutes"]], train["quality_class"])
    age_metrics = classification_metrics(
        validation["quality_class"], age_only.predict(xvalidation[["elapsed_minutes"]]))
    selected = min(models, key=lambda name: (-results[name]["macro_f1"], -results[name]["accuracy"], name))
    baseline = evaluate_majority(
        train.rename(columns={"quality_class": "class"}),
        validation.rename(columns={"quality_class": "class"}),
    )
    runtimes = {"python": platform.python_version(),
                **{name: version(name) for name in ("numpy", "pandas", "scikit-learn", "joblib")}}
    limitations = [
        "Experimental product-specific quality classifier, not remaining shelf life or food safety.",
        "Requires complete one-minute Celsius history from a known storage start.",
        "Validation-based model selection is exploratory, not held-out test performance.",
        "Age-only performance must be considered: label timing may dominate exposure signals.",
        "Observed training temperature support does not establish accuracy on new products or cold storage.",
        "Source label measurement/assignment methodology has not been independently validated.",
        "No calibrated probability or justified confidence interval is provided.",
    ]
    report = {
        "schema_version": 1, "task": "product_quality_classification", "product_id": product_id,
        "runtime": runtimes, "random_seed": 42, "cpu_jobs": 1,
        "train_series": sorted(train["series_id"].unique()),
        "validation_series": sorted(validation["series_id"].unique()),
        "train_rows": len(train), "validation_rows": len(validation),
        "feature_columns": FEATURE_COLUMNS, "class_labels": CLASSES,
        "input_schema_version": 1,
        "interval_minutes": 1,
        "training_feature_ranges": {
            column: [float(xtrain[column].min()), float(xtrain[column].max())]
            for column in FEATURE_COLUMNS
        },
        "feature_policy": "causal one-minute exposure including current bin; no gas sensors, TVC, or labels",
        "training_temperature_range_c": [float(train["temperature_c"].min()),
                                          float(train["temperature_c"].max())],
        "provenance": provenance, "majority_baseline": baseline,
        "age_only_random_forest": age_metrics, "models": results,
        "model_configuration": {
            "logistic_regression": {
                "scaler": "StandardScaler, fitted on training only",
                "estimator": models["logistic_regression"][-1].get_params(),
            },
            "random_forest": models["random_forest"].get_params(),
            "age_only_random_forest": age_only.get_params(),
        },
        "selected_model": selected,
        "selection_rule": "highest validation macro F1, then accuracy, then model name",
        "selected_minus_baseline_macro_f1": results[selected]["macro_f1"] - baseline["macro_f1"],
        "selected_minus_age_only_macro_f1": results[selected]["macro_f1"] - age_metrics["macro_f1"],
        "limitations": limitations,
    }
    bundle = {
        "model": models[selected], "metadata": report,
    }
    return bundle, report, predictions


def load_training_csv(path: Path) -> tuple[pd.DataFrame, dict]:
    content = path.read_bytes()
    # Keep identifiers as strings even when a dataset uses numeric-looking IDs.
    frame = pd.read_csv(path, dtype={"product_id": str, "series_id": str})
    return frame, {"filename": path.name, "sha256": hashlib.sha256(content).hexdigest()}


def save_training_outputs(bundle: dict, report: dict, predictions: pd.DataFrame,
                          artifact_dir: Path, results_dir: Path) -> None:
    artifact_dir.mkdir(parents=True, exist_ok=True)
    results_dir.mkdir(parents=True, exist_ok=True)
    artifact = artifact_dir / "quality_classifier.joblib"
    joblib.dump(bundle, artifact)
    restored = joblib.load(artifact)  # Only reload the trusted artifact just created.
    if restored["metadata"]["product_id"] != report["product_id"]:
        raise ValueError("Saved artifact product metadata does not match training")
    (results_dir / "validation_metrics.json").write_text(
        json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    predictions.to_csv(results_dir / "validation_predictions.csv", index=False)
