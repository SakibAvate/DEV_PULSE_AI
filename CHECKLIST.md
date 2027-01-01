# DevPulse AI development checklist

## Workspace

- [x] Inspect the selected directory for existing work and project instructions. It was empty.
- [x] Initialize local Git on `main`.
- [x] Create a project virtual environment using the existing Python 3.12 installation.
- [x] Verify SQLite and the standard library test runner are available.
- [x] Confirm the first release scope with the user. Build a local developer analytics dashboard for synthetic Git activity, review times, and delivery trends.

## First release acceptance checks

### Module 1. Synthetic Git data and SQLite storage

- [x] Receive approval to start this module.
- [x] Create a repeatable, offline dataset with repositories, contributors, commits, pull requests, reviews, and deployments.
- [x] Verify chronology, referential integrity, reproducibility, and safe initialization. All four tests in `tests/test_seed.py` passed.

### Module 2. Analytics and local API

- [x] Receive approval to start this module.
- [x] Report activity, review times, and delivery trends by repository and time window.
- [x] Verify metrics against known examples and test the loopback API. Nine tests passed across both modules.
- [x] Benchmark the 90-day overview calculation on the sample database. Median 19.47 ms over 25 local runs, excluding HTTP and JSON serialization.

### Module 3. Dashboard

- [x] Receive approval to start this module.
- [x] Show filterable charts and summaries, including clear identification of synthetic data.
- [x] Exercise the interface, check the layout, and document how to run and verify the release.
- [x] Verify date and repository filters, chart series and intervals, keyboard inspection, theme switching, search, status filtering, and pagination in the browser.
- [x] Inspect desktop, tablet, and phone layouts. Stack records for narrow screens.
- [x] Test daily CSV output against the filtered API response and verify that a second server cannot reuse the active port.
- [x] Pass all 12 automated tests with `python -m unittest discover -v` in the project environment.

### Module 4. Live Git and VS Code

- [x] Receive approval to start Module 4.
- [x] Read a local repository and report commits, churn, authors, branch activity and file hotspots.
- [x] Refresh the live dashboard every ten seconds and distinguish sample data from local activity.
- [x] Configure VS Code tasks, debugging, test discovery, logs and development reloads.
- [x] Verify live updates, error handling, CSV, desktop and mobile layouts, terminal monitoring and server restarts.
- [x] Run all 20 tests using the discovery pattern in the VS Code workspace settings.
- [x] Verify the installed Python debugger recognizes a breakpoint in `RequestHandler.live_report`.
- [ ] Verify a complete interactive F5 pause and resume. The automated debugger client timed out in the sandbox and automatic review denied running it outside the sandbox.
- [x] Document usage and save a local Git checkpoint.

### Module 5. Engineering trends and explainable alerts

- [x] Receive approval for Module 5.
- [x] Compare completed UTC weeks and expose history coverage.
- [x] Explain unusually large commits and daily activity using configurable thresholds.
- [x] Link hotspots and trends to supporting commits and show branch inactivity.
- [x] Persist repository-specific alerts and review actions across restarts.
- [x] Verify automatic refresh, short histories, evidence, rule changes, and responsive layout.
- [x] Pass 29 automated tests including a 60-day temporary Git repository with an inactive branch and a known daily spike.
- [x] Document defaults, limits, and local storage and save a Git checkpoint.

### Module 6.1. ML infrastructure and features

- [x] Receive approval for preparation and dependency installation in the project virtual environment.
- [x] Verify installed packages and lock the dependency versions.
- [x] Compute daily activity, historical baselines, file features and live data coverage.
- [x] Keep model inputs separate from identifiers, evaluation labels and future outcomes.

### Module 6.2. Synthetic datasets and validation

- [x] Generate reproducible activity, anomaly and file-change examples.
- [x] Split by calendar date and exclude outcomes that cross partition boundaries.
- [x] Verify integrity, reproducibility, leakage protection and compatibility with Modules 1–5.
- [x] Document preparation, validation, data limits and VS Code tasks.
- [x] Reproduce all saved records for seed 8421 through 2026-12-22 and pass 36 automated tests.

### Module 6.3. Seven-day activity forecasts

- [x] Receive approval for one multi-output Ridge regression fit on synthetic data.
- [x] Verify the snapshot and use only the training partition for scaling and fitting.
- [x] Evaluate validation and test forecasts against prior-week totals and the 30-day rate.
- [x] Save the fitted parameters, predictions and metrics and verify them without refitting.
- [x] Test and document evaluation, limitations and the VS Code command.
- [x] Pass 40 tests and verify all 980 held-out prediction rows against daily counts.

