"""Offline beef quality baseline; never used by the poultry inference API."""
from __future__ import annotations

import hashlib
import platform
from importlib.metadata import version
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import pandas as pd
from sklearn.dummy import DummyClassifier
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix, f1_score

CLASSES = ["excellent", "good", "acceptable", "spoiled"]
TRAIN_SERIES = ("TS1", "TS2", "TS3")
VALIDATION_SERIES = ("TS4",)
TEST_SERIES = ("TS5",)
ARCHIVE_SHA256 = "772bc2c75f2ac4b785538ea38311bdefaee65059b3391b080b4da5ea619963e3"
ARCHIVE_FILENAME = "e-nose dataset in uncontrolled ambient conditions.zip"


def load_series(content: bytes, series_id: str) -> pd.DataFrame:
    frame = pd.read_csv(BytesIO(content))
    required = {"minute", "class", "TVC", "Temperature", "Humidity"}
    if not required.issubset(frame.columns):
        raise ValueError(f"{series_id}: missing columns {sorted(required - set(frame.columns))}")
    if frame.empty or frame.isna().any().any():
        raise ValueError(f"{series_id}: empty series or missing values")
    if not frame["class"].isin(CLASSES).all():
        raise ValueError(f"{series_id}: unsupported quality class")
    numeric = frame.drop(columns="class").apply(pd.to_numeric, errors="raise")
    if not np.isfinite(numeric.to_numpy()).all():
        raise ValueError(f"{series_id}: measurements must be finite")
    minutes = numeric["minute"].to_numpy()
    if not np.array_equal(minutes, np.arange(1, len(frame) + 1)):
        raise ValueError(f"{series_id}: expected consecutive minutes starting at 1")
    if not numeric["Humidity"].between(0, 100).all():
        raise ValueError(f"{series_id}: humidity must be between 0 and 100")
    frame[numeric.columns] = numeric
    frame["series_id"] = series_id
    return frame


def load_dataset_series(path: Path, series_ids: tuple[str, ...]) -> tuple[pd.DataFrame, dict]:
    if not series_ids or len(set(series_ids)) != len(series_ids) or not set(series_ids).issubset(
            {*TRAIN_SERIES, *VALIDATION_SERIES, *TEST_SERIES}):
        raise ValueError("Request distinct named beef series TS1 through TS5")
    archive = path.read_bytes()
    outer_hash = hashlib.sha256(archive).hexdigest()
    if outer_hash != ARCHIVE_SHA256:
        # Mendeley's "Download All" wraps the original, version-pinned ZIP.
        with ZipFile(BytesIO(archive)) as outer:
            if outer.namelist() != [ARCHIVE_FILENAME]:
                raise ValueError("Expected the original dataset ZIP or its single-file Download All wrapper")
            archive = outer.read(ARCHIVE_FILENAME)
    if hashlib.sha256(archive).hexdigest() != ARCHIVE_SHA256:
        raise ValueError("Dataset archive SHA-256 does not match Mendeley version 3")
    with ZipFile(BytesIO(archive)) as source:
        expected = {f"TS{i}.csv" for i in range(1, 6)}
        if set(source.namelist()) != expected:
            raise ValueError("Expected exactly TS1.csv through TS5.csv")
        frames = {}
        hashes = {}
        for series in series_ids:
            content = source.read(f"{series}.csv")
            hashes[series] = hashlib.sha256(content).hexdigest()
            frames[series] = load_series(content, series)
    return pd.concat([frames[s] for s in series_ids], ignore_index=True), {
        "source_archive_sha256": ARCHIVE_SHA256, "downloaded_file_sha256": outer_hash,
        "csv_sha256": hashes,
    }


def load_development_series(path: Path) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    # Classification and training workflows deliberately do not open TS5.
    frame, provenance = load_dataset_series(path, (*TRAIN_SERIES, *VALIDATION_SERIES))
    provenance["development_csv_sha256"] = provenance.pop("csv_sha256")
    return (
        frame.loc[frame["series_id"].isin(TRAIN_SERIES)].reset_index(drop=True),
        frame.loc[frame["series_id"].isin(VALIDATION_SERIES)].reset_index(drop=True),
        provenance,
    )


