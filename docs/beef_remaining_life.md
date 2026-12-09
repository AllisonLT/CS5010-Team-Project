# Experimental beef time-to-spoiled-label regression

This is the approved small-data remaining-time experiment extending #34/#35.
It does not replace the published poultry equation or the separate four-class
beef classifier. No synthetic poultry labels, external training data, CUDA,
Java/GUI integration, or storage-scenario comparisons are added.

## Dataset and operational target

Source: Wijaya, Dedy Rahman; Sarno, Riyanarto; Zulaika, Enny (2018).
*Electronic nose dataset for beef quality monitoring under an uncontrolled
environment*, version 3, [DOI 10.17632/mwmhh766fc.3](https://doi.org/10.17632/mwmhh766fc.3),
CC BY 4.0. Checksums and archive attribution are in
[beef_dataset_assessment.md](beef_dataset_assessment.md).

For each cut, the event is the **first recorded `spoiled` class**, provided that
the cut starts non-spoiled and all subsequent labels remain spoiled:

```text
remaining_hours = max(0, first_spoiled_minute - minute) / 60
```

This is a derived, label-defined remaining-time target, not a separately measured
remaining-shelf-life value. TVC is not used to invent a microbial threshold.
The [source metadata](https://api.datacite.org/dois/10.17632/mwmhh766fc.3)
describes quality classes and microbial labels but does not independently resolve
their sampling/assignment methodology. Observed class transitions occur on hourly
boundaries. A boundary at minute 1321 is not evidence that physical spoilage was
measured to one-minute precision; the underlying event uncertainty is unquantified.

Initially spoiled cuts have an unknown earlier event; cuts never recorded as
spoiled are right-censored. Both are explicitly rejected by this simple regression
pipeline, as are reversals after the first spoiled label. No event is invented at
the end of a recording. This is not a survival model supporting censored targets.
The target is zero at/after the recorded event. Predictions are floored at zero
in both evaluation and serving; the API flags when that floor is applied.

## Split, predictors, and selection

- Train: TS1-TS3, 6,480 rows, **three independent cuts**.
- Validation/model selection: TS4, 2,160 rows, one cut.
- Final predictive test: TS5, 2,160 rows, one cut, evaluated once after selection
  and development were frozen. TS5 had already been structurally profiled during
  initial dataset assessment; it must not be called completely unseen.
- The deployed estimator and all fitted preprocessing remain training-only.
  The final evaluation does not fit, tune, select, or modify any estimator.

The full input contract is complete consecutive one-minute Celsius history from
a known storage/recording start. Minute 1 is treated as one completed bin.
The experiment uses the existing causal features: elapsed minutes, current
temperature, expanding mean/peak temperature, and degree-hours above 4 C.
The 4 C reference is a descriptive feature convention, not a biological threshold.
Quality labels, TVC, gas sensors, future observations, series IDs, and event
times never enter predictors. Future labels are used only to construct targets.

Fixed candidates, chosen before opening the final test:

- Training-only StandardScaler plus Ridge (`alpha=1`, `solver="svd"`).
- Temperature-plus-age random forest.
- Age-only random forest, explicitly eligible for selection with user approval.
  A saved ColumnTransformer drops all predictors except `elapsed_minutes`.

Forests use 100 trees, depth 8, minimum leaf size 30, seed 42, and one CPU worker.
Selection minimizes validation **pre-spoilage MAE**, then all-minute RMSE,
then model name. Evaluating pre-spoilage rows separately prevents the many
zero-target post-event rows from disguising poor early predictions.
The simple countdown baseline subtracts elapsed time from the median of the
three training event times; validation/test event times do not fit that baseline.

**Selected: `age_only_random_forest`; active predictor: `elapsed_minutes` only.**
The API still requires temperatures to reject histories outside the experiment's
support, not because this selected model models warming/cooling effects.
Observed exposure summaries are descriptive, not explanations of its prediction.

## Recorded results

Validation pre-spoilage MAE, in hours:

- Ridge, temperature plus age: 1.702172.
- Random forest, temperature plus age: 0.945309.
- Age-only random forest, selected: **0.068778**.
- Training-median event countdown: 0.977652.

The single final TS5 evaluation of the frozen selected artifact gives:

- Pre-spoilage: MAE **0.068778 h**, RMSE **0.155438 h**, 1,320 rows.
- All minutes: MAE **0.083611 h**, RMSE **0.206633 h**, 2,160 rows.
- At/after the spoiled label: MAE 0.106920 h, 840 rows.
- Countdown baseline: pre-spoilage MAE 0.977652 h; all-minute MAE 0.597454 h.
- Zero TS5 rows fall outside the recorded marginal training-feature bounds.

The age-only comparator and selected estimator are the **same fitted model**,
not two independent confirmations. TS4 and TS5 both first become `spoiled` at
minute 1321. The training event minutes are 1201, 1501, and 1261; their mean also
equals 1321. Since both evaluation cuts have the same age/target curve and the
selected model ignores temperature, their identical scores are expected and
particularly favorable. Do not interpret roughly four minutes of label-target
MAE as four-minute physical shelf-life accuracy or a reliable uncertainty bound.
No benefit from temperature is demonstrated.

Final artifact SHA-256:
`e5d0cb389d451eaa11cbf09d5924174d48c16c6843cda43083884b566ff52300`.
It was not retrained after final evaluation. Raw data, fitted models, and generated
reports are ignored; these recorded results/documentation are versioned.

## Reproduce training

Use the existing project environment from the repository root. Standard Windows
venvs substitute `.\.venv\Scripts\python.exe` for the Conda executable below.
No additional dependencies are required.

```powershell
.\.conda-env\python.exe services\ml\scripts\train_beef_remaining_life.py `
  --beef-archive data\raw\beef\mwmhh766fc-3.zip `
  --artifact-dir models\artifacts\beef\remaining_life `
  --results-dir data\processed\beef\remaining_life\run1
```

Training reads only TS1-TS4. It saves:

- `models\artifacts\beef\remaining_life\remaining_life_regressor.joblib`: selected
  training-only pipeline, age-only comparison pipeline, target definition, active
  predictors, feature order/support, source hashes, dependency versions, fixed
  configurations, split, selection rule, and limitations.
- `data\processed\beef\remaining_life\run1\validation_metrics.json`: candidate and
  baseline results, per-cut event profiles, and reproducibility metadata.
- `data\processed\beef\remaining_life\run1\validation_predictions.csv`: true targets
  and predictions for every validation minute.

Choose new directories for new runs; existing output files are not overwritten.
Never tune choices using a final test result. The following is the **separate
final evaluation step**, already performed for the recorded run, not a command
to repeat during development:

```powershell
.\.conda-env\python.exe services\ml\scripts\evaluate_beef_remaining_life.py `
  --beef-archive data\raw\beef\mwmhh766fc-3.zip `
  --artifact-path models\artifacts\beef\remaining_life\remaining_life_regressor.joblib `
  --results-dir data\processed\beef\remaining_life\run1\final_test
```

The evaluator opens only TS5 and saves `test_metrics.json` and
`test_predictions.csv`, including the frozen artifact hash, test-source hash,
all-minute/pre-event/post-event metrics, per-cut results, and feature-bound
extrapolation flags. It scores all test rows for transparency, even when bounds
would reject a production request. It refuses to overwrite an existing final
report. A new output directory is not permission to repeatedly inspect the
holdout or tune on its results.

## Run and request a prediction

Only load trusted project-created artifacts: joblib/pickle executes code.
Serving checks the target/units, selected estimator, actual input feature names,
active predictors, support bounds, and exact recorded Python, NumPy, pandas,
scikit-learn, and joblib versions. Match the environment or retrain.
No training happens at request time.

```powershell
$env:BEEF_REMAINING_LIFE_ARTIFACT_PATH = (Resolve-Path models\artifacts\beef\remaining_life\remaining_life_regressor.joblib).Path
.\.conda-env\python.exe -m uvicorn cold_storage_ml.app:app --host 127.0.0.1 --port 8000
```

That artifact location is also the default when running from the repository root.
Artifacts are cached per process; restart after changing the file/environment.
From a second PowerShell terminal:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/api/v1/remaining-life/ready | ConvertTo-Json -Depth 10

$body = @{
  product_id = 'beef'
  storage_start_known = $true
  task = 'beef_time_to_spoiled_label'
  future_assumption = 'continuation_similar_to_observed_warm_ambient_experiments'
  interval_minutes = 1
  history = @(@{ minute = 1; temperature_c = 35.0 })
} | ConvertTo-Json -Depth 10

Invoke-RestMethod -Method Post `
  -Uri http://127.0.0.1:8000/api/v1/predictions/remaining-life `
  -ContentType 'application/json' -Body $body | ConvertTo-Json -Depth 10
```

The one-minute example demonstrates the interface; real requests require the
complete history up to the prediction time, not an arbitrary truncated window.
Required fields are `product_id`, `storage_start_known: true`, and `history`.
`task`, `future_assumption`, and `interval_minutes` default to the shown values;
other values are rejected. Product must be beef. Minutes must be integers 1..N
in order, up to 2,160 for this artifact; temperatures must be finite numeric
Celsius values. Every temperature and the final derived features are checked
against training support. There are no gaps or interpolation.
Labels, microbial measurements, model paths, arbitrary extra fields, and a
`future_temperature_c` override are rejected.

The result includes `estimated_hours_to_spoiled_label`, `target_unit: "hours"`,
the target/future assumptions, `active_predictors`, model SHA-256, descriptive
`observed_factors`, flags, and limitations. The selected model reports
`AGE_ONLY_MODEL_SELECTED` and `NO_DEMONSTRATED_TEMPERATURE_BENEFIT`.
It does **not** return calibrated risk/probability, a confidence interval, a
food-safety decision, or the poultry `remaining_shelf_life_hours` field.

Errors: 422 for invalid/unsupported requests; 503 for missing/incompatible
artifacts; 500 for failed or invalid estimator output. Failed inference never
falls back to the poultry equation or a fabricated countdown. Audit success/
failure follows the existing ML audit mechanism without raw temperature histories.
No temperature-threshold warning is created from this regression result.
Forecast, quality, and remaining-time readiness remain independent.

## Limitations and future work

The README contains a quotable limitations/future-work paragraph. In particular:
five independent cuts and a single favorable test cut cannot establish reliable
generalization; repeated minute labels do not overcome this. Temperatures span
29.1-39.8 C, not refrigerated storage. The future-continuation assumption refers
to similar uncontrolled warm experiments, not a specified future refrigeration
regime. Even a zero estimate is a prediction about a class boundary, not a
safety determination.

Future training needs independent batches at diverse refrigerated temperatures,
verified spoilage endpoints and measurement timing, product/packaging/initial
quality information, controlled or recorded future exposure, and evaluation
across genuinely new batches/conditions. Uncertainty calibration and censored
event modeling need more such data. Unlabeled administrator CSVs remain inference
inputs, not new training labels. Do not pair unrelated Zenodo temperatures with
beef labels or report synthetic equation targets as measured outcomes.
