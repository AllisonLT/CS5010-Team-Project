"""Train a single-product CPU quality classifier from beef ZIP or labeled CSVs."""
import argparse
import json
from pathlib import Path

from cold_storage_ml.beef_baseline import load_development_series
from cold_storage_ml.beef_training import (
    load_training_csv, save_training_outputs, train_quality_model,
)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--beef-archive", type=Path)
    source.add_argument("--train-csv", type=Path)
    parser.add_argument("--validation-csv", type=Path)
    parser.add_argument("--product-id", required=True)
    parser.add_argument("--artifact-dir", type=Path, required=True)
    parser.add_argument("--results-dir", type=Path, required=True)
    args = parser.parse_args()
    if args.beef_archive:
        if args.validation_csv:
            parser.error("--validation-csv cannot be combined with --beef-archive")
        if args.product_id != "beef":
            parser.error("The Mendeley archive trains product-id beef only")
        train, validation, provenance = load_development_series(args.beef_archive)
        for frame in (train, validation):
            frame.rename(columns={"Temperature": "temperature_c", "class": "quality_class"}, inplace=True)
            frame["product_id"] = "beef"
        provenance.update({"doi": "10.17632/mwmhh766fc.3", "reserved_test_series": ["TS5"],
                           "test_evaluated": False})
    else:
        if not args.validation_csv:
            parser.error("--validation-csv is required with --train-csv")
        if args.train_csv.resolve() == args.validation_csv.resolve():
            parser.error("Training and validation CSV paths must differ")
        train, train_provenance = load_training_csv(args.train_csv)
        validation, validation_provenance = load_training_csv(args.validation_csv)
        provenance = {"train": train_provenance, "validation": validation_provenance,
                      "split_policy": "caller-supplied whole-batch split; no final test is read"}
    for directory, name in ((args.artifact_dir, "quality_classifier.joblib"),
                            (args.results_dir, "validation_metrics.json"),
                            (args.results_dir, "validation_predictions.csv")):
        if (directory / name).exists():
            parser.error(f"Output already exists: {directory / name}; choose a new run directory")
    bundle, report, predictions = train_quality_model(train, validation, args.product_id, provenance)
    save_training_outputs(bundle, report, predictions, args.artifact_dir, args.results_dir)
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
