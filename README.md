# DevPulse AI

DevPulse AI is a local developer analytics project. All names and activity in the sample are fictional. It uses Python 3.12 with SQLite and requires no third-party packages, external services, credentials, or AI model.

## Synthetic data

Run commands in PowerShell from the project directory. This workspace already has a virtual environment. To recreate it on another machine with Python 3.12, run `python -m venv --without-pip .venv`.

```powershell
.\.venv\Scripts\python.exe -m devpulse.seed
.\.venv\Scripts\python.exe -m unittest discover -v
```

The default database is `data/devpulse.sqlite3`. The generator creates 210 days of activity across five repositories and twelve fictional contributors. The final date defaults to yesterday in UTC on the first run. Later runs reuse the same snapshot. Use a different filename to make a new snapshot.

```powershell
.\.venv\Scripts\python.exe -m devpulse.seed --db data/sample.sqlite3 --as-of 2026-06-30 --seed 8421
```

The same end date and seed reproduce the same records with the same generator and Python version. Pull requests can receive several reviews. A deployment represents a production attempt associated with a merged pull request. Review and deployment events after the snapshot cutoff are excluded. The generator simulates workload variation and lighter weekends. Its output is unsuitable for evaluating real people or teams.

See [the development checklist](CHECKLIST.md) for scope and approvals.
