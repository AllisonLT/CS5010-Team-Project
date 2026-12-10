"""Artifact-backed quality classification, separate from poultry shelf life."""
from __future__ import annotations

import math
import os
from pathlib import Path
from typing import Literal

import numpy as np
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from cold_storage_ml.beef_baseline import CLASSES
from cold_storage_ml.product_inference import (
    ExposureRequest, ProductModelService,
    ProductInputError as QualityInputError,
    ProductModelUnavailable as QualityModelUnavailable,
    ProductObservation as QualityObservation,
    ProductPredictionError as QualityPredictionError,
)


class QualityRequest(ExposureRequest):
    task: Literal["quality_classification"] = "quality_classification"


def quality_artifact_path() -> Path:
    configured = os.environ.get("QUALITY_ARTIFACT_PATH")
    return (Path(configured) if configured else
            Path("models") / "artifacts" / "quality" / "quality_classifier.joblib").resolve()


class QualityService(ProductModelService):
    def __init__(self, path: Path):
        super().__init__(path, artifact_task="product_quality_classification",
                         response_task="quality_classification")
        metadata = self.metadata
        if (metadata.get("class_labels") != CLASSES
                or metadata.get("selected_model") not in ("logistic_regression", "random_forest")):
            raise QualityModelUnavailable("Unsupported quality artifact classes or selected model")
        self.age_comparison = metadata.get("selected_minus_age_only_macro_f1")
        if type(self.age_comparison) not in (int, float) or not math.isfinite(self.age_comparison):
            raise QualityModelUnavailable("Quality artifact is missing its age-only validation comparison")
        classes = getattr(self.model, "classes_", None)
        if (not isinstance(classes, np.ndarray) or classes.ndim != 1
                or not 2 <= len(classes) <= len(CLASSES) or not set(classes).issubset(CLASSES)):
            raise QualityModelUnavailable("Quality estimator classes do not match its contract")
        if metadata["selected_model"] == "random_forest":
            valid = isinstance(self.model, RandomForestClassifier)
        else:
            valid = (
                isinstance(self.model, Pipeline) and len(self.model.steps) == 2
                and isinstance(self.model[0], StandardScaler)
                and isinstance(self.model[1], LogisticRegression)
            )
        if not valid:
            raise QualityModelUnavailable("Quality estimator type does not match the selected model")

    def capabilities(self) -> dict:
        return {**super().capabilities(), "class_labels": self.model.classes_.tolist()}

    def predict(self, payload: QualityRequest) -> dict:
        features = self.request_features(payload)
        predicted = self.predict_array(features)
        if predicted[0] not in self.model.classes_:
            raise QualityPredictionError("Quality estimator returned an invalid class")
        flags = ["AGE_ONLY_BASELINE_NOT_OUTPERFORMED"] if self.age_comparison <= 0 else []
        return {**self.prediction_context(payload, features),
                "quality_class": str(predicted[0]), "flags": flags}
