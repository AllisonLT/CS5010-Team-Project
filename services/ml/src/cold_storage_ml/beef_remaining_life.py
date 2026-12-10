"""Experimental remaining hours to the beef dataset's first spoiled label."""
from __future__ import annotations

import json
import platform
from importlib.metadata import version
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestRegressor
from sklearn.compose import ColumnTransformer
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from cold_storage_ml.beef_training import FEATURE_COLUMNS, exposure_features, validate_data

TASK = "beef_time_to_spoiled_label"
TARGET_DEFINITION = "max(0, first_spoiled_minute - minute) / 60"
FUTURE_ASSUMPTION = "continuation_similar_to_observed_warm_ambient_experiments"
ARTIFACT_FILENAME = "remaining_life_regressor.joblib"


def canonical_beef(frame: pd.DataFrame) -> pd.DataFrame:
    data = frame.rename(columns={"Temperature": "temperature_c", "class": "quality_class"}).copy()
    data["product_id"] = "beef"
    return validate_data(data, "beef")


def remaining_targets(data: pd.DataFrame) -> tuple[pd.Series, list[dict]]:
    data = validate_data(data, "beef")
    target = pd.Series(index=data.index, dtype=float, name="remaining_hours")
    events = []
    for series, rows in data.groupby("series_id", sort=False):
        spoiled = rows["quality_class"].eq("spoiled")
        if not spoiled.any():
            raise ValueError(f"{series}: right-censored series has no observed spoiled label")
        if spoiled.iloc[0]:
            raise ValueError(f"{series}: initially spoiled series has an unknown earlier event")
        first = int(rows.loc[spoiled, "minute"].iloc[0])
        if not rows.loc[rows["minute"].ge(first), "quality_class"].eq("spoiled").all():
            raise ValueError(f"{series}: spoiled label reverses; an absorbing event is required")
        target.loc[rows.index] = np.maximum(0, first - rows["minute"]) / 60
        events.append({"series_id": series, "first_spoiled_minute": first,
                       "recorded_minutes": len(rows), "event_observed": True})
    return target, events


def nonnegative_predictions(model, features: pd.DataFrame) -> np.ndarray:
    predicted = np.asarray(model.predict(features))
    if (predicted.shape != (len(features),) or predicted.dtype.kind not in "fiu"
            or not np.isfinite(predicted).all()):
        raise ValueError("Remaining-time estimator produced invalid numeric predictions")
    return np.maximum(0, predicted)


def regression_metrics(data: pd.DataFrame, actual: pd.Series, predicted: np.ndarray) -> dict:
    def errors(y, p):
        delta = np.asarray(p) - np.asarray(y)
        return {"rows": len(delta), "mae_hours": float(np.abs(delta).mean()),
                "rmse_hours": float(np.sqrt(np.square(delta).mean()))}

    before = actual.to_numpy() > 0
    result = {
        "all_minutes": errors(actual, predicted),
        "before_spoiled_label": errors(actual[before], predicted[before]),
        "at_or_after_spoiled_label": errors(actual[~before], predicted[~before]),
        "per_series": {},
    }
    for series, rows in data.groupby("series_id"):
        indices = rows.index.to_numpy()
        early = actual.loc[indices].to_numpy() > 0
        result["per_series"][series] = {
            "all_minutes": errors(actual.loc[indices], predicted[indices]),
            "before_spoiled_label": errors(actual.loc[indices][early], predicted[indices][early]),
        }
    result["macro_series_mae_hours"] = float(np.mean([
        metrics["all_minutes"]["mae_hours"] for metrics in result["per_series"].values()
    ]))
    return result