### Module 6.3.1. Forecast comparison

- [x] Verify and preserve the original Ridge parameters and scores.
- [x] Build repeatable two-year daily histories with release cycles and workload variations.
- [x] Test cutoff-safe relative activity, trends and volatility.
- [x] Compare the frozen Ridge model and historical averages on matching weekly horizons.
- [x] Obtain approval for exactly one Ridge v2 fit and report results by target and repository.
- [x] Replay the saved models, check five unseen histories from the original generator and pass 47 tests.
- [x] Retain v1 as the reference because v2 lost on all four original test targets.

### Module 6.3.2. Random Forest forecasting

- [x] Receive approval for one multi-output Random Forest Regressor.
- [x] Verify both Ridge baselines, the existing forecast dates and training partition.
- [x] Fit once on the same training inputs as Ridge v2 and save the forest separately.
- [x] Compare the saved estimators on the original benchmarks and ten new synthetic histories.
- [x] Check prediction replay, documentation and the VS Code verification task. All 52 tests passed.

### Module 6.4. Isolation Forest anomaly detection

- [x] Receive approval for one Isolation Forest fit and verify the synthetic dataset.
- [x] Train on 585 unmodified repository days with no injected examples or labels.
- [x] Fix the alert threshold using unmodified validation days before evaluating test data.
- [x] Measure precision, recall, F1, false alarms and detection by scenario and repository.
- [x] Replay the saved model, verify report contents and check the VS Code verification command.
- [x] Pass 59 tests with warnings treated as errors. Record weak recall for milder changes and elevated weekend false alarms.

### Module 6.5. Seven-day file-change classification

- [x] Receive approval for one Random Forest Classifier and verify the synthetic snapshot.
- [x] Check chronological splits, previously seen files and trailing activity features.
- [x] Fit once on training rows and preserve the numeric model and reference probabilities.
- [x] Compare classification and top-ranked files with simple baselines and additional synthetic histories.
- [x] Verify classifier and regressor replay, report contents and the VS Code verification command.
- [x] Pass all 64 tests. Document the top-five ranking advantage and weaker overall accuracy than the historical weekly rule.

### Module 6.6. ML dashboard integration

- [x] Receive permission to integrate the five fitted models without training.
- [x] Score synthetic activity and file history through the latest complete snapshot day.
- [x] Add forecast comparisons, anomaly evidence, file rankings and model evaluation.
- [x] Show live Git coverage separately from synthetic model results.
- [x] Verify the browser, model replay and local startup. Pass all 71 tests and document the VS Code workflow.

### Module 7. Ask DevPulse design

- [x] Receive approval for design only.
- [x] Map reports, source boundaries and evidence to the [LLM and RAG design](docs/module-7-design.md).
- [x] Check worked examples against the local synthetic review and forecast reports.

### Module 7.1. Local retrieval and citations

- [x] Obtain approval to implement retrieval and evidence verification without training.
- [x] Provide the [evidence API](docs/evidence-api.md) for sample, live and synthetic ML reports.
- [x] Verify calculations, source filters, stable snapshots, read-only Git and alert history, and changed citations.
- [x] Reproduce review and forecast examples on the local server. Check the cited PRs in PowerShell.
- [x] Pass 15 new tests and all 86 project tests. Repeat the Windows POST rejection test 50 times after fixing response delivery.

### Module 7.2. LLM selection and integration planning

- [x] Receive approval for planning and read-only public documentation checks.
- [x] Check local hardware and document the [model recommendation, budget and integration plan](docs/module-7-2-plan.md).
- [x] Specify citation validation, privacy controls, offline fallback and proposed pilot tests.

### Module 7.2.2. Simulated adapter and verification

- [x] Receive approval to implement the adapter with simulated responses.
- [x] Add the [local question API](docs/assistant-api.md), allowlisted answers, scope checks, source citations and fallback.
- [x] Verify the simulated endpoint on port 8767, including the two review medians and difference.
- [x] Pass all 14 new adapter tests, including the 30 scripted examples. Pass the 100-test suite.

### Modules 7.2.3–7.2.5. Synthetic-only Qwen pilot

