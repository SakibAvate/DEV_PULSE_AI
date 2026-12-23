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

- [ ] Receive approval to start this module.
- [ ] Show filterable charts and summaries, including clear identification of synthetic data.
- [ ] Exercise the interface, check the layout, and document how to run and verify the release.

## Approval gates

- Ask before starting each new project module.
- Ask first if work requires external services, unfamiliar downloads, sensitive credentials, untrusted code execution, changes outside this project, system installations, administrator access, deleting important files, or publishing code.