def train_remaining_life(train: pd.DataFrame, validation: pd.DataFrame,
                         provenance: dict) -> tuple[dict, dict, pd.DataFrame]:
    train, validation = validate_data(train, "beef"), validate_data(validation, "beef")
    if set(train["series_id"]) & set(validation["series_id"]):
        raise ValueError("Training and validation cuts must be disjoint")
    ytrain, train_events = remaining_targets(train)
    yvalidation, validation_events = remaining_targets(validation)
    xtrain, xvalidation = exposure_features(train), exposure_features(validation)
    forest_parameters = {
        "n_estimators": 100, "max_depth": 8, "min_samples_leaf": 30,
        "random_state": 42, "n_jobs": 1,
    }
    models = {
        "ridge": make_pipeline(StandardScaler(), Ridge(alpha=1.0, solver="svd")),
        "random_forest": RandomForestRegressor(**forest_parameters),
        "age_only_random_forest": make_pipeline(
            ColumnTransformer(
                [("age", "passthrough", ["elapsed_minutes"])], remainder="drop",
                verbose_feature_names_out=False,
            ).set_output(transform="pandas"),
            RandomForestRegressor(**forest_parameters),
        ),
    }
    metrics = {}
    predictions = validation[["product_id", "series_id", "minute"]].copy()
    predictions["actual_remaining_hours"] = yvalidation
    for name, model in models.items():
        model.fit(xtrain, ytrain)
        predicted = nonnegative_predictions(model, xvalidation)
        predictions[name] = predicted
        metrics[name] = regression_metrics(validation, yvalidation, predicted)
    age_only = models["age_only_random_forest"]
    age_metrics = metrics["age_only_random_forest"]
    countdown_minute = float(np.median([event["first_spoiled_minute"] for event in train_events]))
    countdown = np.maximum(0, countdown_minute - validation["minute"].to_numpy()) / 60
    countdown_metrics = regression_metrics(validation, yvalidation, countdown)
    predictions["median_event_countdown"] = countdown
    selected = min(models, key=lambda name: (
        metrics[name]["before_spoiled_label"]["mae_hours"],
        metrics[name]["all_minutes"]["rmse_hours"], name,
    ))
    selected_mae = metrics[selected]["before_spoiled_label"]["mae_hours"]
    report = {
        "schema_version": 1, "input_schema_version": 1, "task": TASK, "product_id": "beef",
        "target_definition": TARGET_DEFINITION, "target_unit": "hours",
        "future_assumption": FUTURE_ASSUMPTION,
        "prediction_policy": "max(0, raw_prediction)",
        "runtime": {"python": platform.python_version(),
                    **{name: version(name) for name in ("numpy", "pandas", "scikit-learn", "joblib")}},
        "interval_minutes": 1, "feature_columns": FEATURE_COLUMNS,
        "training_feature_ranges": {
            column: [float(xtrain[column].min()), float(xtrain[column].max())]
            for column in FEATURE_COLUMNS
        },
        "training_temperature_range_c": [
            float(train["temperature_c"].min()), float(train["temperature_c"].max())],
        "train_series": sorted(train["series_id"].unique()),
        "validation_series": sorted(validation["series_id"].unique()),
        "train_rows": len(train), "validation_rows": len(validation),
        "train_events": train_events, "validation_events": validation_events,
        "reserved_test_series": ["TS5"], "test_used_for_training_or_selection": False,
        "model_configuration": {
            "ridge": {"scaler": "StandardScaler, fitted on training only",
                      "estimator": models["ridge"][-1].get_params()},
            "random_forest": forest_parameters,
            "age_only_random_forest": {
                "transformer": "ColumnTransformer: retain elapsed_minutes only; drop all other columns",
                "estimator": forest_parameters,
            },
        },
        "selected_model": selected,
        "active_predictors": ["elapsed_minutes"] if selected == "age_only_random_forest" else FEATURE_COLUMNS,
        "selection_rule": "lowest validation pre-spoilage MAE, then all-minute RMSE, then model name",
        "models": metrics, "age_only_random_forest": age_metrics,
        "median_event_countdown": {"training_median_spoilage_minute": countdown_minute,
                                   **countdown_metrics},
        "selected_minus_age_only_mae_hours": (
            selected_mae - age_metrics["before_spoiled_label"]["mae_hours"]),
        "selected_minus_countdown_mae_hours": (
            selected_mae - countdown_metrics["before_spoiled_label"]["mae_hours"]),
        "provenance": provenance,
        "limitations": [
            "Experimental hours to the dataset's first spoiled class, not validated biological shelf life or food safety.",
            "Only five independent beef cuts: three training, one validation, one final predictive test.",
            "Minute rows are correlated; they are not independent spoilage experiments.",
            "Class transitions occur at hourly boundaries; event timing/label assignment is not independently verified.",
            "The target uses a recorded label boundary, not a minute-precise physical spoilage measurement.",
            "Future conditions are assumed similar to the observed warm ambient experiments; no controlled-future-temperature claim.",
            "Warm-temperature beef data do not validate refrigerated Zenodo histories, poultry, or other products.",
            "Age-only and median-event countdown baselines must be considered; temperature benefit is not assumed.",
            "Requires complete one-minute Celsius exposure from the same known storage/recording start convention.",
            "No calibrated probability or justified prediction interval is available.",
        ],
    }
    return {"model": models[selected], "age_only_model": age_only, "metadata": report}, report, predictions


