"""Artifact-backed quality classification, separate from poultry shelf life."""
from __future__ import annotations

import hashlib
import math
import os
import pickle
import platform
import warnings
from importlib.metadata import version
from io import BytesIO
from pathlib import Path
from typing import Literal

import joblib
import numpy as np
import pandas as pd
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sklearn.ensemble import RandomForestClassifier
from sklearn.exceptions import InconsistentVersionWarning
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from cold_storage_ml.beef_baseline import CLASSES
from cold_storage_ml.beef_training import FEATURE_COLUMNS, exposure_features


class QualityModelUnavailable(RuntimeError):
    """Missing or incompatible artifact; never replace it with a dummy model."""


class QualityPredictionError(RuntimeError):
    """The loaded estimator did not produce a valid class."""


class QualityInputError(ValueError):
    """Request is outside the deployed model's support."""


class QualityObservation(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    minute: int = Field(strict=True, ge=1)
    temperature_c: float = Field(strict=True, ge=-40, le=80)


class QualityRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    product_id: str = Field(min_length=1, max_length=128)
    task: Literal["quality_classification"] = "quality_classification"
    storage_start_known: bool = Field(strict=True)
    interval_minutes: int = Field(default=1, strict=True, ge=1, le=1)
    history: list[QualityObservation] = Field(min_length=1, max_length=20160)

    @model_validator(mode="after")
    def valid_history(self) -> "QualityRequest":
        if self.product_id != self.product_id.strip():
            raise ValueError("Product ID must be nonempty and unpadded")
        if not self.storage_start_known:
            raise ValueError("Quality prediction requires a known storage start and the complete history")
        if any(row.minute != index for index, row in enumerate(self.history, start=1)):
            raise ValueError("History must contain consecutive one-minute readings from storage minute 1")
        return self


def quality_artifact_path() -> Path:
    configured = os.environ.get("QUALITY_ARTIFACT_PATH")
    return (Path(configured) if configured else
            Path("models") / "artifacts" / "quality" / "quality_classifier.joblib").resolve()


def _numeric_range(value) -> bool:
    return (
        isinstance(value, list) and len(value) == 2
        and all(type(x) in (float, int) and math.isfinite(x) for x in value)
        and value[0] <= value[1]
    )


class QualityService:
    def __init__(self, path: Path):
        try:
            content = path.read_bytes()
            # Only load locally configured artifacts produced by trusted project code.
            with warnings.catch_warnings():
                warnings.simplefilter("error", InconsistentVersionWarning)
                bundle = joblib.load(BytesIO(content))
        except (OSError, EOFError, ValueError, TypeError, ImportError, AttributeError,
                KeyError, IndexError, pickle.UnpicklingError, InconsistentVersionWarning) as exc:
            raise QualityModelUnavailable(
                "Quality artifact could not be loaded; configure a trusted compatible training artifact"
            ) from exc
        if not isinstance(bundle, dict) or not isinstance(bundle.get("metadata"), dict):
            raise QualityModelUnavailable("Quality artifact is missing model metadata; retrain it")
        self.metadata = bundle["metadata"]
        self.model = bundle.get("model")
        metadata = self.metadata
        product = metadata.get("product_id")
        if (metadata.get("schema_version") != 1
                or metadata.get("input_schema_version") != 1
                or metadata.get("task") != "product_quality_classification"
                or metadata.get("interval_minutes") != 1
                or metadata.get("feature_columns") != FEATURE_COLUMNS
                or metadata.get("class_labels") != CLASSES
                or metadata.get("selected_model") not in ("logistic_regression", "random_forest")
                or not isinstance(product, str) or not product.strip()
                or product != product.strip() or len(product) > 128):
            raise QualityModelUnavailable("Unsupported quality artifact schema; retrain with the current script")
        ranges = metadata.get("training_feature_ranges")
        if (not isinstance(ranges, dict) or set(ranges) != set(FEATURE_COLUMNS)
                or not all(_numeric_range(ranges[c]) for c in FEATURE_COLUMNS)
                or not _numeric_range(metadata.get("training_temperature_range_c"))
                or ranges["temperature_c"] != metadata["training_temperature_range_c"]):
            raise QualityModelUnavailable("Quality artifact has invalid training-support ranges; retrain it")
        age_range = ranges["elapsed_minutes"]
        if (age_range[0] != 1 or age_range[1] < 1 or int(age_range[1]) != age_range[1]
                or ranges["temperature_c"][0] < -40 or ranges["temperature_c"][1] > 80):
            raise QualityModelUnavailable("Quality artifact has unsupported age or temperature bounds")
        runtime = metadata.get("runtime")
        if not isinstance(runtime, dict):
            raise QualityModelUnavailable("Quality artifact is missing dependency versions")
        expected = {"python": platform.python_version(),
                    **{name: version(name) for name in ("numpy", "pandas", "scikit-learn", "joblib")}}
        if any(runtime.get(name) != installed for name, installed in expected.items()):
            raise QualityModelUnavailable(
                "Quality artifact dependency versions differ; use the recorded environment or retrain"
            )
        self.limitations = metadata.get("limitations")
        if (not isinstance(self.limitations, list) or not self.limitations
                or not all(isinstance(item, str) and item.strip() for item in self.limitations)):
            raise QualityModelUnavailable("Quality artifact is missing model limitations")
        self.age_comparison = metadata.get("selected_minus_age_only_macro_f1")
        if type(self.age_comparison) not in (int, float) or not math.isfinite(self.age_comparison):
            raise QualityModelUnavailable("Quality artifact is missing its age-only validation comparison")
        model_classes = getattr(self.model, "classes_", None)
        feature_names = getattr(self.model, "feature_names_in_", None)
        if (not callable(getattr(self.model, "predict", None))
                or not isinstance(model_classes, np.ndarray)
                or model_classes.ndim != 1
                or not 2 <= len(model_classes) <= len(CLASSES)
                or not set(model_classes).issubset(CLASSES)
                or not isinstance(feature_names, np.ndarray) or feature_names.ndim != 1
                or feature_names.tolist() != FEATURE_COLUMNS):
            raise QualityModelUnavailable("Quality estimator classes/features do not match its contract")
        if metadata["selected_model"] == "random_forest":
            valid_estimator = isinstance(self.model, RandomForestClassifier)
        else:
            valid_estimator = (
                isinstance(self.model, Pipeline) and len(self.model.steps) == 2
                and isinstance(self.model[0], StandardScaler)
                and isinstance(self.model[1], LogisticRegression)
            )
        if not valid_estimator:
            raise QualityModelUnavailable("Quality estimator type does not match the selected model")
        self.model_version = hashlib.sha256(content).hexdigest()

    def capabilities(self) -> dict:
        return {
            "status": "ready", "task": "quality_classification",
            "product_id": self.metadata["product_id"], "class_labels": self.model.classes_.tolist(),
            "storage_start_known_required": True, "interval_minutes": 1,
            "maximum_history_minutes": min(
                20160, int(self.metadata["training_feature_ranges"]["elapsed_minutes"][1])),
            "training_feature_ranges": self.metadata["training_feature_ranges"],
            "unit": "celsius", "model_version": self.model_version,
            "limitations": self.limitations,
        }

    def predict(self, payload: QualityRequest) -> dict:
        if payload.product_id != self.metadata["product_id"]:
            raise QualityInputError(
                f"Unsupported product; loaded quality artifact supports {self.metadata['product_id']!r}")
        ranges = self.metadata["training_feature_ranges"]
        if len(payload.history) > ranges["elapsed_minutes"][1]:
            raise QualityInputError("History duration exceeds the quality model's observed training age")
        lower, upper = ranges["temperature_c"]
        if any(not lower <= reading.temperature_c <= upper for reading in payload.history):
            raise QualityInputError(
                f"History temperature is outside the quality model's observed training range [{lower}, {upper}] C"
            )
        data = pd.DataFrame({
            "series_id": "request",
            "minute": [row.minute for row in payload.history],
            "temperature_c": [row.temperature_c for row in payload.history],
        })
        features = exposure_features(data).iloc[[-1]]
        for column in FEATURE_COLUMNS:
            value = float(features.iloc[0][column])
            if not math.isfinite(value) or not ranges[column][0] - 1e-9 <= value <= ranges[column][1] + 1e-9:
                raise QualityInputError(
                    f"{column} is outside the quality model's observed training feature range")
        try:
            predicted = self.model.predict(features)
        except (ValueError, TypeError, AttributeError) as exc:
            raise QualityPredictionError("Quality estimator failed to predict") from exc
        if (not isinstance(predicted, np.ndarray) or predicted.shape != (1,)
                or predicted[0] not in self.model.classes_):
            raise QualityPredictionError("Quality estimator returned an invalid class")
        flags = []
        if self.age_comparison <= 0:
            flags.append("AGE_ONLY_BASELINE_NOT_OUTPERFORMED")
        factors = {column: float(features.iloc[0][column]) for column in FEATURE_COLUMNS}
        factors["elapsed_minutes"] = len(payload.history)
        return {
            "product_id": payload.product_id, "task": "quality_classification",
            "quality_class": str(predicted[0]), "observed_factors": factors,
            "factor_note": "Observed input summaries, not causal explanations or feature-attribution scores.",
            "flags": flags, "limitations": [
                *self.limitations,
                "Within-range inputs do not establish predictive validity for a new temperature trajectory.",
            ],
            "unit": "celsius",
            "model": {"name": self.metadata["selected_model"], "version": self.model_version,
                      "version_type": "artifact_sha256", "input_schema_version": 1},
        }
