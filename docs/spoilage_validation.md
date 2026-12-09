# Spoilage inference validation (#36)

## Evidence and acceptance criteria

Report date: December 9, 2026. Validated source revision:
`d02d224fa7229b631600b8179eab2f6b6b690cc5` (`feat: beef quali prediction`).
This report consolidates existing tests and saved model evaluations. It does
not add tests, retrain models, repeat the final TS5 evaluation, or close #36.

The three #36 acceptance criteria map to the following evidence:

1. **Focused pytest cases for unsupported products, missing features, and invalid
   exposure histories:** the inference suites and coverage described below.
   Direct remaining-life endpoint coverage still has the explicitly listed gaps.
2. **Task-appropriate model/baseline metrics and supported categories:** the
   supported-scope, classification, remaining-time, and poultry-reference sections.
3. **Inference limitations and exclusion of hypothetical storage-scenario
   comparisons:** the limitations and scope-exclusion sections.

Passing implementation tests is not proof of predictive generalization or food
safety. #36 specifies no minimum classification accuracy or regression score;
results must be reported honestly rather than compared with an invented cutoff.

## Supported scope

- **Beef quality classification:** `POST /api/v1/predictions/quality`, with
  `product_id: "beef"` for the evaluated artifact. Outputs `excellent`, `good`,
  `acceptable`, or `spoiled`; not a calibrated probability or remaining hours.
  Other products require separately trained and validated artifacts; the generic
  training CLI alone does not establish support for them.
- **Experimental beef remaining time:** `POST /api/v1/predictions/remaining-life`,
  beef only. Outputs `estimated_hours_to_spoiled_label`, not validated refrigerated
  shelf life. The selected model's only active predictor is elapsed minutes.
- **Published poultry equation:** `POST /api/v1/predictions/shelf-life`,
  `FRESH_POULTRY_AEROBIC` only. Outputs modeled remaining hours and project-defined
  risk levels using the published growth equation, not trained ML.

Both beef artifacts require complete consecutive one-minute Celsius history
from a known storage/recording start, finite measurements, and product identity.
Their observed training range is 29.1-39.8 C, with a maximum age of 2,160 minutes.
Every temperature and the final derived exposure features are checked against
training support. Refrigerated Zenodo histories cannot be substituted.
Temperature remains a required compatibility check for the age-only regressor,
not an active predictor of its estimate.

Poultry has a different contract: 60-20,160 timestamped minutes, bounded initial
count/physiological-state assumptions, and limited interpolation of interior null
runs. Observed exposure outside 0-30 C is flagged as extrapolation; future
temperature must be within 0-30 C. It does not use a beef artifact.

Detailed contracts and commands:
[quality inference](product_quality_inference.md),
[beef remaining time](beef_remaining_life.md), and
[poultry shelf life](shelf_life.md).

## Recorded test execution

The inference run on December 9, 2026, at the source revision above completed with
**115 passed, 1 warning**. The warning is the existing Starlette/AnyIO
`BlockingPortal` deprecation, not a failed inference assertion.

From the repository root in PowerShell:

```powershell
.\.conda-env\python.exe -m pytest `
  services\ml\tests\test_beef_remaining_life.py `
  services\ml\tests\test_quality_inference.py `
  services\ml\tests\test_shelf_life.py -q --tb=short
