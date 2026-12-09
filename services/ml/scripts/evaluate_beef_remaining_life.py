"""One final TS5 evaluation of a frozen, trusted remaining-time artifact."""
import argparse
import json
from pathlib import Path

from cold_storage_ml.beef_baseline import TEST_SERIES, load_dataset_series
from cold_storage_ml.beef_remaining_life import canonical_beef, evaluate_final_test
from cold_storage_ml.remaining_life_inference import RemainingLifeService


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--beef-archive", type=Path, required=True)
    parser.add_argument("--artifact-path", type=Path, required=True)
    parser.add_argument("--results-dir", type=Path, required=True)
    args = parser.parse_args()
    for name in ("test_metrics.json", "test_predictions.csv"):
        if (args.results_dir / name).exists():
            parser.error(f"Output already exists: {args.results_dir / name}; do not repeatedly evaluate the holdout")
    service = RemainingLifeService(args.artifact_path)
    data, provenance = load_dataset_series(args.beef_archive, TEST_SERIES)
    report, predictions = evaluate_final_test(service.bundle, canonical_beef(data))
    report.update({"artifact_sha256": service.model_version, "provenance": provenance})
    args.results_dir.mkdir(parents=True, exist_ok=True)
    (args.results_dir / "test_metrics.json").write_text(
        json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    predictions.to_csv(args.results_dir / "test_predictions.csv", index=False)
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
