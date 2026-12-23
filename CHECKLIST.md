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

## Approval gates

- Stop after Module 5 and ask before starting Module 6 or any subsequent module.
- Ask first if work requires external services, unfamiliar downloads, sensitive credentials, untrusted code execution, changes outside this project, system installations, administrator access, deleting important files, or publishing code.
