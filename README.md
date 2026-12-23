# DevPulse AI

DevPulse AI is an offline dashboard for Git activity, first-review times, and deployment trends. All names and activity in the sample are fictional. It uses Python 3.12 with SQLite and a modern browser. It requires no third-party packages, external services, credentials, or AI model.

## Start the local server

Open [DevPulse AI](http://127.0.0.1:8765/) if the server is already running. Otherwise, run the following in PowerShell from the project directory, then open the same link. This workspace already has a virtual environment. To recreate it on another machine with Python 3.12, run `python -m venv --without-pip .venv` first.

```powershell
.\.venv\Scripts\python.exe -m devpulse.server
```

The server listens only on `127.0.0.1` and creates the sample database if it is missing. Use `--port 8766` for a different port or `--db data/sample.sqlite3` to open a different snapshot. Press Ctrl+C in the server terminal to stop it.

## Explore the dashboard

- Select a repository and date range. The overview, code reviews, and deployments share those filters in the URL.
- Toggle the Git activity legend to isolate a series. Weekly totals group days backward from the last day. The first group may be shorter than seven days. Hover, tap, or use the arrow keys on a chart to inspect the exact dates and counts.
- Open **Code reviews** or **Deployments** to search records, filter by status, and page through results. The review table shows the PR status at the end of the snapshot.
- **Export CSV** always downloads daily overview totals for the chosen repository and dates. Table search and status filters affect only the displayed records.
- Select **Synthetic data** to see the metric definitions. The theme button switches between dark and light modes.

## Synthetic data

To initialize the data separately and run the tests, use the following commands.

```powershell
.\.venv\Scripts\python.exe -m devpulse.seed
.\.venv\Scripts\python.exe -m unittest discover -v
```

The default database is `data/devpulse.sqlite3`. The generator creates 210 days of activity across five repositories and twelve fictional contributors. The final date defaults to yesterday in UTC on the first run. Later runs reuse the same snapshot. Use a different filename to make a new snapshot.

```powershell
.\.venv\Scripts\python.exe -m devpulse.seed --db data/sample.sqlite3 --as-of 2026-06-30 --seed 8421
```

The same end date and seed reproduce the same records with the same generator and Python version. Pull requests can receive several reviews. A deployment represents a production attempt associated with a merged pull request. Review and deployment events after the snapshot cutoff are excluded. The generator simulates workload variation and lighter weekends. Its output is unsuitable for evaluating real people or teams.

## Analytics API

Each endpoint accepts `days` (7, 14, 30, or 90, default 30) and `repo` (a repository name or `all`, the default). Date windows cover complete UTC calendar days ending on the snapshot date. For example, open [the 14-day core-api report](http://127.0.0.1:8765/api/overview?days=14&repo=core-api).

| Endpoint | Result |
| --- | --- |
| `GET /api/overview` | Current and previous totals, daily series, review duration bands, and per-repository metrics |
| `GET /api/overview.csv` | CSV download with one record per UTC day, including days without activity |
| `GET /api/reviews` | Pull requests first reviewed during the selected period, newest first |
| `GET /api/deployments` | Production attempts during the selected period, newest first |

- Commits, additions, and deletions use the commit timestamp. Merged PRs use the merge timestamp.
- Review time is the median elapsed time from opening to first review, including nights and weekends. Each PR counts once on the first review date. Unreviewed PRs are excluded. Missing medians are `null`. Review bands start at 0, 1, 4, 12, and 24 hours, inclusive.
- Deployments count all attempts. Successful and failed attempts are also reported separately.
- The comparison period is the same number of days immediately before the current window. Zero-activity days are retained.

See [the development checklist](CHECKLIST.md) for scope and approvals.
