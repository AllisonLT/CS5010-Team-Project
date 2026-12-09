"""Shared validation and exposure processing for trusted product artifacts."""
from __future__ import annotations

import hashlib
import math
import pickle
import platform
import warnings
from importlib.metadata import version
from io import BytesIO
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sklearn.exceptions import InconsistentVersionWarning

from cold_storage_ml.beef_training import FEATURE_COLUMNS, exposure_features


class ProductModelUnavailable(RuntimeError):
    """Missing or incompatible artifact; no fallback is substituted."""


class ProductPredictionError(RuntimeError):
    """The loaded estimator did not produce a valid prediction."""


class ProductInputError(ValueError):
    """Request is outside the deployed model's support."""


class ProductObservation(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    minute: int = Field(strict=True, ge=1)
    temperature_c: float = Field(strict=True, ge=-40, le=80)


class ExposureRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    product_id: str = Field(min_length=1, max_length=128)
    storage_start_known: bool = Field(strict=True)
    interval_minutes: int = Field(default=1, strict=True, ge=1, le=1)
    history: list[ProductObservation] = Field(min_length=1, max_length=20160)

    @model_validator(mode="after")
    def valid_history(self) -> "ExposureRequest":
        if self.product_id != self.product_id.strip():
            raise ValueError("Product ID must be nonempty and unpadded")
        if not self.storage_start_known:
            raise ValueError("Prediction requires a known storage start and the complete history")
        if any(row.minute != index for index, row in enumerate(self.history, start=1)):
            raise ValueError("History must contain consecutive one-minute readings from storage minute 1")
        return self


def _numeric_range(value) -> bool:
    return (
        isinstance(value, list) and len(value) == 2
        and all(type(x) in (float, int) and math.isfinite(x) for x in value)
        and value[0] <= value[1]
    )


class ProductModelService:
    def __init__(self, path: Path, *, artifact_task: str, response_task: str):
        try:
            content = path.read_bytes()
            # Only load locally configured artifacts produced by trusted project code.
            with warnings.catch_warnings():
                warnings.simplefilter("error", InconsistentVersionWarning)
                bundle = joblib.load(BytesIO(content))
        except (OSError, EOFError, ValueError, TypeError, ImportError, AttributeError,
                KeyError, IndexError, pickle.UnpicklingError, InconsistentVersionWarning) as exc:
            raise ProductModelUnavailable("Product artifact could not be loaded; use a trusted compatible artifact") from exc
        if not isinstance(bundle, dict) or not isinstance(bundle.get("metadata"), dict):
            raise ProductModelUnavailable("Product artifact is missing model metadata; retrain it")
        self.bundle = bundle
        self.metadata = bundle["metadata"]
        self.model = bundle.get("model")
        self.task = response_task
        metadata = self.metadata
        product = metadata.get("product_id")
        if (metadata.get("schema_version") != 1
                or metadata.get("input_schema_version") != 1
                or metadata.get("task") != artifact_task
                or metadata.get("interval_minutes") != 1
                or metadata.get("feature_columns") != FEATURE_COLUMNS
                or not isinstance(product, str) or not product.strip()
                or product != product.strip() or len(product) > 128):
            raise ProductModelUnavailable("Unsupported product artifact schema; retrain with the current script")
        ranges = metadata.get("training_feature_ranges")
        if (not isinstance(ranges, dict) or set(ranges) != set(FEATURE_COLUMNS)
                or not all(_numeric_range(ranges[c]) for c in FEATURE_COLUMNS)
                or not _numeric_range(metadata.get("training_temperature_range_c"))
                or ranges["temperature_c"] != metadata["training_temperature_range_c"]):
            raise ProductModelUnavailable("Product artifact has invalid training-support ranges; retrain it")
        age_range = ranges["elapsed_minutes"]
        if (age_range[0] != 1 or age_range[1] < 1 or int(age_range[1]) != age_range[1]
                or ranges["temperature_c"][0] < -40 or ranges["temperature_c"][1] > 80):
            raise ProductModelUnavailable("Product artifact has unsupported age or temperature bounds")
        runtime = metadata.get("runtime")
        if not isinstance(runtime, dict):
            raise ProductModelUnavailable("Product artifact is missing dependency versions")
        expected = {"python": platform.python_version(),
                    **{name: version(name) for name in ("numpy", "pandas", "scikit-learn", "joblib")}}
        if any(runtime.get(name) != installed for name, installed in expected.items()):
            raise ProductModelUnavailable("Product artifact dependency versions differ; use the recorded environment or retrain")
        self.limitations = metadata.get("limitations")
        if (not isinstance(self.limitations, list) or not self.limitations
                or not all(isinstance(item, str) and item.strip() for item in self.limitations)):
            raise ProductModelUnavailable("Product artifact is missing model limitations")
        names = getattr(self.model, "feature_names_in_", None)
        if (not callable(getattr(self.model, "predict", None))
                or not isinstance(names, np.ndarray) or names.ndim != 1
                or names.tolist() != FEATURE_COLUMNS):
            raise ProductModelUnavailable("Product estimator features do not match its contract")
        self.model_version = hashlib.sha256(content).hexdigest()

    def capabilities(self) -> dict:
        return {
            "status": "ready", "task": self.task, "product_id": self.metadata["product_id"],
            "storage_start_known_required": True, "interval_minutes": 1,
            "maximum_history_minutes": min(
                20160, int(self.metadata["training_feature_ranges"]["elapsed_minutes"][1])),
            "training_feature_ranges": self.metadata["training_feature_ranges"],
            "unit": "celsius", "model_version": self.model_version,
            "limitations": self.limitations,
        }

    def request_features(self, payload: ExposureRequest) -> pd.DataFrame:
        if payload.product_id != self.metadata["product_id"]:
            raise ProductInputError(f"Unsupported product; loaded artifact supports {self.metadata['product_id']!r}")
        ranges = self.metadata["training_feature_ranges"]
        if len(payload.history) > ranges["elapsed_minutes"][1]:
            raise ProductInputError("History duration exceeds the model's observed training age")
        lower, upper = ranges["temperature_c"]
        if any(not lower <= reading.temperature_c <= upper for reading in payload.history):
            raise ProductInputError(f"History temperature is outside the model's observed training range [{lower}, {upper}] C")
        data = pd.DataFrame({
            "series_id": "request", "minute": [row.minute for row in payload.history],
            "temperature_c": [row.temperature_c for row in payload.history],
        })
        features = exposure_features(data).iloc[[-1]]
        for column in FEATURE_COLUMNS:
            value = float(features.iloc[0][column])
            if not math.isfinite(value) or not ranges[column][0] - 1e-9 <= value <= ranges[column][1] + 1e-9:
                raise ProductInputError(f"{column} is outside the model's observed training feature range")
        return features

    def predict_array(self, features: pd.DataFrame) -> np.ndarray:
        try:
            predicted = self.model.predict(features)
        except (ValueError, TypeError, AttributeError, RuntimeError) as exc:
            raise ProductPredictionError("Product estimator failed to predict") from exc
        if not isinstance(predicted, np.ndarray) or predicted.shape != (1,):
            raise ProductPredictionError("Product estimator returned an invalid prediction shape")
        return predicted

    def prediction_context(self, payload: ExposureRequest, features: pd.DataFrame) -> dict:
        factors = {column: float(features.iloc[0][column]) for column in FEATURE_COLUMNS}
        factors["elapsed_minutes"] = len(payload.history)
        return {
            "product_id": payload.product_id, "task": self.task, "observed_factors": factors,
            "factor_note": "Observed input summaries, not causal explanations or feature-attribution scores.",
            "limitations": [*self.limitations,
                            "Within-range inputs do not establish predictive validity for a new temperature trajectory."],
            "unit": "celsius",
            "model": {"name": self.metadata["selected_model"], "version": self.model_version,
                      "version_type": "artifact_sha256", "input_schema_version": 1},
        }