def classification_metrics(actual, predicted) -> dict:
    per_class = classification_report(actual, predicted, labels=CLASSES,
                                      output_dict=True, zero_division=0)
    return {
        "accuracy": float(accuracy_score(actual, predicted)),
        "macro_f1": float(f1_score(actual, predicted, labels=CLASSES,
                                   average="macro", zero_division=0)),
        "per_class": {label: per_class[label] for label in CLASSES},
        "confusion_matrix": {"labels": CLASSES, "rows": "actual", "columns": "predicted",
                             "counts": confusion_matrix(actual, predicted, labels=CLASSES).tolist()},
    }


def evaluate_majority(train: pd.DataFrame, validation: pd.DataFrame) -> dict:
    for name, frame in (("train", train), ("validation", validation)):
        if frame.empty or not {"class", "series_id"}.issubset(frame.columns):
            raise ValueError(f"{name}: require nonempty labeled series")
        if frame[["class", "series_id"]].isna().any().any() or not frame["class"].isin(CLASSES).all():
            raise ValueError(f"{name}: invalid series identifier or class label")
    if set(train["series_id"]) & set(validation["series_id"]):
        raise ValueError("Training and validation beef-cut series must be disjoint")
    baseline = DummyClassifier(strategy="most_frequent")
    # No predictors: this is a label-frequency reference, not a sensor model.
    baseline.fit(np.zeros((len(train), 1)), train["class"])
    predicted = baseline.predict(np.zeros((len(validation), 1)))
    return {
        "method": "training_majority_class",
        "predicted_class": str(predicted[0]),
        "predictors": [],
        "training_class_counts": {c: int((train["class"] == c).sum()) for c in CLASSES},
        "validation_class_counts": {c: int((validation["class"] == c).sum()) for c in CLASSES},
        **classification_metrics(validation["class"], predicted),
        "undefined_metric_policy": "Precision/recall/F1 with zero denominator are reported as 0.",
    }


def build_report(path: Path) -> dict:
    train, validation, provenance = load_development_series(path)
    profile = []
    for frame in (train, validation):
        for series, rows in frame.groupby("series_id"):
            transitions = rows.loc[rows["class"].ne(rows["class"].shift()), ["minute", "class"]]
            profile.append({
                "series_id": series, "rows": len(rows),
                "temperature_min_c": float(rows["Temperature"].min()),
                "temperature_max_c": float(rows["Temperature"].max()),
                "unique_tvc_values": int(rows["TVC"].nunique()),
                "class_transitions": transitions.to_dict(orient="records"),
                "duplicate_rows": int(rows.duplicated().sum()),
            })
    return {
        "schema_version": 1,
        "task": "experimental_beef_quality_classification",
        "dataset_doi": "10.17632/mwmhh766fc.3",
        "runtime": {"python": platform.python_version(),
                    **{name: version(name) for name in ("numpy", "pandas", "scikit-learn")}},
        "license": "CC-BY-4.0",
        "attribution": "Wijaya, Dedy Rahman; Sarno, Riyanarto; Zulaika, Enny (2018). "
                       "Electronic nose dataset for beef quality monitoring under an uncontrolled "
                       "environment, version 3. Mendeley Data. https://doi.org/10.17632/mwmhh766fc.3",
        "data_changes": "Unmodified source CSVs; train/validation grouped by file; no row cleaning or resampling.",
        "provenance": provenance,
        "split": {"train": list(TRAIN_SERIES), "validation": list(VALIDATION_SERIES),
                  "reserved_test": list(TEST_SERIES), "test_evaluated": False},
        "development_profile": profile,
        "baseline": evaluate_majority(train, validation),
        "limitations": [
            "Five independent beef cuts, not 10,800 independent experiments.",
            "Warm ambient measurements do not validate refrigerated or poultry predictions.",
            "Quality classification is not remaining shelf life, a calibrated risk probability, or food safety.",
            "Class and TVC label provenance/measurement interpolation need independent source-method review.",
            "TS5 was structurally profiled during initial assessment, but no model metrics were computed "
            "on it and this baseline pipeline does not open its CSV.",
            "No model selection or temperature-only predictive validity is established by this constant baseline.",
        ],
    }