def evaluate_final_test(bundle: dict, test: pd.DataFrame) -> tuple[dict, pd.DataFrame]:
    test = validate_data(test, "beef")
    metadata = bundle["metadata"]
    if set(test["series_id"]) != {"TS5"} or {"TS5"} & set(
            metadata["train_series"] + metadata["validation_series"]):
        raise ValueError("Final evaluation requires TS5 disjoint from training and validation")
    actual, events = remaining_targets(test)
    features = exposure_features(test)
    selected = nonnegative_predictions(bundle["model"], features)
    age = nonnegative_predictions(bundle["age_only_model"], features)
    countdown = np.maximum(
        0, metadata["median_event_countdown"]["training_median_spoilage_minute"]
        - test["minute"].to_numpy()) / 60
    outside = np.zeros(len(test), dtype=bool)
    for column, (lower, upper) in metadata["training_feature_ranges"].items():
        outside |= ~features[column].between(lower - 1e-9, upper + 1e-9).to_numpy()
    report = {
        "task": TASK, "test_series": ["TS5"], "events": events,
        "selected_model": metadata["selected_model"],
        "active_predictors": metadata["active_predictors"],
        "selected_model_metrics": regression_metrics(test, actual, selected),
        "age_only_random_forest": regression_metrics(test, actual, age),
        "median_event_countdown": regression_metrics(test, actual, countdown),
        "rows_outside_training_feature_bounds": int(outside.sum()),
        "evaluation_policy": "All test rows scored without changing models; production rejects unsupported histories.",
        "test_used_for_training_or_selection": False,
        "limitations": metadata["limitations"],
    }
    predictions = test[["product_id", "series_id", "minute"]].copy()
    predictions["actual_remaining_hours"] = actual
    predictions["predicted_remaining_hours"] = selected
    predictions["age_only_random_forest"] = age
    predictions["median_event_countdown"] = countdown
    predictions["outside_training_feature_bounds"] = outside
    return report, predictions


def save_remaining_outputs(bundle: dict, report: dict, predictions: pd.DataFrame,
                           artifact_dir: Path, results_dir: Path) -> None:
    artifact_dir.mkdir(parents=True, exist_ok=True)
    results_dir.mkdir(parents=True, exist_ok=True)
    path = artifact_dir / ARTIFACT_FILENAME
    joblib.dump(bundle, path)
    restored = joblib.load(path)
    if restored["metadata"] != bundle["metadata"]:
        raise ValueError("Saved remaining-time artifact metadata does not match training")
    (results_dir / "validation_metrics.json").write_text(
        json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    predictions.to_csv(results_dir / "validation_predictions.csv", index=False)