```

For a standard Windows virtual environment, substitute
`.\.venv\Scripts\python.exe`. Recorded environment:

- Python 3.11.18; FastAPI 0.115.12; pytest 8.3.5; HTTPX 0.28.1.
- NumPy 2.4.6; pandas 2.3.3; scikit-learn 1.9.1; joblib 1.6.0.
- CPU-only training; random forests use seed 42 and one worker. The artifact's
  recorded Python/NumPy/pandas/scikit-learn/joblib versions must match serving.

These are local Python unit/HTTP contract tests. The
[shared fixture](../services/ml/tests/conftest.py) mocks MongoDB audit writes.
They verify requested audit events, not successful persistence in a real
database, a fresh-stack deployment, or a JavaFX/Spring Boot user journey.
Model-fitting tests use synthetic fixtures; a fixture called TS5 is not the
real held-out cut and does not repeat its predictive evaluation.

## Test coverage and remaining gaps

### Quality classifier

[test_quality_inference.py](../services/ml/tests/test_quality_inference.py)
covers unsupported products/tasks, missing product/storage-start/temperature
fields, unknown start, empty histories, null/nonfinite/nonnumeric temperatures,
gaps, duplicated/reversed/non-starting minutes, fractional minutes, and extra
labels/model paths. It also checks:

- Temperature, duration, and cumulative-feature support rejection with 422.
- Missing, corrupt, legacy, wrong-task, wrong-feature/class, version-mismatched,
  or misidentified artifacts returning 503.
- Malformed class output or estimator failure returning 500, not a prediction.
- Saved-estimator/API consistency, exposure factors, artifact identity,
  limitations, independent readiness, and audited success/failure.

Representative cases include `test_rejects_bad_history_and_training_features`,
`test_rejects_age_extrapolation_and_cumulative_exposure_extrapolation`, and
`test_unavailable_artifact_returns_503_and_failed_audit`.

### Remaining-time regressor

[test_beef_remaining_life.py](../services/ml/tests/test_beef_remaining_life.py)
covers unsupported product/task/future assumptions, unknown start, truncated
history, cold/null temperatures, forbidden labels/future-temperature overrides,
serializable NaN rejection, missing/corrupt/wrong-target artifacts, and invalid
numeric output. It also checks:

- Label-derived targets and zero targets at/after the recorded event.
- Explicit rejection of right-censored, initially spoiled, or label-reversing
  cuts; disjoint training/validation cuts.
- Validation-based selection, training-only fitted state, and final-evaluation
  isolation without modifying the model.
- Development loading that does not parse TS5, a separate test-only loader,
  and CLI refusal to overwrite existing training/final-evaluation outputs.
- Saved-estimator/API consistency, target units, actual active predictors,
  descriptive exposure factors, flags, readiness, and audit metadata.
- Identical nonnegative postprocessing in evaluation/serving, with an explicit
  flag when a negative raw estimate is floored to zero.

Representative cases include
`test_remaining_api_rejects_unsupported_predictions`,
`test_saved_model_uses_training_only_and_final_test_cannot_change_selection`,
and `test_remaining_api_matches_artifact_and_records_no_raw_history`.

**Remaining direct endpoint coverage:** missing required keys/temperature,
gapped/duplicated/reordered minutes, and maximum supported age are not all
independently parameterized on the remaining-life route. The
[shared request/service validation](../services/ml/src/cold_storage_ml/product_inference.py)
is exercised through the quality route for those cases. Direct regression-route
cases would make #36 evidence stronger; this document does not claim they exist.

### Poultry equation and shared training safeguards

[test_shelf_life.py](../services/ml/tests/test_shelf_life.py) covers published
references, calculation units, growth/lag behavior, risk boundaries, zero
remaining hours after the modeled event, interpolation limits, invalid product
parameters, and malformed timestamp/temperature histories. Most invalid-history
cases exercise request/model validation directly; HTTP cases additionally cover
unsupported category, extreme growth errors, valid inference, and audit events.

Additional causal-feature, training-only preprocessing, split-leakage, archive
checksum, and majority-baseline checks exist in
[test_beef_training.py](../services/ml/tests/test_beef_training.py) and
[test_beef_baseline.py](../services/ml/tests/test_beef_baseline.py).
These two files are not included in the 115-test command above. For a broader
ML regression run, use `.\.conda-env\python.exe -m pytest services\ml\tests -q`;
the 115-pass result must not be presented as that full-suite result.

## Dataset, splits, and selection

Beef source: Wijaya, Dedy Rahman; Sarno, Riyanarto; Zulaika, Enny (2018),
*Electronic nose dataset for beef quality monitoring under an uncontrolled
environment*, [Mendeley version 3](https://doi.org/10.17632/mwmhh766fc.3),
CC BY 4.0. There are five independent cuts, each with 2,160 correlated minute
rows: **five experiments, not 10,800 independent experiments**.

- Training: TS1-TS3, 6,480 rows; fitted preprocessing uses training only.
- Validation: TS4, 2,160 rows; used for selection, not an independent final test.
- Final predictive test: TS5, 2,160 rows; scored once for the frozen remaining-time
  model. It was structurally profiled during the initial dataset assessment, so
  it must not be called completely unseen.
- Classification results below are TS4 validation results only. The classification
  CLI never scores TS5; regression's TS5 result is not classifier test evidence.
- The deployed estimators remain training-only; validation/test data are not
  added to their fitted state after evaluation.

Classification selects the exposure candidate by highest validation macro F1,
then accuracy, then model name; its age-only model is a diagnostic comparator.
Remaining-time regression explicitly allows an age-only candidate, selecting
lowest validation pre-spoilage MAE, then all-minute RMSE, then model name.
See the training/model guides for fixed configurations, not a test-tuned search.

## Classification results: TS4 validation only

Accuracy and macro F1, respectively:

- Training-majority baseline: **0.388889; 0.140000**.
- Scaled logistic regression: **0.930556; 0.924070**.
- Selected temperature-plus-age random forest: **0.969907; 0.969248**.
- Age-only random-forest comparator: **0.972222; 0.972149**.

For the selected classifier, precision / recall / F1 / support:

- `excellent`: 1.000000 / 0.986111 / 0.993007 / 360.
- `good`: 0.990826 / 1.000000 / 0.995392 / 540.
- `acceptable`: 1.000000 / 0.857143 / 0.923077 / 420.
- `spoiled`: 0.933333 / 1.000000 / 0.965517 / 840.

Confusion matrix: rows are actual, columns predicted; both use
`excellent`, `good`, `acceptable`, `spoiled` in that order.

```text
355    5    0    0
  0  540    0    0
  0    0  360   60
  0    0    0  840
