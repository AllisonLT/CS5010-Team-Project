"""Serve experimental beef time-to-label estimates, not the poultry equation."""
from __future__ import annotations

import math
import os
from pathlib import Path
from typing import Literal

import numpy as np
from sklearn.ensemble import RandomForestRegressor
from sklearn.compose import ColumnTransformer
from sklearn.linear_model import Ridge
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from cold_storage_ml.beef_remaining_life import (
    ARTIFACT_FILENAME, FUTURE_ASSUMPTION, TARGET_DEFINITION, TASK,
)
from cold_storage_ml.product_inference import (
    ExposureRequest, ProductModelService, ProductModelUnavailable, ProductPredictionError,
)
from cold_storage_ml.beef_training import FEATURE_COLUMNS


class RemainingLifeRequest(ExposureRequest):
    task: Literal["beef_time_to_spoiled_label"] = TASK
    future_assumption: Literal["continuation_similar_to_observed_warm_ambient_experiments"] = FUTURE_ASSUMPTION


def remaining_life_artifact_path() -> Path:
    configured = os.environ.get("BEEF_REMAINING_LIFE_ARTIFACT_PATH")
    return (Path(configured) if configured else
            Path("models") / "artifacts" / "beef" / "remaining_life" / ARTIFACT_FILENAME).resolve()


class RemainingLifeService(ProductModelService):
    def __init__(self, path: Path):
        super().__init__(path, artifact_task=TASK, response_task=TASK)
        metadata = self.metadata
        if (metadata["product_id"] != "beef"
                or metadata.get("target_definition") != TARGET_DEFINITION
                or metadata.get("target_unit") != "hours"
                or metadata.get("future_assumption") != FUTURE_ASSUMPTION
                or metadata.get("prediction_policy") != "max(0, raw_prediction)"):
            raise ProductModelUnavailable("Unsupported remaining-time target, units, or future assumption")
        if metadata.get("selected_model") == "random_forest":
            valid = isinstance(self.model, RandomForestRegressor)
        elif metadata.get("selected_model") == "ridge":
            valid = (
                isinstance(self.model, Pipeline) and len(self.model.steps) == 2
                and isinstance(self.model[0], StandardScaler) and isinstance(self.model[1], Ridge)
            )
        elif metadata.get("selected_model") == "age_only_random_forest":
            valid = (
                isinstance(self.model, Pipeline) and len(self.model.steps) == 2
                and isinstance(self.model[0], ColumnTransformer)
                and self.model[0].transformers == [("age", "passthrough", ["elapsed_minutes"])]
                and self.model[0].remainder == "drop"
                and isinstance(self.model[1], RandomForestRegressor)
                and self.model[1].feature_names_in_.tolist() == ["elapsed_minutes"]
            )
        else:
            valid = False
        if not valid:
            raise ProductModelUnavailable("Remaining-time estimator does not match the selected model")
        expected_predictors = (
            ["elapsed_minutes"] if metadata["selected_model"] == "age_only_random_forest" else FEATURE_COLUMNS)
        if metadata.get("active_predictors") != expected_predictors:
            raise ProductModelUnavailable("Remaining-time artifact does not disclose its actual predictors")
        for name in ("selected_minus_age_only_mae_hours", "selected_minus_countdown_mae_hours"):
            value = metadata.get(name)
            if type(value) not in (float, int) or not math.isfinite(value):
                raise ProductModelUnavailable("Remaining-time artifact is missing validation baseline comparisons")

    def capabilities(self) -> dict:
        return {
            **super().capabilities(), "target_unit": "hours",
            "target_definition": TARGET_DEFINITION, "future_assumption": FUTURE_ASSUMPTION,
            "active_predictors": self.metadata["active_predictors"],
        }

    def predict(self, payload: RemainingLifeRequest) -> dict:
        features = self.request_features(payload)
        predicted = self.predict_array(features)
        if predicted.dtype.kind not in "fiu" or not np.isfinite(predicted).all():
            raise ProductPredictionError("Remaining-time estimator returned a nonfinite or nonnumeric value")
        raw = float(predicted[0])
        flags = ["EXPERIMENTAL_FIVE_CUT_DATASET", "LABEL_DEFINED_EVENT", "WARM_AMBIENT_ONLY"]
        if self.metadata["selected_model"] == "age_only_random_forest":
            flags.extend(["AGE_ONLY_MODEL_SELECTED", "NO_DEMONSTRATED_TEMPERATURE_BENEFIT"])
        elif self.metadata["selected_minus_age_only_mae_hours"] >= 0:
            flags.append("AGE_ONLY_BASELINE_NOT_OUTPERFORMED")
        if self.metadata["selected_minus_countdown_mae_hours"] >= 0:
            flags.append("COUNTDOWN_BASELINE_NOT_OUTPERFORMED")
        if raw < 0:
            flags.append("NONNEGATIVE_FLOOR_APPLIED")
        return {
            **self.prediction_context(payload, features),
            "estimated_hours_to_spoiled_label": max(0, raw), "target_unit": "hours",
            "target_definition": TARGET_DEFINITION, "future_assumption": FUTURE_ASSUMPTION,
            "active_predictors": self.metadata["active_predictors"],
            "flags": flags,
        }
