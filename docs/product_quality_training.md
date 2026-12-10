# CPU-only product quality training (#34)

This is the approved extension of the beef classification baseline in
`beef_baseline.md`. It does not replace the poultry shelf-life equation, add
product categories to the application, or estimate remaining shelf-life hours.
There is no GUI training action or automatic retraining during prediction.

## Train the supplied beef data

From the repository root, using the existing Python environment:

```powershell
.\.conda-env\python.exe services\ml\scripts\train_product_quality.py `
  --beef-archive data\raw\beef\mwmhh766fc-3.zip `
  --product-id beef `
  --artifact-dir models\artifacts\beef\run1 `
  --results-dir data\processed\beef\run1
```

For standard Windows virtual environments use `.\.venv\Scripts\python.exe`.
Choose a new run directory on subsequent runs: existing output files are never
silently overwritten. The source ZIP must pass the version-3 checksum check.

The script fits scaled logistic regression and a random forest on TS1-TS3,
compares both with the #33 majority baseline on TS4, and saves the candidate
with highest validation macro F1 (then accuracy, then model name as tie-breaks).
Hyperparameters are fixed in code, not searched on validation. The validation
scores used for selection remain exploratory. TS5 is not read or evaluated by
this classification CLI. The separate
[remaining-time regression experiment](beef_remaining_life.md) now reports its
single final TS5 evaluation; it must not be described as an entirely untouched
dataset holdout for future development.

Outputs:

- `models\artifacts\beef\run1\quality_classifier.joblib`: selected fitted pipeline
  or estimator, exact feature order, product identity, input assumptions, model
  configurations, source hashes, and dependency versions.
  Current artifacts also record the input schema, one-minute interval, and
  per-feature training-support bounds required by the quality serving API.
- `data\processed\beef\run1\validation_metrics.json`: both models' and baselines'
  metrics, provenance, split, limitations, and selected model identity.
- `data\processed\beef\run1\validation_predictions.csv`: validation labels and
  both candidate predictions, keyed by product, series, and minute.

These are ignored runtime/training outputs, not committed datasets or models.
Only load trusted project-created joblib artifacts; joblib loading executes pickle
content. Match the recorded Python/scikit-learn dependency versions for reuse.

## Features and baseline checks

Inputs are one-minute Celsius observations from a known storage start. Each row
represents one completed minute. Cumulative features reset for each independent
batch/series and use no observations after the row being predicted:

- Elapsed storage minutes.
- Current temperature.
- Expanding mean and peak temperature.
- Cumulative degree-hours above 4 C (a descriptive project feature, not a
  biological spoilage threshold).

TVC, gas sensors, quality labels, product/batch IDs, and future readings are not
predictors. A separate age-only random forest shows how much classification can
be explained without temperature; it is a diagnostic comparator, not a candidate
quietly substituted for the exposure model.

Random forests use one CPU worker, with 100 trees, depth at most 8, minimum leaf
size 30, and seed 42. Logistic regression uses training-only standardization,
at most 2,000 iterations, and seed 42. No CUDA, deep-learning framework, or
additional dependencies are required.

## Recorded beef validation results

- Majority baseline: accuracy 0.388889; macro F1 0.140000.
- Logistic regression: accuracy 0.930556; macro F1 0.924070.
- Random forest (selected exposure candidate): accuracy 0.969907; macro F1 0.969248.
- Age-only random forest: accuracy 0.972222; macro F1 0.972149.

**The age-only comparator performs slightly better than the temperature-exposure
candidate.** These scores do not demonstrate that temperature exposure adds
predictive value. Classes change at similar storage ages across these few cuts,
so elapsed time can explain much of the apparent accuracy. Do not present
96.99% as general refrigerated spoilage accuracy.

Training temperatures span 29.1-39.8 C. This does not support applying the artifact
to the Zenodo cold-room data, poultry, or arbitrary products. The experiment has
only three training cuts and one validation cut, with correlated minute labels.
Label sampling/assignment methodology still needs independent review. There is
no calibrated probability, food-safety guarantee, or shelf-life regression target.

## Train a new labeled product dataset

The same CLI accepts separate training and validation CSVs:

```powershell
.\.conda-env\python.exe services\ml\scripts\train_product_quality.py `
  --train-csv data\raw\my_product\train.csv `
  --validation-csv data\raw\my_product\validation.csv `
  --product-id my_product `
  --artifact-dir models\artifacts\my_product\run1 `
  --results-dir data\processed\my_product\run1
```

Both CSVs must have these columns:

```csv
product_id,series_id,minute,temperature_c,quality_class
```

- `product_id`: exactly the product passed to the CLI; one product per run,
  at most 128 characters, nonempty and unpadded.
- `series_id`: globally distinct batch/cut identifiers, disjoint between splits.
  Do not rename parts of the same physical batch to manufacture a split.
- `minute`: consecutive integers from 1, starting at actual storage start for
  each series. Truncated windows with unknown product age are not accepted.
- `temperature_c`: finite, observed Celsius temperature, with no gaps.
  The shared ingestion range is -40 to 80 C; accepting a value does not establish
  model validity at that temperature.
- `quality_class`: measured `excellent`, `good`, `acceptable`, or `spoiled`.
  Training requires at least two observed classes. Do not invent labels from the
  temperatures or reuse poultry-equation outputs as real beef measurements.

Extra columns are ignored as predictors. Raw source formats require explicit
conversion to this schema; the tool does not guess product identity, Celsius
conversion, missing labels, batch membership, or independent held-out partitions.
The user must document dataset license, source methodology, and appropriate class
definitions. Matching column names alone does not establish scientific suitability.
Keep an additional final test set outside the supplied CSVs.

An unlabeled manager's temperature upload remains **inference input**, not
training data. The CLI prepares an artifact; the separate
[quality inference API](product_quality_inference.md) serves it with product,
temperature-support, and history validation. Artifacts created before #35 must
be regenerated to include support metadata. GUI integration and deployment
approval remain separate.

## Checks and scope

```powershell
.\.conda-env\python.exe -m pytest services\ml\tests\test_beef_training.py services\ml\tests\test_beef_baseline.py -q
```

Tests cover causal features and batch resets, invalid data, disjoint splits,
saved-model prediction round trips, and the new-product CLI.
This implements training/artifact groundwork for the approved classification
scope of #34, not the original shelf-life regression requirement. The existing
poultry API and its limits are unchanged; #34 is not automatically closed.
