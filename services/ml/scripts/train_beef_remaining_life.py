"""Train remaining-time regression on TS1-TS3; select on TS4; never open TS5."""
import argparse
import json
from pathlib import Path

from cold_storage_ml.beef_baseline import load_development_series
from cold_storage_ml.beef_remaining_life import (
    ARTIFACT_FILENAME, canonical_beef, save_remaining_outputs, train_remaining_life,
)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--beef-archive", type=Path, required=True)
    parser.add_argument("--artifact-dir", type=Path, required=True)
    parser.add_argument("--results-dir", type=Path, required=True)
    args = parser.parse_args()
    for directory, name in ((args.artifact_dir, ARTIFACT_FILENAME),
                            (args.results_dir, "validation_metrics.json"),
                            (args.results_dir, "validation_predictions.csv")):
        if (directory / name).exists():
            parser.error(f"Output already exists: {directory / name}; choose a new run directory")
    train, validation, provenance = load_development_series(args.beef_archive)
    provenance.update({"doi": "10.17632/mwmhh766fc.3", "license": "CC-BY-4.0"})
    bundle, report, predictions = train_remaining_life(
        canonical_beef(train), canonical_beef(validation), provenance)
    save_remaining_outputs(bundle, report, predictions, args.artifact_dir, args.results_dir)
    print(json.dumps({
        "selected_model": report["selected_model"],
        "active_predictors": report["active_predictors"],
        "validation": report["models"][report["selected_model"]],
        "test_evaluated": False,
    }, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
