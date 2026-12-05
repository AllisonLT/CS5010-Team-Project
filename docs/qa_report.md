# Smart Cold Storage Monitor: Testing/QA Documentation

CS5010 Project Phase 4. Repository: [AllisonLT/CS5010-Team-Project](https://github.com/AllisonLT/CS5010-Team-Project). The build tested was `main` at `54e581c` plus the fixes listed in [Section 5](#5-defects-found). The full test run was on 4 December 2026.

Every result below comes from a test that was actually run. Tests we could not run are listed under [Out of Scope](#out-of-scope) with the reason.

## Team

| Member | GitHub Username | Testing Responsibilities |
|---|---|---|
| Zi Ye | @AllisonLT | Shelf-life model tests (published reference cases, invalid inputs and histories, audited endpoint) and the FR-15 reference evaluation (`evaluate_shelf_life.py`) |
| Leyang Pan | @YuanSu526 | ML service tests (preprocessing, persistence baseline, forecasting models, damped trend, threshold warnings, warning lead time, inference API, ML audit events) and the MongoDB audit accounts used for FR-19 |
| Bo Sun | @qianxi66 | Java backend and desktop tests (CSV parsing, resampling, dataset, forecast, shelf-life, product, and audit services, ML contract, MongoDB integration, desktop client and form rules); this round's system tests, held-out model evaluation, coverage report, and defect fixes |

## 1. Testing Strategy

We tested against the Phase 1 SRS. Each test names the functional requirement (FR-1 to FR-20) or non-functional requirement (NFR-1 to NFR-7) it checks. Where the SRS gives a success criterion, we used it as the expected result. The system has four parts: a JavaFX desktop app, a Spring Boot backend, a Python FastAPI ML service, and MongoDB. We tested at the levels below, from small and fast to broad and realistic.

- **Unit testing:** each backend service, the CSV parser, the minute resampler, the desktop HTTP client and form rules, and each ML module in isolation. The database, the ML service, and the file system are replaced by Mockito mocks, temporary folders, or fixture files. This is where we test the edge cases, such as malformed rows, gaps in the data, a stale product version, or an audit write that fails after a change.
- **Integration testing:** the Spring Boot backend through its REST endpoints against a real MongoDB 7.0 started by Testcontainers. These tests cover upload, delete, prediction history, the product workflow, the audit API, and the OpenAPI document. Contract tests check the backend's ML client against the versioned request and response examples in `docs/contracts/examples`, and check that the Java resampler matches the Python preprocessing on a shared fixture.
- **Model evaluation:** the forecasting model is scored once on the held-out test partition against the persistence baseline (FR-9, NFR-3). The shelf-life method is checked against published reference values (FR-15).
- **System testing:** the running backend, FastAPI service, and MongoDB together, driven through the REST API with the real Zenodo sensor files. These are the tests in Section 4 marked "System". We worked out each expected result before sending the request. For the shelf-life test (F-37) we recalculated the result by hand from the readings with the published equations. For the warning tests (F-25, F-26) we first found the minute at which the real data crossed the threshold. We also stopped the ML service partway through to test failure handling, and logged in to MongoDB with the application's own accounts to test that audit records cannot be changed.
- **User acceptance testing:** not done yet. The three-person usability test (NFR-5) is still to be run (see Out of Scope).

We focused on the failures that would matter most in cold storage: bad sensor data turned silently into wrong temperatures, missed threshold warnings, audit records that are missing or editable, and a crash when the ML service stops. A test passes only if every detail matches (status code, error code, row numbers, values). A deliberate design change that the SRS does not reflect still counts as a failure, and each failure has a defect in Section 5.

## 2. Scope of Testing

### In Scope

- FR-1: Upload a CSV file of temperature records
- FR-2: Reject invalid files and report each invalid row with its row number and reason
- FR-3: Flag gaps (gaps are no longer filled at upload; see Phase 3 scope changes)
- FR-4: List, select, and delete datasets
- FR-5, FR-6: Forecast settings and forecasting with the trained model
- FR-7: The data behind the forecast view (forecasts and actual readings)
- FR-8: Threshold warnings with the expected start window
- FR-9: Forecast evaluation against persistence on held-out data
- FR-10, FR-11: Product profiles and temperature links (backend API)
- FR-12 to FR-14: Exposure factors, risk level, remaining shelf life (backend and ML service)
- FR-15: Shelf-life method against published reference cases
- FR-16: Prediction history
- FR-17 to FR-20: Audit records, required fields, immutability (API and database accounts), filtering
- NFR-1: Validation of 100,000 rows within 10 s; each prediction within 5 s
- NFR-3: Held-out MAE at least 10% lower than persistence
- NFR-4: Error message and audit record, never a crash, for invalid files and a stopped ML service
- NFR-6: Only `.csv` files up to 50 MB; services listen on localhost only; no credentials in the repository
- NFR-7: API documentation for both services; at least 70% line coverage of Java service classes

### Out of Scope

- **FR-7 line chart:** not built yet; the forecast screen shows a table. The data behind it is tested (F-24).
- **Desktop screens for products and shelf life (FR-10, FR-11, FR-13, FR-14):** not built yet. The backend and ML parts are tested.
- **NFR-2 (background threads, progress indicator):** needs a hands-on GUI session, and we have no GUI automation for JavaFX.
- **NFR-5 (usability with three people outside the team):** sessions not held yet.
- **Manual walkthrough of the desktop app:** not run for this report. The desktop HTTP client and form rules are unit tested only, which is why desktop coverage is low (Section 4.4).
- **The 8 GB part of NFR-1:** the test machine has 24 GB, so the timings do not prove the limit on an 8 GB laptop.
- **Accuracy for sensors other than SENSOR01, SENSOR02, SENSOR04:** the models were trained only on those three. Requests for others are rejected, which is tested (F-22).

## 3. Testing Environment

| Item | Details |
|---|---|
| Operating systems | macOS 27.2 on a MacBook Pro (Apple M4 Pro, 24 GB RAM) for all local and system tests; Ubuntu (GitHub Actions `ubuntu-latest`) for CI |
| Browsers / devices | Not applicable to the app (JavaFX desktop app and REST services). FastAPI `/docs` and Spring Boot `/v3/api-docs` were checked over HTTP |
| Languages and versions | Java 21 (OpenJDK 21.0.13), Maven Wrapper 3.9.11, Spring Boot 3.5.6, JavaFX 21.0.9; Python 3.13.2 locally, 3.11 in CI; FastAPI 0.115.12, Uvicorn 0.34.2, scikit-learn 1.9.1, pandas 2.3.3, NumPy 2.5.5; MongoDB 7.0 in Docker 28.2.2 |
| Testing tools | JUnit 5, Mockito, AssertJ, Spring Boot Test with MockMvc, MockRestServiceServer, Testcontainers, JaCoCo 0.8.12; pytest 8.3.5, httpx TestClient, pytest-cov 7.1.0; curl (requests and timing), mongosh, lsof, `git grep` |
| Test data | Zenodo record 15130001, cold-room sensors (5-second readings, 2–11 September 2024): the full SENSOR01 file (156,835 rows), the first 100,000 rows of SENSOR02 (NFR-1), and the last 2,000 rows of SENSOR03 (unsupported sensor). Also five small hand-made invalid files (missing column, bad timestamps, non-numeric temperature, `.txt` file) and a 190 MB CSV made by repeating SENSOR01. Unit tests use inline CSV strings, a shared parity fixture, mocked repositories, and a mocked MongoDB audit collection in Python. Integration tests use a stubbed ML client |
| Deployment / CI | Unit, contract, and integration suites run on every push and pull request in GitHub Actions (`.github/workflows/ci.yml`); CI now also uploads the JaCoCo reports. For system tests, every component ran locally on `127.0.0.1`: backend jar on port 8080, FastAPI on 8000, a temporary MongoDB container on 27017 (database `cold_storage_qa`), and a second MongoDB container with `--auth` on 27018 for FR-19. Model artifacts were trained with the README commands. The temporary containers and files were removed afterwards |

## 4. Tests Performed

**Type:** System = run by hand against the running stack. Eval = model evaluation script. Unit, Integration, and Contract rows group automated tests by requirement; [Appendix A](#appendix-a-automated-test-inventory) lists every one by name.

### 4.1 Functional Tests

**Datasets (FR-1 to FR-4)**

| ID | Description | Req. | Expected Result | Observed Result | Status |
|---|---|---|---|---|---|
| F-01 | System: upload the full SENSOR01 file (156,835 rows, 4.8 MB) | FR-1 | 201, status READY, sensor taken from the filename, row counts reported | 201 in 0.49 s; READY; `SENSOR01`; 156,835 rows, 155,869 with a temperature; the 966 empty rows listed in a warning with row numbers | Pass |
| F-02 | Unit: 6 `CsvParserTest` layout tests (Zenodo semicolon format, canonical multi-sensor format, case-insensitive header and byte-order mark, sensor ID from the user or the filename, repeated headers and unsorted rows) | FR-1 | Each layout is parsed into the right readings | 6 of 6 passed | Pass |
| F-03 | Integration: a valid upload is stored and selectable, and the selection survives a restart | FR-1, FR-4 | READY, files on disk, still listed after restart | 2 of 2 passed | Pass |
| F-04 | Unit: an upload is undone if its audit record cannot be written; a database failure removes the files and is audited | FR-1, FR-17 | No half-stored dataset | 2 of 2 passed | Pass |
| F-05 | System: upload a file with no Temperature column | FR-2 | Rejected with the row number and reason | 422 `CSV_INVALID` "Missing required column 'Temperature'", row 1, audit ID returned | Pass |
| F-06 | System: upload a file with two bad timestamps (`31.13.2024`, `9h35`) | FR-2 | Rejected, listing both rows and the reason | 422 listing rows 3 and 4, each "is not dd.mm.yyyy HH:mm:ss". Without a sensor ID the backend first asks for one, as expected, because the filename has no `SENSORnn` | Pass |
| F-07 | System: upload a file whose row 3 temperature is `abc` | FR-2 | SRS criterion: file rejected, row 3 and reason reported | File accepted (201); row 3 kept as a missing reading and reported by row number in a `MISSING_TEMPERATURE` warning | Fail (D-03) |
| F-08 | Unit: 13 `CsvParserTest` rejection tests (empty file, header only, missing temperature or time columns, malformed timestamps, time-zone offsets, short rows, duplicate timestamps, no valid temperature, missing sensor ID, at most 20 rows listed, duplicates allowed across sensors) | FR-2 | Each bad file rejected with the right rows and reasons | 13 of 13 passed | Pass |
| F-09 | Integration: malformed, empty, wrong-type, and missing-column files, and a missing sensor ID, through the REST API | FR-2 | 422 with row errors; nothing left on disk or in MongoDB | 3 of 3 passed | Pass |
| F-10 | Unit: warning text for a single bad row | FR-2 | "1 row … is kept as a missing reading" | First run: "1 row had no usable temperature and are kept as missing readings" (seen in F-07). Fixed; rerun with exact-text assertions passed | Fail → Pass (D-01) |
| F-11 | Unit: the desktop error dialog describes each bad row (`FormRulesTest`) | FR-2 | Row and reason for each problem | Passed | Pass |
| F-12 | System: gap report for SENSOR01 | FR-3 | Gaps flagged in the dataset summary | `missingMinuteCount` 82, `longestGapMinutes` 81 | Pass |
| F-13 | System: forecast at 08:40 on 9 September, right after the 81-minute gap | FR-3, FR-5 | Rejected; the gap is not filled with invented values | 422 `INSUFFICIENT_HISTORY` "There are not 61 consecutive minutes of readings before 2024-09-09 08:40:00" | Pass |
| F-14 | Unit: `MinuteResamplerTest` (5), the dataset gap summary (1), and Python preprocessing (6): one-minute bins, the 75% coverage rule, long gaps kept missing, Java matching Python on a shared fixture | FR-3 | All pass | 12 of 12 passed | Pass |
| F-15 | System: shelf-life estimate over a window containing the 81-minute gap | FR-3 | Rejected, naming the gap | 422 `INSUFFICIENT_HISTORY` "readings stop for more than 10 minutes around 2024-09-09 07:05:00" | Pass |
| F-16 | Unit: shelf-life gap rules (gaps of up to 10 minutes are interpolated and counted, missing edges trimmed, longer gaps rejected) | FR-3 | All pass | 3 of 3 passed | Pass |
| F-17 | System: list datasets, then delete one | FR-4 | Listed; delete returns 204; dataset gone from the list and its files removed; still readable as DELETED for history | 3 listed; 204; 2 listed afterwards; 2 datasets left in the upload folder; GET shows `DELETED` | Pass |
| F-18 | Integration: delete hides the dataset and removes its files; a dataset whose file vanished is marked MISSING_FILE at startup; an unknown ID returns 404 | FR-4 | All pass | 3 of 3 passed | Pass |

**Forecasting and warnings (FR-5 to FR-9)**

| ID | Description | Req. | Expected Result | Observed Result | Status |
|---|---|---|---|---|---|
| F-19 | System: forecast SENSOR01 with the default origin, horizons 15, 30, and 60 min, threshold 10 °C | FR-5, FR-6 | Origin is the latest minute with 61 complete minutes; one forecast per horizon; result saved | 201 in 0.13 s; origin 2024-09-11 11:25; forecasts 7.25, 7.53, 7.22 °C; warning NONE | Pass |
| F-20 | System: forecast SENSOR02 (the 100,000-row file) at the chosen origin 2024-09-05 12:00, threshold 8 °C | FR-5, FR-8 | Uses the chosen origin; the current 25.7 °C is above 8 °C, so CURRENT_VIOLATION | 201; origin 12:00; `CURRENT_VIOLATION` "The current reading is already at or above 8.0 °C." | Pass |
| F-21 | Unit: origin and settings rules (default origin, first full window, the 61-minute rule, invalid settings, unsupported sensor) and the desktop forecast form | FR-5 | All pass | 6 of 6 passed | Pass |
| F-22 | System: forecast for SENSOR03, which the model was not trained on | FR-6 | Rejected with the supported sensors listed | 422 `UNSUPPORTED_SENSOR` "Supported sensors: SENSOR01, SENSOR02, SENSOR04." | Pass |
| F-23 | Unit and contract: forecast pipeline (the backend sends exactly 61 minutes, request and response match the contract, Python inference (13), damped trend (2), forecast models (10), residual models (11), persistence baseline (10), desktop client POST) | FR-6 | All pass | 49 of 49 passed | Pass |
| F-24 | System: the forecast response includes the actual reading at each target time (100,000-row case) | FR-7 | An actual reading per horizon where the data has one | 36.87, 26.96, 14.13 °C at 12:15, 12:30, 13:00; `null` where the data ends (F-19) | Pass |
| F-25 | System, known crossing: at 01:05 on 3 September SENSOR02 reads 9.16 °C and first reaches 10 °C at 01:17, 12 minutes later. Forecast from 01:05 with threshold 10 °C | FR-8 | Warning that 10 °C is expected within 15 minutes | `IMMINENT` "The temperature may reach 10.0 °C within 15 minutes." 15-minute peak estimate 10.09 °C | Pass |
| F-26 | System, same crossing: forecast from 00:50 (8.75 °C), 27 minutes before it | FR-8 | Warning that 10 °C is expected within 30 minutes | No warning (`NONE`). The 30-minute peak estimate was 9.80 °C, below the threshold | Fail (D-04) |
| F-27 | Unit: warning logic (level follows the earliest crossing; Python threshold-warning (9), warning lead-time (11), and alert escalation and de-duplication (5) tests) | FR-8 | All pass | 26 of 26 passed | Pass |
| F-28 | Eval: held-out test set, 15-minute horizon (5,185 forecasts), frozen model scored once | FR-9, NFR-3 | MAE at least 10% lower than persistence | 0.269 vs 0.334 °C: 19.3% lower | Pass |
| F-29 | Eval: held-out test set, 30-minute horizon (5,140 forecasts) | FR-9, NFR-3 | MAE at least 10% lower than persistence | 0.533 vs 0.630 °C: 15.5% lower | Pass |
| F-30 | Eval: held-out test set, 60-minute horizon (5,050 forecasts) | FR-9, NFR-3 | MAE at least 10% lower than persistence | 1.058 vs 1.173 °C: 9.8% lower. For SENSOR04 alone, 3.4% worse than persistence | Fail (D-05) |

The held-out partition is the last 20% of each sensor's data by time (10–11 September 2024, 5,883 minutes). The model parameters were chosen on the validation partition before this run and were not changed afterwards. The script is `services/ml/scripts/evaluate_trend_test.py`. Improvement over persistence by sensor:

| Horizon | SENSOR01 | SENSOR02 | SENSOR04 | All |
|---|---|---|---|---|
| 15 min | 20.1% | 24.3% | 5.9% | 19.3% |
| 30 min | 16.5% | 18.7% | 4.0% | 15.5% |
| 60 min | 11.7% | 11.8% | −3.4% | 9.8% |

**Products and shelf life (FR-10 to FR-16)**

| ID | Description | Req. | Expected Result | Observed Result | Status |
|---|---|---|---|---|---|
| F-31 | System: create a product linked to SENSOR01 for 10–11 September | FR-10, FR-11 | 201 with defaults N0 = 2.0, α0 = 1.0, version 0 | 201 with those values, status ACTIVE | Pass |
| F-32 | System: create a product with an empty name and N0 = 9 | FR-10 | 422 naming each bad field | 422 `VALIDATION_FAILED` with errors for `name` and `initialLogCount` | Pass |
| F-33 | System: link a product to SENSOR09, which is not in the dataset | FR-11 | 422 naming the field and the valid sensors | 422 on `temperatureSource.sensorId` "Choose one of the dataset's sensors: SENSOR01." | Pass |
| F-34 | System: edit with the current version, then edit again with the old version | FR-10 | First edit 200 with version 1; second edit 409 | 200, version 1, N0 now 3.0; then 409 `VERSION_CONFLICT` "was changed after you opened it" | Pass |
| F-35 | System: delete a product, then read it | FR-10 | 204, then 404; earlier estimates stay in history | 204; 404 `PRODUCT_NOT_FOUND`; its estimate still listed (F-42) | Pass |
| F-36 | Unit and integration: `ProductServiceTest` (8) and the MongoDB product workflow (create, link, edit with version check, soft delete) | FR-10, FR-11 | All pass | 9 of 9 passed | Pass |
| F-37 | System: shelf-life estimate for the product in F-34 (N0 = 3.0, 1,441 minutes of history, future 4 °C). Expected values recalculated by hand from the same readings | FR-12, FR-13, FR-14 | Hand calculation: log count 5.970, 47.28 h left, 74.3% used; 1,441 min above 4 °C; peak 22.31 °C; mean 17.65 °C | MEDIUM risk; 47.28 h; log count 5.970; used 0.7425; factors 1,441 min above 4 °C, peak 22.31, mean 17.65; 6 limitations listed; model `tsaloumi2022-v1` with its DOI | Pass |
| F-38 | System: estimate over a warm three-day window (4–7 September) | FR-13, FR-17 | HIGH risk; out-of-range readings flagged; a `SPOILAGE_RISK_HIGH` audit record | HIGH; 12.44 h left; flag `HISTORY_TEMPERATURE_OUTSIDE_VALIDATED_RANGE` (peak 42.1 °C); one `SPOILAGE_RISK_HIGH` record | Pass |
| F-39 | System: future temperature of 35 °C; a product with no temperature link | FR-13 | 422 for each, with a clear reason | 422 "must be a number from 0 to 30"; 422 `PRODUCT_NOT_LINKED` | Pass |
| F-40 | Unit and contract: Python shelf-life tests (40: published references, growth units, lag carryover, risk levels, interpolation, invalid inputs and histories, audited endpoint), `ShelfLifeServiceTest` (9), shelf-life contract (1) | FR-12, FR-13, FR-14 | All pass | 50 of 50 passed | Pass |
| F-41 | Eval: `evaluate_shelf_life.py` reproduces the five published constant-temperature shelf lives (Tsaloumi et al. 2022) | FR-15 | SRS target: within 1% of each reference | Errors 2.0–3.0% (25.95 vs 25.2 days at 0 °C; 9.56 vs 9.3 days at 4 °C). All within the 5% tolerance in `docs/shelf_life.md`, none within 1% | Fail (D-06) |
| F-42 | System: read the prediction history after the run, then reopen a saved forecast | FR-16 | Every forecast and estimate listed newest first, with type, time, dataset, sensor, and product; reopening returns the saved result without calling the model | 6 entries (4 forecasts, 2 estimates) with names; `GET /predictions/{id}` returned the stored result | Pass |
| F-43 | System: history entry after a rename (estimate made as "Warm lot", product later renamed "Gap lot") | FR-16 | Entry shows the product as it was estimated | Entry shows "Gap lot"; the saved result says "Warm lot" | Fail (D-07) |
| F-44 | Integration: saved history returns the original result and includes earlier records; a shelf-life estimate is saved, audited, and listed with the product name | FR-16 | All pass | 2 of 2 passed | Pass |

**Audit log (FR-17 to FR-20)**

| ID | Description | Req. | Expected Result | Observed Result | Status |
|---|---|---|---|---|---|
| F-45 | System: count the audit records written during the system tests | FR-17 | Exactly one record per action, successful or failed | 47 records, one per action: 3 uploads, 6 rejected uploads, 1 dataset deletion, 6 predictions, 5 failed predictions, 2 threshold warnings, 1 high spoilage risk, 4 product creations (2 failed), 4 product edits (1 failed), 1 product deletion, 3 rejected audit changes, and the ML-service and backend lifecycle and inference events | Pass |
| F-46 | System: check the fields of all 47 records | FR-18 | Time, event type, source, affected IDs, outcome, and details in every record | All present in all 47; failures also carry an error code and message | Pass |
| F-47 | System: `PUT`, `POST`, and `DELETE` on `/api/v1/audit-logs` | FR-19 | Refused; each attempt is itself audited | 405 `METHOD_NOT_ALLOWED` for each, plus an `AUDIT_MODIFICATION_REJECTED` record | Pass |
| F-48 | System: MongoDB with `--auth` and the accounts from `scripts/setup-mongo-audit.js`. Backend account: insert, read, update, delete, drop on `audit_dataset`. ML account: the same on `audit_ml` | FR-19 | MongoDB refuses update, delete, and drop; the ML account may only insert | Backend: insert and read allowed; update, delete, drop refused (`Unauthorized`). ML: insert allowed; read, update, delete refused | Pass |
| F-49 | System: filter the audit log by event type, by category and outcome, by date range, by a future date, by a reversed range, and by an unknown type | FR-20 | Only matching records; bad filters rejected | 4 `PRODUCT_UPDATED`; 6 dataset failures; 16 in a 30-second window; 0 after 2030; 422 for the reversed range; 400 for the unknown type | Pass |
| F-50 | Unit and integration: `AuditServiceTest` (3), audit API (combined collections, rejected writes), desktop audit client (1), Python audit events (1) | FR-17 to FR-20 | All pass | 6 of 6 passed | Pass |

### 4.2 Non-Functional Tests

| ID | Description | Req. | Expected Result | Observed Result | Status |
|---|---|---|---|---|---|
| N-01 | Upload and validate the 100,000-row SENSOR02 file 5 times | NFR-1 | Within 10 s each | 0.11–0.19 s (the 156,835-row file took 0.49 s) | Pass |
| N-02 | Forecast (3 horizons) and shelf-life estimate, 5 times each, plus the timings from the functional tests | NFR-1 | Within 5 s each | Forecast 0.05–0.13 s; shelf life 0.02–0.05 s | Pass |
| N-03 | Stop the FastAPI service, then check status and request a forecast and a shelf-life estimate | NFR-4 | Error message and audit record; no crash | Status shows `mlService: DOWN`; both requests 503 `ML_UNAVAILABLE` "The prediction service is not running. No forecast was made." with audit IDs; 2 `PREDICTION_FAILED` records; backend kept serving | Pass |
| N-04 | Unit and contract: ML client failures (stopped service, timeout, server error, malformed or incomplete response, unknown risk, validation errors), failure paths in both prediction services, desktop handling of error bodies and a stopped backend, missing model artifacts (503) | NFR-4 | Every failure becomes an error response; nothing saved | 17 of 17 passed | Pass |
| N-05 | Upload `notes.txt`, then a 190 MB CSV | NFR-6 | Only `.csv` files up to 50 MB accepted | 415 "Only .csv files can be uploaded."; 413 "Files must be at most 50 MB."; both audited. Unit test `oversizedUploadIsRejectedWhileReceiving` passed | Pass |
| N-06 | List listening sockets while the stack runs | NFR-6 | Backend, ML service, and MongoDB bound to localhost only | `127.0.0.1:8080`, `127.0.0.1:8000`, `127.0.0.1:27017` | Pass |
| N-07 | Search the repository for passwords and for MongoDB URIs containing credentials | NFR-6 | None committed; credentials come from environment variables | None found, only `<password>` placeholders in `docs/development.md`. Connection strings come from `MONGODB_URI` and `ML_AUDIT_MONGODB_URI` | Pass |
| N-08 | JaCoCo line coverage of the Java service classes | NFR-7 | At least 70% | 91.9% overall; each class between 82.6% and 98.2% (Section 4.4). The build now fails below 70% | Pass |
| N-09 | API documentation for both services | NFR-7 | springdoc OpenAPI for Spring Boot; built-in docs for FastAPI | FastAPI `/docs` 200. Spring Boot `/v3/api-docs` returned 404 on the first run because springdoc was missing. Added it; the new test `openApiDocumentDescribesTheRestApi` passes | Fail → Pass (D-02) |

NFR-2 and NFR-5 were not tested (see [Out of Scope](#out-of-scope)).

### 4.3 Automated Test Suite Summary

Results from the final run (`./mvnw verify` with Docker running, and pytest).

| Suite | Tests | Passed | Failed | Coverage |
|---|---|---|---|---|
| Backend unit and contract tests (JUnit 5, Mockito, MockRestServiceServer) | 69 | 69 | 0 | 88.5% of backend lines, unit and integration combined; 91.9% of service-class lines |
| Backend integration tests (Spring Boot, Testcontainers MongoDB) | 13 | 13 | 0 | included above |
| Desktop unit tests (JUnit 5) | 11 | 11 | 0 | 14.3% of desktop lines |
| ML service tests (pytest) | 115 | 115 | 0 | 90% of `cold_storage_ml` statements |
| System and evaluation tests (by hand, against the running stack; Sections 4.1 and 4.2) | 41 | 36 | 5 | n/a |

Before the fixes in Section 5, the Java suite had 92 tests, all passing. Fixing D-01 added assertions to an existing test, and fixing D-02 added one integration test.

### 4.4 Coverage Report

JaCoCo 0.8.12 report for the backend (final run). The integration tests ran against a real MongoDB, so their coverage is included.

![JaCoCo report for the backend module: 89% instructions, 75% branches, 1,380 of 1,559 lines covered](qa/jacoco_backend.png)

JaCoCo report for the desktop module:

![JaCoCo report for the desktop module: 13% instructions, 14% branches, 120 of 842 lines covered](qa/jacoco_desktop.png)

Line coverage of the Java service classes (NFR-7 target: 70%):

| Class | Lines covered | Line coverage |
|---|---|---|
| `TemperatureForecastService` | 165 / 168 | 98.2% |
| `ShelfLifeService` | 148 / 156 | 94.9% |
| `ProductService` | 142 / 151 | 94.0% |
| `AuditService` | 37 / 43 | 86.0% |
| `DatasetService` | 142 / 172 | 82.6% |
| **All service classes** | **634 / 690** | **91.9%** |

Line coverage by package: backend `prediction` 96.3%, `csv` 95.2%, `product` 94.8%, `inference` 94.0%, `audit` 90.7%, `dataset` 76.9%, `api` 49.4%; backend total 88.5% (1,380 / 1,559 lines), branches 75%. Desktop `client` 70.4%, `ui` 4.5%; desktop total 14.3% (120 / 842).

Python (pytest-cov): 90% of `cold_storage_ml` statements (877 / 973). Lowest: `preprocessing.py` 74%, `app.py` 83%, `warning_lead_time.py` 85%. `shelf_life.py` is at 99%.

From now on, `./mvnw verify` writes these reports to `services/backend/target/site/jacoco/index.html` and `apps/desktop/target/site/jacoco/index.html`, and fails the build if any `*Service` class falls below 70%. We checked the rule by raising it to 99% once: the build failed and named all five classes. CI uploads both reports as the `jacoco-coverage` artifact.

## 5. Defects Found

| ID | Defect | Found By | Status |
|---|---|---|---|
| D-01 | Low severity. An upload warning used the plural verb for a single row: "1 row had no usable temperature and are kept as missing readings." | F-07, F-10 | Fixed: `CsvParser` now picks singular or plural wording, and `CsvParserTest` checks the exact text of all three warning types. Our first fix had its own wording error ("are kept as a missing readings"); the new assertion caught it before commit. |
| D-02 | Medium severity. The Spring Boot API was not documented: springdoc was missing, so `/v3/api-docs` and `/swagger-ui.html` returned 404 (NFR-7). | N-09 | Fixed: added `springdoc-openapi-starter-webmvc-ui` 2.8.17. The new integration test `openApiDocumentDescribesTheRestApi` checks that the dataset, forecast, shelf-life, product, and audit endpoints are in the document. The backend listens only on localhost, so the docs are not exposed off the machine. |
| D-03 | Low severity. A row with a non-numeric temperature does not reject the file, unlike the FR-2 success criterion. The row is stored as a missing reading and reported by row number in a warning. | F-07 | Closed, requirement changed: kept by design. One bad reading should not discard a 150,000-row file, and the rule matches the ML preprocessing. Forecasts and estimates refuse windows with missing minutes, so the row cannot affect a result. Now listed in the README's "Scope and Design Changes". |
| D-04 | Medium severity. A missed warning: a real crossing 27 minutes ahead got no 30-minute warning because the 0.9-quantile peak estimate (9.80 °C) stayed below 10 °C. The crossing was caught 15 minutes later (F-25). | F-26 | Open: a model limitation, not a code bug. On validation data the 30-minute warning has recall 0.89 and precision 0.48. A higher quantile would catch more crossings but raise more false warnings. Next step: measure warning recall on held-out data and choose the quantile as a team. |
| D-05 | Medium severity. NFR-3 is not met at 60 minutes: MAE is 9.8% lower than persistence (target 10%), and for SENSOR04 it is 3.4% worse than persistence. | F-30 | Open: 15 and 30 minutes meet the target. The test set has now been used, so it must not be used to re-tune the model. Options are to show the 60-minute forecast as advisory only, or to improve the model on validation data and confirm it on new data. Listed in the README's Known Issues. |
| D-06 | Low severity. FR-15's target is missed: the shelf-life model reproduces the published values within 2.0–3.0%, not within the planned 1%. | F-41 | Closed, requirement changed: the 1% target was set for a Q10 model. For the published growth model, the reference shelf lives and parameters are rounded, so the team adopted a 5% tolerance (`docs/shelf_life.md`). Now listed in the README's scope changes. |
| D-07 | Low severity. Prediction history shows the product's current name, so after a rename, older estimates appear under the new name while their saved results keep the old one. | F-43 | Open: the current behavior is deliberate (see the comment in `PredictionHistory`) so that renamed products stay easy to find. The team needs to choose between it and showing the name saved with each estimate. |

## 6. Summary

We ran 59 documented tests (50 functional, 9 non-functional) and 208 automated tests. 54 of the 59 documented tests passed. Two of these passed only after we fixed the defects they found (D-01, D-02). All 93 Java tests and all 115 Python tests passed on the final run. We logged 7 defects: 2 fixed, 2 closed as requirement changes that are now documented, and 3 open. None is high severity. The backend and ML service meet the functional requirements they cover. Upload validation, gap handling, products, shelf-life estimates, prediction history, and the audit trail all passed against real sensor data. The audit trail is the strongest area: every action in the run produced exactly one complete record, and MongoDB itself refused to change or delete records. The shelf-life calculation matched our hand calculation exactly. Of the non-functional requirements, NFR-1, NFR-4, NFR-6, and NFR-7 are met: requests ran 50 to 100 times faster than the limits, the system kept running with the ML service stopped, and service-class coverage is 91.9%. NFR-3 is met at 15 and 30 minutes but not at 60.

Known limitations: warnings can come late (D-04); the 60-minute forecast falls just short of the accuracy target and is worse than persistence for one sensor (D-05); and prediction history names renamed products by their current name (D-07). The desktop app is the least tested part. Its UI has 4.5% line coverage, and NFR-2, NFR-5, the forecast chart, and the product and shelf-life screens are untested because they are not built yet or need a person at the screen. Next we would build those screens and the chart and test them with a scripted GUI walkthrough, run the three-person usability test, and decide with the team how to handle the 60-minute forecast and the warning quantile, using validation data only.

---

## Appendix A: Automated Test Inventory

Every automated test run on the final pass. All passed.

**Java backend (82 tests)**

| Class | Tests | Req. |
|---|---|---|
| `CsvParserTest` (19) | parsesZenodoSemicolonLayoutAndTakesSensorFromFilename; parsesCanonicalLayoutWithSeveralSensors; headerIsCaseInsensitiveAndByteOrderMarkIsIgnored; userSensorIdWinsOverFilename; missingAndImplausibleValuesBecomeMissingReadingsWithWarnings; repeatedHeadersAreSkippedAndUnsortedRowsAreSorted; rejectsEmptyFile; rejectsHeaderWithoutRows; rejectsMissingTemperatureColumn; rejectsMissingTimeColumns; rejectsMalformedTimestampsAndListsTheRows; rejectsTimeZoneOffsets; rejectsShortRows; rejectsDuplicateTimestampsForTheSameSensor; sameTimestampForDifferentSensorsIsAllowed; rejectsFileWhereNoTemperatureIsValid; requiresSensorIdWhenItCannotBeFound; listsAtMostTwentyProblemRows; sensorIdFromFilenameMatchesMlPreprocessing | FR-1, FR-2 |
| `MinuteResamplerTest` (5) | matchesTheMlPreprocessingOnTheParityFixture; binsAreRightClosedAndRightLabeled; requiresSeventyFivePercentCoverage; keepsGapsAsMissingMinutesWithoutFillingThem; writesAndReadsMinuteFiles | FR-3 |
| `DatasetServiceTest` (4) | uploadIsUndoneWhenItsAuditRecordCannotBeWritten; databaseFailureCleansUpFilesAndIsAudited; oversizedUploadIsRejectedWhileReceiving; summaryCountsMissingMinutesAndLongestGapPerSensor | FR-1, FR-3, FR-17, NFR-6 |
| `DatasetWorkflowIntegrationTest` (13, real MongoDB) | savedHistoryReturnsTheOriginalResultAndIncludesEarlierRecords; shelfLifeEstimateIsSavedAuditedAndListedWithTheProductName; productIsCreatedLinkedEditedWithVersionCheckAndSoftDeleted; auditApiCombinesCategorizedLegacyAndMlRecordsAndRecordsRejectedWrites; validUploadIsStoredAndSelectable; selectionSurvivesRestartBecauseEverythingIsPersisted; malformedFileIsRejectedWithRowsAndLeavesNothingBehind; missingColumnEmptyFileAndWrongTypeAreRejected; missingSensorIdIsRequestedFromTheUser; deleteHidesTheDatasetRemovesFilesAndIsAudited; datasetWhoseFileDisappearedIsMarkedMissingOnStartupCheck; unknownDatasetIsNotFound; openApiDocumentDescribesTheRestApi (new) | FR-1, FR-2, FR-4, FR-10, FR-11, FR-16, FR-17, FR-19, FR-20, NFR-7 |
| `TemperatureForecastServiceTest` (9) | sendsExactlyTheSixtyOneMinutesEndingAtTheOriginAndSavesTheResult; defaultOriginIsTheLatestMinuteWithAFullWindow; originWithoutSixtyOneCompleteMinutesIsRejectedAndAudited; firstFullWindowIsAccepted; unsupportedSensorIsRejectedBeforeCallingTheModel; invalidSettingsAreRejected; everyMlFailureBecomesAnErrorWithoutAPrediction; predictionIsRemovedWhenItsAuditRecordCannotBeWritten; warningLevelsFollowTheEarliestCrossing | FR-5, FR-6, FR-8, FR-16, NFR-4 |
| `ShelfLifeServiceTest` (9) | sendsEveryMinuteOfTheLinkedWindowAndSavesAndAuditsTheResult; highRiskOrSpoiledProductIsAWarningInHistoryAndTheAuditLog; missingMinutesAtTheEdgesAreTrimmedAndShortGapsAreSentAsNull; gapLongerThanTenMinutesIsRejectedBeforeCallingTheModel; windowShorterThanAnHourIsRejected; productMustExistBeActiveSupportedAndLinked; requestFieldsAreValidated; modelFailuresAreReportedAndNothingIsSaved; resultIsRemovedWhenItsAuditRecordCannotBeWritten | FR-3, FR-12, FR-13, FR-16, FR-17, NFR-4 |
| `ProductServiceTest` (8) | createAppliesDefaultsTrimsTextAndAuditsWithTheDatasetReference; productWithoutATemperatureLinkIsAllowed; invalidFieldsAreRejectedAndAuditedAsFailures; temperatureLinkMustUseAKnownSensorAndWholeMinutesInsideTheDataset; updateKeepsCreationTimeRequiresAVersionAndAuditsTheChangedFields; staleVersionIsAConflict; deletedProductsAreHiddenAndCannotBeChangedAgain; changesAreUndoneWhenTheirAuditRecordCannotBeWritten | FR-10, FR-11, FR-17 |
| `MlClientContractTest` (10) | forecastRequestAndResponseMatchTheContractExamples; shelfLifeRequestAndResponseMatchTheContractExamples; readyResponseWithAndWithoutSensorList; textValidationErrorIsRejectedWithFastApiDetail; listValidationErrorIsJoinedIntoOneMessage; missingModelsAreNotReady; serverErrorAndMalformedOrIncompleteResponsesAreBadResponses; unknownSpoilageRiskIsABadResponse; stoppedServiceIsUnavailable; slowServiceTimesOut | FR-6, FR-13, NFR-4 |
| `AuditServiceTest` (3) | successRecordHasEveryRequiredField; failedSuccessWriteIsReportedSoTheCallerCanUndoItsChange; failureRecordCarriesTheErrorAndNeverThrows | FR-17, FR-18 |
| `HealthControllerTest` (2) | healthEndpointReturnsServiceIdentity; unimplementedPredictionsAreNotSuccessful | NFR-4 |

**Java desktop (11 tests)**

| Class | Tests | Req. |
|---|---|---|
| `BackendClientTest` (7) | readsStatusAndIgnoresUnknownFields; readsPagedAuditEntriesFromTheBackendWithFilters; errorBodyBecomesBackendExceptionWithUserMessage; errorWithoutOurFormatStillHasAMessage; stoppedBackendIsUnavailable; uploadSendsMultipartWithFileAndOptionalFields; forecastPostsJsonAndReadsTheResult | FR-1, FR-6, FR-20, NFR-4 |
| `FormRulesTest` (4) | forecastFormChecksEveryInput; warningPrefixDoesNotRelyOnColor; errorRowsAreDescribedForTheDialog; datasetStatusLabels | FR-2, FR-4, FR-5, FR-8 |

**Python ML service (115 tests; parameterized tests shown once with the number of cases)**

| File | Tests | Req. |
|---|---|---|
| `test_shelf_life.py` (40) | test_published_constant_temperature_references [5]; test_one_day_contract_example_and_growth_units; test_warmer_history_and_higher_contamination_reduce_shelf_life; test_lag_state_carries_forward_without_restarting_at_prediction; test_dynamic_history_growth_lies_between_constant_extremes; test_risk_levels_and_spoiled_outputs [3]; test_interpolates_ten_missing_minutes_and_reports_factors; test_zero_growth_and_extrapolation_are_explicit; test_invalid_inputs_are_rejected [13]; test_invalid_history_is_rejected [10: gap, duplicate, reversed, timezone, seconds, invalid, first_null, last_null, long_null, nan]; test_endpoint_works_without_forecast_artifacts_and_is_audited; test_endpoint_validation_failures_are_audited; test_extreme_temperature_returns_actionable_error | FR-3, FR-12 to FR-15, FR-17 |
| `test_inference.py` (13) | test_predict_three_horizons_and_minmax; test_reject_missing_history_gap; test_reject_duplicate_timestamps; test_reject_unsupported_horizon; test_reject_humidity_and_timezone; test_missing_artifacts_returns_503; test_http_prediction_and_readiness; test_current_violation_is_separate; test_alert_dedup_escalation_and_clearing; test_immediate_alert_without_artifacts; test_alert_downgrade_on_cooling; test_unknown_sensor_rejected; test_alert_rejects_nonmonotonic_request | FR-5, FR-6, FR-8, NFR-4 |
| `test_residual_forecasting.py` (11) | test_target_is_future_delta; test_extra_features_are_past_only; test_missing_history_drops_examples; test_sensor_isolation; test_shrinkage_zero_for_bad_correction; test_shrinkage_one_for_perfect_correction; test_shrinkage_rejects_bad_arrays; test_models_fit_save_load_and_evaluate [3: ridge, random_forest, hist_gradient_boosting]; test_no_targets_cross_partition | FR-6, FR-9 |
| `test_warning_lead_time.py` (11) | test_one_incident_multiple_warning_windows_earliest_lead; test_missed_incident; test_false_warning_episodes_are_deduplicated; test_nan_break_is_uncertain_not_confirmed; test_partition_left_censored; test_exact_threshold_is_crossing; test_no_warning_after_threshold_already_crossed; test_reject_duplicate_forecast_keys; test_reject_threshold_mismatch; test_no_eligible_origin_means_unscorable; test_missing_minute_breaks_incident | FR-8 |
| `test_baseline.py` (10) | test_exact_15_minute_prediction_and_metrics; test_missing_origin_and_target_are_excluded; test_missing_timestamp_not_treated_as_next_minute; test_two_sensors_not_mixed; test_split_boundary_is_not_crossed; test_empty_pairs_have_null_metrics; test_rmse_is_computed_from_squared_errors_not_mean_absolute_errors; test_reject_duplicate_sensor_timestamps; test_reject_bad_horizon; test_supported_horizons_have_correct_timedelta | FR-9, NFR-3 |
| `test_forecast_models.py` (10) | test_lag_features_use_past_only_and_do_not_mix_sensors; test_future_mutation_does_not_change_past_features; test_exact_horizon_and_partition_boundary; test_gap_does_not_become_false_lag_and_later_recovers; test_missing_humidity_or_temperature_excludes_examples; test_all_models_fit_and_predict_on_same_examples; test_metrics_math_and_empty; test_reject_train_validation_overlap_and_sensor_mismatch; test_reject_unsupported_horizons_and_duplicate_timestamps; test_joblib_roundtrip | FR-6, FR-9 |
| `test_threshold_warning.py` (9) | test_future_peak_exact_horizon_and_no_origin_as_target; test_future_nan_invalidates_example_not_filled; test_missing_history_invalidates_origin; test_gap_row_absent_not_treated_as_filled; test_sensor_isolation; test_warning_excludes_existing_violation; test_confusion_metrics_and_zero_denominators; test_invalid_inputs; test_split_validation_rejects_overlap | FR-8 |
| `test_preprocessing.py` (6) | test_load_source_schema_and_sort; test_invalid_dates_and_duplicate_timestamps_rejected; test_resampling_does_not_fill_long_gap; test_min_coverage_and_invalid_readings; test_shared_chronological_splits_and_no_overlap; test_multiple_sensors_preserve_identity | FR-2, FR-3, NFR-3 |
| `test_trend_forecasting.py` (2) | test_trend_improves_linear_series; test_matched_examples_and_time_horizon | FR-6 |
| `test_health.py` (2) | test_health_endpoint_returns_service_identity; test_predictions_reject_invalid_payload | NFR-4 |
| `test_audit.py` (1) | test_lifecycle_alert_warning_and_invalid_request_are_audited | FR-17 |

## Appendix B: How to Reproduce

Automated suites with coverage (start Docker first for the MongoDB integration tests):

```bash
bash ./mvnw --batch-mode verify
./.venv/bin/python -m pip install pytest-cov
./.venv/bin/python -m pytest services/ml/tests --cov=cold_storage_ml --cov-report=term
```

Model artifacts and evaluations (raw files placed as in README Step 4):

```bash
./.venv/bin/python services/ml/scripts/preprocess_dataset.py --inputs data/raw/SENSOR01_preprocessed.csv data/raw/SENSOR02_preprocessed.csv data/raw/SENSOR04_preprocessed.csv --output-dir data/processed/forecasting
./.venv/bin/python services/ml/scripts/evaluate_trend.py
./.venv/bin/python services/ml/scripts/evaluate_threshold_warnings.py --threshold 10
./.venv/bin/python services/ml/scripts/evaluate_trend_test.py
./.venv/bin/python services/ml/scripts/evaluate_shelf_life.py
```

`evaluate_trend_test.py` is the only script that reads `test.csv`. It scores the saved artifacts and selects nothing.

System tests: start MongoDB, the FastAPI service, and the backend as in README Step 7, then call the API. For example:

```bash
curl -s -w '\n%{http_code} %{time_total}s\n' -F file=@SENSOR02_100k.csv http://127.0.0.1:8080/api/v1/datasets
curl -s -H 'Content-Type: application/json' -d '{"datasetId":"<id>","sensorId":"SENSOR02","originTimestamp":"2024-09-03T01:05:00","horizonsMinutes":[15,30,60],"thresholdC":10}' http://127.0.0.1:8080/api/v1/predictions/temperature
curl -s -X PUT http://127.0.0.1:8080/api/v1/audit-logs/x
curl -s "http://127.0.0.1:8080/api/v1/audit-logs?category=DATASET&outcome=FAILURE"
lsof -nP -iTCP -sTCP:LISTEN
```

For FR-19, start MongoDB with `--auth`, run `scripts/setup-mongo-audit.js` as an administrator, then log in as `cold_storage_app` and try `updateOne`, `deleteOne`, and `drop` on `audit_dataset`.
