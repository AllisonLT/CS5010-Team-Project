# Experimental product quality inference (#35)

`POST /api/v1/predictions/quality` serves the CPU classifier from
[product quality training](product_quality_training.md). It predicts a measured
quality **class**, not temperature, remaining shelf-life hours, calibrated risk,
or food safety. The published poultry endpoint `/api/v1/predictions/shelf-life`
is unchanged. This API is not yet wired into Spring Boot or JavaFX.

## Prepare a serving artifact

Run from the repository root in the same Python environment used for serving.
On this checkout, use `.\.conda-env\python.exe`; a standard virtual environment
uses `.\.venv\Scripts\python.exe`.

```powershell
.\.conda-env\python.exe services\ml\scripts\train_product_quality.py `
  --beef-archive data\raw\beef\mwmhh766fc-3.zip `
  --product-id beef `
  --artifact-dir models\artifacts\quality `
  --results-dir data\processed\beef\serving_v1
```

Choose new output directories if those files already exist. The training script
now saves per-feature training-support bounds and input-schema metadata.
**Older artifacts, including the original beef `run1`, must be regenerated**;
the service refuses them instead of inventing missing support information.
This does not change classification parameters, splits, or selection. The
classifier CLI still does not evaluate TS5. A separately approved
[remaining-time regression experiment](beef_remaining_life.md) now records a
single final TS5 evaluation after freezing its selection.

The default artifact is `models\artifacts\quality\quality_classifier.joblib`.
To use a different locally trained product/run, configure a file path in the
server environment, never in the request:

```powershell
$env:QUALITY_ARTIFACT_PATH = (Resolve-Path models\artifacts\quality\quality_classifier.joblib).Path
.\.conda-env\python.exe -m uvicorn cold_storage_ml.app:app --host 127.0.0.1 --port 8000
```

Only load trusted project-created artifacts: joblib/pickle can execute code.
The loader checks the metadata schema, selected estimator type, actual feature
order/classes, support bounds, and recorded Python, NumPy, pandas, scikit-learn,
and joblib versions. All recorded versions must match exactly. Use the matching
environment or retrain; do not edit the version metadata to bypass checks.

The artifact is loaded lazily and cached per process. Restart after changing
the artifact or environment variable. There is one deployed product per process,
not an automatically discovered product registry. No training occurs on requests.

## Readiness and request

From a second PowerShell terminal:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/api/v1/quality/ready | ConvertTo-Json -Depth 10

$body = @{
  product_id = 'beef'
  task = 'quality_classification'
  storage_start_known = $true
  interval_minutes = 1
  history = @(@{ minute = 1; temperature_c = 35.0 })
} | ConvertTo-Json -Depth 10

Invoke-RestMethod -Method Post `
  -Uri http://127.0.0.1:8000/api/v1/predictions/quality `
  -ContentType 'application/json' -Body $body | ConvertTo-Json -Depth 10
```

This one-minute request is an interface example within beef training support,
not evidence of accuracy or a replacement for a real full storage history.
Interactive schemas are at `http://127.0.0.1:8000/docs`.

Request rules:

- `product_id` is required, at most 128 characters, and must exactly match the loaded artifact.
  The beef model cannot serve poultry or another product.
- `storage_start_known` is required and must be boolean `true`. The caller must
  know the actual storage start; the service cannot verify that assertion.
- `task` defaults to `quality_classification`; other tasks are rejected.
- `interval_minutes` defaults to 1 and must be integer 1.
- `history` contains 1–20,160 observations, additionally bounded by the maximum
  observed training age (2,160 minutes for this beef experiment).
- `minute` is an integer; it must run consecutively from 1 to N, in order.
  Each observation describes one **completed** minute since storage start.
  Sliding windows, gaps, duplicated minutes, and unknown prior exposure are
  rejected. The result describes the end of the last completed minute.
- `temperature_c` is a finite numeric Celsius measurement, not a numeric string
  or `null`. Every reading must be within the observed training temperature
  range, and the final derived features must be within their training bounds.
  These are marginal min/max checks, not a distribution-shift detector.
- No labels, gas sensors, TVC, arbitrary model paths, or extra fields are accepted.
  This is inference, not dataset upload or retraining.

`GET /api/v1/quality/ready` returns the deployed product, classes actually learned,
one-minute interval, maximum duration, per-feature bounds, limitations, and the
artifact SHA-256 as `model_version`. It returns 503 when the artifact is unusable.
`GET /api/v1/ready` remains forecasting-only; neither readiness depends on the
other, and the poultry equation requires neither artifact.

## Prediction response

A successful response contains:

- `product_id`, `task`, and `quality_class`: one of the classes learned from
  `excellent`, `good`, `acceptable`, and `spoiled`.
- `observed_factors`: `elapsed_minutes`, `temperature_c`,
  `mean_temperature_c`, `peak_temperature_c`, and `degree_hours_above_4c`.
  The mean is over the complete minute history; degree-hours sum
  `max(temperature_c - 4, 0) / 60` over all bins.
- `factor_note`: these are descriptive observed inputs, **not** causal
  explanations, SHAP values, or proof of a class's cause. The 4 C feature
  reference is a project convention, not a validated biological threshold.
- `model`: estimator name, input-schema version, and SHA-256 artifact identity.
- `unit: "celsius"`, `flags`, and explicit `limitations`.

`AGE_ONLY_BASELINE_NOT_OUTPERFORMED` is returned when the selected exposure model
does not beat the age-only diagnostic on validation. That flag applies to the
current beef model: its 96.99% validation accuracy is slightly below the age-only
97.22%. Temperature adds no demonstrated predictive value in this experiment.
No class probability, confidence interval, shelf-life duration, or safety
guarantee is returned.

The beef training observations span **29.1–39.8 C**; requests using refrigerated
Zenodo histories are rejected. Even in-range temperatures/ages do not validate
a new exposure trajectory. Correlated labels, only three training cuts and one
validation cut, validation-based selection, and unverified label-assignment
methodology limit the result.

## Errors and auditing

- **422:** malformed/missing inputs, unsupported product/task, incomplete history,
  or a temperature, duration, or derived feature outside training support.
  `detail` is a string for support errors or a list of field errors for invalid
  bodies. Field errors include `type`, `loc`, and `msg`, not raw histories.
- **503:** missing, corrupt, old, or incompatible trusted artifact; a diagnostic
  is logged on the server. No majority/poultry fallback is substituted.
- **500:** estimator failure or malformed class output; no prediction is returned.

Prediction success and failure use the existing `audit_ml` mechanism, with
bounded product/history-length metadata and model identity/class on success,
never full temperature histories. Quality classes and age-only comparison flags
do not create temperature-threshold warning events. Existing audit write failures
are logged without blocking inference; this work does not change that policy.

The approved #35 scope here is experimental classification. Refrigerated
shelf-life regression, Java/GUI integration, calibrated risks, and deployment
approval remain separate work.
