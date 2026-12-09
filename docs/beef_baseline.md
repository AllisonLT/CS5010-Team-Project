# Issue #33: experimental beef quality baseline

## Approved task boundary

On December 8, 2026, the user approved a separate labeled-data beef
quality-classification baseline after inspecting the supplied Mendeley dataset.
This does not change `FRESH_POULTRY_AEROBIC`, the poultry growth-model endpoint,
or supported application product categories. It makes no cold-storage,
remaining-shelf-life, calibrated risk-probability, or food-safety claims.
See `beef_dataset_assessment.md` for source provenance, license, checksum, and
limitations. No training on simulated poultry labels is substituted for real data.

## Baseline and split

- Target: the source's four quality classes, ordered `excellent`, `good`,
  `acceptable`, `spoiled`.
- Estimator: scikit-learn `DummyClassifier(strategy="most_frequent")`.
  It learns the most common label from training rows only. There are no predictors:
  no gas sensors, TVC labels, elapsed time, future data, or temperatures enter it.
- Training: TS1, TS2, TS3 (6,480 rows; three beef cuts).
- Validation: TS4 (2,160 rows; a separate beef cut).
- Reserved final test: TS5. The script does not read or score its CSV.
  Initial dataset assessment profiled it before this split was fixed; it is not
  claimed to be entirely unseen. The later
  [remaining-time regression experiment](beef_remaining_life.md) evaluates TS5
  separately; this classification baseline still does not.
- No row-wise random split, tuning, preprocessing fitting, or GPU is involved.
  Only four development series are loaded, with archive/CSV hashes in the report.
- `class` and `TVC` must not become predictors in a future spoilage classifier.
  Future learned models should use the same split and metric ordering for a fair
  comparison. Sensor availability and label methodology still need review for #34.

The constant predictor establishes the minimum comparison for this classification
task. A high baseline accuracy can simply reflect the prevalence of `spoiled`;
macro F1 and each class's recall are necessary to expose this.
No independent binary risk classifier or shelf-life regressor is supported by
this baseline, so no additional metrics for such tasks are invented.

## Reproduce from the repository root

After creating a Python environment, install the existing manifest dependencies.
No new packages or CUDA are needed. PowerShell with the project Conda environment:

```powershell
.\.conda-env\python.exe -m pip install -e ".\services\ml[dev]"
.\.conda-env\python.exe -m pytest services\ml\tests\test_beef_baseline.py -q
.\.conda-env\python.exe services\ml\scripts\evaluate_beef_baseline.py --input data\raw\beef\mwmhh766fc-3.zip --output data\processed\beef\baseline_validation.json
```

For standard Windows venvs, substitute `.\.venv\Scripts\python.exe`.
Use an unchanged version-3 archive obtained through the source page. Both the
original ZIP and the browser's single-file wrapper are accepted, but the original
archive must match the pinned SHA-256. Invalid checksums, missing/invalid data,
unknown labels, and nonconsecutive minutes fail explicitly.

The JSON report includes runtime library versions, provenance, split,
development-series profiles, class counts, all metrics below, and limitations.
Raw data and generated reports stay in ignored `data/raw` and `data/processed`.
This document records the comparison results in version control.

## Recorded validation results

The training majority is `spoiled` (2,520 of 6,480 training labels).
The other training counts are excellent 960, good 1,740, acceptable 1,260.
The predictor labels every validation row `spoiled`.

- Validation accuracy: **0.388889**.
- Validation macro F1: **0.140000**.
- Excellent: support 360; precision 0; recall 0; F1 0.
- Good: support 540; precision 0; recall 0; F1 0.
- Acceptable: support 420; precision 0; recall 0; F1 0.
- Spoiled: support 840; precision 0.388889; recall 1; F1 0.56.

Undefined precision/recall/F1 denominators are reported as zero, not omitted.
Confusion matrix, rows actual and columns predicted, in the class order above:

```text
0  0  0  360
0  0  0  540
0  0  0  420
0  0  0  840
```

These are validation-set label-classification metrics, not poultry reference
reproduction or held-out test performance. One validation beef cut and strongly
correlated minute labels cannot establish generalization across products,
facilities, or temperatures. No numerical acceptance target is invented.

## Issue mapping and remaining gates

- Baseline selected and implemented for the approved classification task.
- Precision/recall/F1, macro F1, accuracy, and confusion matrix measured on TS4.
- Commands and results recorded for a future CPU-only learned-model comparison.

This implements #33 within the explicitly approved experimental scope; it does
not complete #34-#36, change their acceptance criteria, close #6, or approve
integrating a beef classifier into the poultry application's API.
