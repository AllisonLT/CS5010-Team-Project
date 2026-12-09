"""Evaluate a CPU-only quality baseline on whole beef-cut development series."""
import argparse
import json
from pathlib import Path

from cold_storage_ml.beef_baseline import build_report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=Path("data/raw/beef/mwmhh766fc-3.zip"))
    parser.add_argument("--output", type=Path,
                        default=Path("data/processed/beef/baseline_validation.json"))
    args = parser.parse_args()
    report = build_report(args.input)
    text = json.dumps(report, indent=2, allow_nan=False)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(text + "\n", encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
