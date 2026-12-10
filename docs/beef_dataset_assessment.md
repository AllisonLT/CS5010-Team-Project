# Beef dataset: preliminary assessment

This is separate from the implemented poultry model. An offline majority-class
beef baseline is implemented and evaluated in `beef_baseline.md`; no predictive
beef ML model is integrated, and no beef data validates poultry predictions.

## Verified metadata

- Source: https://data.mendeley.com/datasets/mwmhh766fc/3
- Version DOI: https://doi.org/10.17632/mwmhh766fc.3
- Title: Electronic nose dataset for beef quality monitoring under an uncontrolled environment.
- Creators credited in the record: Dedy Rahman Wijaya, Riyanarto Sarno, Enny Zulaika.
- License: Creative Commons Attribution 4.0 International.
- Evidence: https://api.datacite.org/dois/10.17632/mwmhh766fc.3
  (retrieved November 21, 2026).

The record describes five series, `TS1.csv` through `TS5.csv`, each from a
different beef cut with 2,160 one-minute measurements. It lists:

- `Minute`: measurement time in minutes.
- `Class`: excellent, good, acceptable, or spoiled.
- `TVC`: microbial population in log10 CFU/g.
- `MQ_` columns: gas-sensor resistance in ohms.
- `Humidity`: sample-chamber relative humidity.
- `Temperature`: sample-chamber Celsius temperature.

These are source descriptions, not locally verified row counts, distributions,
or independent label measurements.

## Version-pinned retrieval (December 8, 2026)

The public file-list endpoint was located in Mendeley's web client:

```text
https://data.mendeley.com/public-api/datasets/mwmhh766fc/files?folder_id=root&version=3&$start=0&$limit=1000
```

Use the `Accept: application/vnd.mendeley-public-dataset.1+json` header.
It lists one archive:

- Filename: `e-nose dataset in uncontrolled ambient conditions.zip`
- File ID: `2e65305f-5e53-4395-9b28-91dfc73ff490`
- Expected size: 188,165 bytes.
- Expected SHA-256: `772bc2c75f2ac4b785538ea38311bdefaee65059b3391b080b4da5ea619963e3`.
- Download URL:
  `https://data.mendeley.com/public-files/datasets/mwmhh766fc/files/2e65305f-5e53-4395-9b28-91dfc73ff490/file_downloaded`

The automated archive download returned a JavaScript/cookie browser challenge,
not the dataset. The user subsequently downloaded version 3 through the source
page as `data/raw/beef/mwmhh766fc-3.zip` (ignored by Git). "Download All" wraps
the original ZIP in a second ZIP. The supplied outer ZIP has SHA-256
`ba0c24c430ffef44b30137a96e170952b35681062e41d0880cd885de7ffd4212`;
its only member has the original filename and exactly matches the expected
188,165-byte source archive and SHA-256 above. The loader accepts either form.
For a browser download:

```powershell
Get-FileHash data\raw\beef\mwmhh766fc-3.zip -Algorithm SHA256
```

Retain this attribution with any permitted samples or derived outputs:

> Wijaya, Dedy Rahman; Sarno, Riyanarto; Zulaika, Enny (2018).
> Electronic nose dataset for beef quality monitoring under an uncontrolled
> environment, version 3. Mendeley Data. https://doi.org/10.17632/mwmhh766fc.3.
> Licensed under CC BY 4.0: https://creativecommons.org/licenses/by/4.0/.

Describe any row selection, preprocessing, or other changes when redistributing
derived data; do not describe modified samples as unchanged.

For #33, the user approved a separate experimental beef quality-classification
baseline after inspection, with no shelf-life or cold-storage claims.
The implemented training-set-majority classifier (`DummyClassifier`) uses CPU
only, whole-series splits, and per-class precision/recall/F1, macro F1, and a
confusion matrix. It is not a replacement for the poultry API.
A subsequently approved [remaining-time experiment](beef_remaining_life.md)
uses hours to the recorded first `spoiled` label as an operational target.
This does not establish a measured biological shelf-life target.

## Inspection findings

- Five files each contain 2,160 rows and 14 columns (10,800 rows total).
- Actual column names include lowercase `minute` and `class`; TS1 places humidity
  before temperature while other files reverse their order. Loading uses names.
- Across initial inspection, temperature spans 29.1-39.8 C, with no refrigerated
  observations; all files have the four documented classes and no missing cells.
- TS1-TS4 have consecutive integer minutes starting at 1, no exact duplicate rows,
  finite numeric measurements, and humidity in 0-100%.
- Each development series has only 36 distinct TVC values over 2,160 rows,
  and class transitions occur on hourly boundaries. Treat minute rows as correlated;
  the source's ground-truth sampling/label assignment must still be reviewed.
- TS5 was profiled in the initial suitability inspection before the split was
  fixed; it must not be described as completely unseen. The classification
  baseline/training scripts still never open its CSV. The separately approved
  remaining-time regressor has now used TS5 once for final predictive evaluation,
  after selection was frozen, with no fitting/tuning on it; see its
  [results and limitations](beef_remaining_life.md).

## Suitability and next gate

Unlike the previously reviewed fruit dataset, this record describes actual beef
quality classes and a time dimension, so it warrants inspection for learned
spoilage classification. It does not establish a model suitable for arbitrary
cold-room histories, poultry, or remaining shelf life.

Before any beef ML implementation:

1. Retrieve the exact version's files, record checksums and attribution, inspect
   missing values, duplicates, sampling, temperatures, class transitions, and how
   TVC/class labels were measured or interpolated.
2. Decide which predictors are available at inference. The current application
   supplies air temperature, not electronic-nose gas measurements. A model using
   MQ sensors cannot silently accept temperature-only requests.
3. Keep entire beef-cut series separate across train, validation, and test.
   Never randomly split adjacent rows; fit preprocessing on training series only.
   Five independent cuts are a small sample regardless of the number of rows.
4. Do not feed `Class`, `TVC`, future readings, or time-to-rejection into a
   classifier intended to predict spoilage from exposure. If using TVC as a target,
   keep it out of predictors. Deriving time-to-spoilage targets requires documented
   event/censoring rules and cannot establish general cold-storage shelf life.
5. Compare against simple baselines on held-out cuts; report per-class metrics,
   supported temperature range, dependence on elapsed time/gas sensors, and limitations.
6. Agree on a separate beef contract or an explicit reviewed change to the product
   and inference APIs before integration. The current poultry equations and
   parameters must not be relabeled as beef ML.