```

Undefined precision/recall/F1 denominators are reported as zero by the metric
helper. The age-only comparator performs slightly better than the selected
exposure classifier. These validation scores do not establish temperature
benefit, refrigerated accuracy, or calibrated spoilage risk.

## Remaining-time results

Operational target:

```text
remaining_hours = max(0, first_spoiled_minute - minute) / 60
```

It uses the source class boundary, not a newly invented TVC threshold or a
separately measured physical shelf-life endpoint. The selected model is
**age-only random forest**, with `elapsed_minutes` as its sole active predictor.

TS4 pre-spoilage validation MAE / RMSE, in hours:

- Scaled ridge, temperature plus age: **1.702172 / 1.836800**.
- Random forest, temperature plus age: **0.945309 / 1.020112**.
- Selected age-only random forest: **0.068778 / 0.155438**.
- Training-median event countdown: **0.977652 / 0.984925**.

Frozen-model final TS5 MAE / RMSE, in hours:

- Before the spoiled label, 1,320 rows: **0.068778 / 0.155438**.
- At/after the label, 840 rows: **0.106920 / 0.268004**.
- All minutes, 2,160 rows: **0.083611 / 0.206633**.

Countdown baseline on TS5:

- Before the spoiled label: **0.977652 / 0.984925**.
- At/after the label: **0.000000 / 0.000000**.
- All minutes: **0.597454 / 0.769952**.

The test contains one independent cut, so its per-cut all-minute MAE and
macro-series MAE are both 0.083611 h. Zero TS5 rows fall outside the recorded
marginal feature bounds. The evaluator scores every test row and reports such
bound violations rather than silently discarding them; production additionally
rejects unsupported full histories.

The selected estimator and age-only comparator are the same fitted model, not
independent confirmations. Training event minutes are 1201, 1501, and 1261;
their mean is 1321. Both TS4 and TS5 also first become `spoiled` at minute 1321.
An age-only model therefore sees identical evaluation age/target curves and a
particularly favorable event time. The identical validation/test scores do not
establish robustness. Roughly four minutes of label-target MAE is **not**
four-minute physical spoilage accuracy.

## Poultry: published-reference reproduction

The published equation is version `tsaloumi2022-v1`, based on
[Tsaloumi et al. (2022)](https://doi.org/10.1016/j.psj.2022.101985).
With no lag, calculated versus published total shelf life is:

- 0 C, initial log count 2: **25.950883 vs 25.2 days**, relative error 2.979694%.
- 4 C, initial log count 2: **9.563867 vs 9.3 days**, relative error 2.837281%.
- 8 C, initial log count 2: **4.929202 vs 4.8 days**, relative error 2.691711%.
- 4 C, initial log count 3: **7.651094 vs 7.5 days**, relative error 2.014583%.
- 4 C, initial log count 4: **5.738320 vs 5.6 days**, relative error 2.470005%.

All five satisfy the documented 5% tolerance for rounded published parameters.
This checks implementation/reference consistency, not accuracy on measured
held-out product outcomes. Synthetic cold/warm/dynamic calculations are not
counted as empirical model-validation metrics.

## Saved evidence and integrity

Results were read from existing reports; real TS5 was not rescored for this
document. Paths below are relative to the repository root:

- Classifier: `data\processed\beef\serving_v1\validation_metrics.json`.
- Regression development:
  `data\processed\beef\remaining_life\run1\validation_metrics.json`.
- Regression final:
  `data\processed\beef\remaining_life\run1\final_test\test_metrics.json`.
- Corresponding `validation_predictions.csv` / `test_predictions.csv` files
  retain per-minute targets and predictions.

Recorded source identities and verified artifact SHA-256 hashes:

- Original version-3 source ZIP:
  `772bc2c75f2ac4b785538ea38311bdefaee65059b3391b080b4da5ea619963e3`.
- Download-All wrapper:
  `ba0c24c430ffef44b30137a96e170952b35681062e41d0880cd885de7ffd4212`.
- TS5 CSV recorded by the final evaluator:
  `0305332781669adf518b8ef1378d75b92ed7c2424814f548bd70c39ee54eb164`.
- `models\artifacts\quality\quality_classifier.joblib`:
  `c2f1b3e63ec22c0b65edf02d6cbf87553ae93550241c452ed8901ebdcb84d5b2`.
- `models\artifacts\beef\remaining_life\remaining_life_regressor.joblib`:
  `e5d0cb389d451eaa11cbf09d5924174d48c16c6843cda43083884b566ff52300`;
  this matches the final evaluator's recorded artifact hash.

Development CSV hashes, fixed configurations, seed, runtime versions, and split
are recorded in the JSON provenance. Raw datasets, fitted joblib artifacts, and
generated output reports are ignored, not committed. This versioned document
preserves the reviewable result summary. Only load trusted project-created
artifacts; requests cannot supply model paths.

Inspect the existing final evidence without rerunning training/evaluation:

```powershell
Get-Content -Raw data\processed\beef\remaining_life\run1\final_test\test_metrics.json
Get-FileHash models\artifacts\beef\remaining_life\remaining_life_regressor.joblib -Algorithm SHA256
```

Reproduction commands for training/final evaluation are in
[beef_remaining_life.md](beef_remaining_life.md); the final-evaluation command is
an archival workflow step, not a development loop. Repeating evaluation into
another directory does not create a new independent test set.

## Limitations, exclusions, and follow-up

- Five independent warm-ambient cuts and one favorable final test cut cannot
  establish generalization across batches, products, or refrigerated storage.
- Minute labels are correlated and class changes occur on hourly boundaries.
  Label measurement/assignment and physical event timing remain unverified;
  numeric target resolution is not measurement precision.
- Elapsed age dominates this experiment. Descriptive temperature factors do
  not demonstrate thermal sensitivity or explain a temperature-driven cause.
- Future conditions are assumed similar to the recorded warm experiments.
  The beef regressor cannot answer how refrigeration at a specified future
  temperature would change remaining life.
- No calibrated probability, justified prediction interval, pathogen/safety
  guarantee, or empirical refrigerated shelf-life validation is provided.
  Poultry risk cutoffs are project conventions, not calibrated probabilities.
- Unit/API tests with mocked MongoDB do not certify actual database persistence,
  Java integration, GUI behavior, deployment readiness, or the whole milestone.

**Hypothetical storage-scenario comparisons remain excluded.** No side-by-side
what-if comparison endpoint, workflow, UI, or performance claim is added.
Existing poultry temperature-variation/invariant tests and the synthetic
calculation comparisons in
[evaluate_shelf_life.py](../services/ml/scripts/evaluate_shelf_life.py) are internal
mathematical/reference checks, not a supported storage-scenario comparison
feature or measured-outcome validation.

Future work needs more independent batches at relevant refrigerated temperatures,
verified endpoint/sampling methodology, packaging and initial-quality information,
and new-condition evaluation before temperature effects or uncertainty can be
validated. Administrator temperature uploads remain inference inputs, not new
labeled training examples.

Before closing #36, attach this document, the implementation/test references,
tested source revision, and recorded test output to the issue. Acknowledge the
direct endpoint coverage gaps above rather than implying they were filled by
documentation. Issue closure does not complete the entire milestone or replace
separate integration/acceptance testing.