- [x] Receive explicit permission to download the selected GGUF and portable CUDA runtime, connect locally and benchmark synthetic data only.
- [x] Add seven runtime boundary tests. Check synthetic-only access and artifact integrity.
- [x] Verify the three published SHA-256 values, protected loopback runtime and HTTP source restriction.
- [x] Evaluate thirty questions, twelve safeguards and ten new paraphrases. Record the [results and limitations](docs/module-7-2-results.md).
- [x] Pass all 109 automated tests. Verify the synthetic HTTP endpoint, then stop the local model.
- [ ] Ask separately before any training, other model, cloud connection or use of live data with Qwen.
- [x] Obtain separate approval for Module 7.3 dashboard integration.

### Module 7.3. Interactive Ask DevPulse dashboard

- [x] Connect the existing local Qwen model to synthetic engineering and ML reports only.
- [x] Add suggested prompts, typed follow-ups, report filters, citation details and a reset action.
- [x] Verify review medians and previous dates, a typed threshold follow-up, ML file results and filter resets in the browser. Check mobile and desktop layouts.
- [x] Confirm local readiness, existing server detection and rejection of live chat requests.
- [x] Check JavaScript syntax and pass all 115 Python tests. Document the [VS Code walkthrough](docs/assistant-api.md).
- [ ] Obtain approval before another module, live Git integration with chat or new model training.

### Module 7.4.1. Read-only GitHub authentication

- [x] Add a hidden, one-time VS Code token prompt and fixed GitHub identity request.
- [x] Document [selected private repositories, public access and revocation](docs/github-auth.md).
- [x] Pass six isolated authentication tests and all 121 suite tests.
- [x] Account owner confirmed the authenticated GitHub dashboard.
- [x] Obtain approval for all of 7.4, selected repository sync and optional local aggregate answers.

### Modules 7.4.2–7.4.8. GitHub dashboard

- [x] 7.4.2. Discover repositories after account confirmation. Add search, visibility filter and selection.
- [x] 7.4.3. Import default branch commits, PRs, submitted reviews and issues into separate SQLite snapshots.
- [x] 7.4.4. Compare personal and repository activity, review waits and issue closure times.
- [x] 7.4.5. Add session-only refresh, pause and recovery from failed sync.
- [x] 7.4.6. Add the GitHub view, VS Code tasks and an offline demo. Exercise the browser workflow.
- [x] 7.4.7. Check per-repository coverage without training.
- [x] 7.4.8. Verify aggregate-only local Qwen answers for three preset questions on demo counts.
- [x] Account owner confirmed the first live sync. Verified saved totals against the dashboard and checked ML coverage.
- [ ] Ask before another module, new model training or any publication.

### Modules 7.5.1–7.5.8. Unified GitHub reporting

- [x] Add source selection and carry filters across GitHub dashboards.
- [x] Add repository comparisons, PR evidence and submitted review details.
- [x] Support optional read-only Actions and deployment imports and distinguish missing data from zero.
- [x] Route typed questions locally, limit Qwen inputs to approved aggregates and verify supporting counts.
- [x] Add snapshot alerts and per-repository ML coverage gaps. Offer 180, 365 and 730 days of history.
- [x] Provide opt-in current-user DPAPI storage, a removal task and saved snapshot restore.
- [x] Read the earlier account snapshot without modifying it. Verify demo reports in the browser, three fictional Qwen questions and all 144 automated tests.
- [x] Confirm the updated dashboard after private sign-in with five selected repositories.
- [x] Verify the live delivery import. The dashboard reported no missing workflow or deployment sources across eight selected repositories.
- [ ] Obtain separate approval before Module 8, any new model training or publishing.

### Module 7.6. Cited answers, weekly reports and evaluation

- [x] Add Quick and Detailed answers and inspectable GitHub citations.
- [x] Compare seven complete UTC days against the preceding week and export the report with evidence.
- [x] Validate local Qwen choices against aggregate evidence and label calculated fallbacks.
- [x] Run the offline retrieval evaluation, 24 local model trials and 155 tests. Record [results and limitations](docs/module-7-6-results.md).
- [x] Verify the offline dashboard in a browser and check the Markdown export.
- [x] Confirm the updated task and local Qwen are running after private sign-in on port 8770.
- [ ] Obtain separate approval before Module 8 or training any new model.

## Approval gates

- Ask before implementing each Module 7 stage, starting another module or training any new model.
- Ask first if work requires external services, unfamiliar downloads, sensitive credentials, untrusted code execution, changes outside this project, system installations, administrator access, deleting important files, or publishing code.
