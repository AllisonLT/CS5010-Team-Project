import hashlib
from io import BytesIO
from zipfile import ZipFile

import pandas as pd
import pytest

from cold_storage_ml import beef_baseline as beef


def csv_bytes():
    return b"minute,class,TVC,Temperature,Humidity\n1,excellent,2.1,30,70\n2,spoiled,5,31,71\n"


def test_majority_is_fit_only_on_training_labels():
    train = pd.DataFrame({"series_id": ["TS1"] * 4,
                          "class": ["good", "good", "good", "spoiled"]})
    validation = pd.DataFrame({"series_id": ["TS4"] * 4,
                               "class": ["good", "spoiled", "excellent", "acceptable"]})
    report = beef.evaluate_majority(train, validation)
    assert report["predicted_class"] == "good"
    assert report["accuracy"] == pytest.approx(0.25)
    assert report["macro_f1"] == pytest.approx(0.1)
    assert report["per_class"]["good"]["precision"] == pytest.approx(0.25)
    assert report["per_class"]["good"]["recall"] == 1
    assert report["confusion_matrix"]["counts"] == [[0, 1, 0, 0]] * 4
    validation["class"] = "spoiled"
    assert beef.evaluate_majority(train, validation)["predicted_class"] == "good"


def test_rejects_leaking_series_and_unknown_labels():
    frame = pd.DataFrame({"series_id": ["TS1"], "class": ["good"]})
    with pytest.raises(ValueError, match="disjoint"):
        beef.evaluate_majority(frame, frame)
    with pytest.raises(ValueError, match="invalid"):
        beef.evaluate_majority(frame, pd.DataFrame({"series_id": ["TS4"], "class": ["unsafe"]}))


@pytest.mark.parametrize("old,new", [
    (b"2,spoiled", b"1,spoiled"), (b"2,spoiled", b"3,spoiled"),
    (b"spoiled", b"unknown"), (b",31,71", b",inf,71"), (b",31,71", b",31,101"),
    (b",31,71", b",,71"),
])
def test_series_validation_rejects_bad_data(old, new):
    with pytest.raises(ValueError):
        beef.load_series(csv_bytes().replace(old, new), "TS1")


def test_loader_handles_wrapper_and_does_not_read_test_csv(tmp_path, monkeypatch):
    buffer = BytesIO()
    with ZipFile(buffer, "w") as archive:
        for i in range(1, 5):
            archive.writestr(f"TS{i}.csv", csv_bytes())
        archive.writestr("TS5.csv", "deliberately not a parseable development series")
    content = buffer.getvalue()
    monkeypatch.setattr(beef, "ARCHIVE_SHA256", hashlib.sha256(content).hexdigest())
    path = tmp_path / "dataset.zip"
    with ZipFile(path, "w") as archive:
        archive.writestr(beef.ARCHIVE_FILENAME, content)
    train, validation, _ = beef.load_development_series(path)
    assert set(train["series_id"]) == {"TS1", "TS2", "TS3"}
    assert set(validation["series_id"]) == {"TS4"}
    with ZipFile(path, "w") as archive:
        archive.writestr(beef.ARCHIVE_FILENAME, content + b"alteration")
    with pytest.raises(ValueError, match="SHA-256"):
        beef.load_development_series(path)
