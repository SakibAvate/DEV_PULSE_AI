# DevPulse AI

DevPulse AI supports [selected GitHub repositories](docs/github-dashboard.md), [Live Git](http://127.0.0.1:8765/?view=git) for a local working tree and a [sample dashboard](http://127.0.0.1:8765/) with fictional activity. The GitHub task requires a read-only fine-grained token. The offline demo, local Git and sample reports can run without GitHub access.

Open [Ask DevPulse](http://127.0.0.1:8769/?view=chat) to explore synthetic engineering and ML reports with local Qwen. Ask **How did first review time change?** and select a citation to check its dates and source. The [chat guide](docs/assistant-api.md) explains follow-ups, [report evidence](docs/evidence-api.md) and the limits of the answers.

## Run, debug and monitor in VS Code on Windows

For Module 7.6, start **DevPulse: GitHub dashboard with local Qwen** and open [GitHub activity](http://127.0.0.1:8770/?view=github). After confirming your account, choose **Open saved report** or sync a new selection. In [Ask DevPulse](http://127.0.0.1:8770/?view=github&tab=chat), compare **Quick** and **Detailed** answers or choose **Weekly report**. Select an evidence number to inspect both periods. See the [GitHub walkthrough](docs/github-dashboard.md) and [RAG and local model evaluation](docs/module-7-6-results.md).

For real account activity, follow the [GitHub dashboard walkthrough](docs/github-dashboard.md). The optional [identity check](docs/github-auth.md) verifies your account once and exits.

Open the project folder containing `.vscode` and `.venv`. The tasks call the workspace Python executable directly. The Python and Python Debugger extensions enable test discovery and F5 debugging.

| Goal | Action | Dashboard |
| --- | --- | --- |
| Sync selected GitHub repositories | **Terminal → Run Task → DevPulse: GitHub dashboard** | [GitHub on port 8770](http://127.0.0.1:8770/?view=github) |
| Ask questions and export weekly reports | **DevPulse: GitHub dashboard with local Qwen** | [Ask DevPulse](http://127.0.0.1:8770/?view=github&tab=chat) |
| Evaluate retrieval and Qwen on fictional data | **DevPulse: Evaluate GitHub RAG and local Qwen** | [Run instructions and results](docs/module-7-6-results.md) |
| Explore the GitHub dashboard offline | **DevPulse: GitHub offline demo** | [Demo on port 8771](http://127.0.0.1:8771/?view=github) |
| Chat with local Qwen | Choose **Terminal → Run Task → DevPulse: Run local Qwen (synthetic only)** and wait for the chat link | [Ask DevPulse on port 8769](http://127.0.0.1:8769/?view=chat) |
| Preview chat with simulated answers | Press **Ctrl+Shift+B** | [Simulation on port 8767](http://127.0.0.1:8767/?view=chat) |
| Check the running server | Open Live Git. If stopped, choose **Terminal → Run Task → DevPulse: Run dashboard** | [Port 8765](http://127.0.0.1:8765/?view=git) |
| Debug with breakpoints | In **Run and Debug**, select **DevPulse: Debug live Git** and press **F5** | [Port 8766](http://127.0.0.1:8766/?view=git) |
| Preview edits on save | Press **Ctrl+Shift+B** for **DevPulse: Run with auto-reload** | [Port 8767](http://127.0.0.1:8767/?view=git) |
| Monitor Git in the terminal | Choose **Terminal → Run Task → DevPulse: Monitor live activity** and select the server port | One update every 10 seconds |
| Read another trusted local working tree | Run **DevPulse: Run another local repository** and enter its absolute folder path without quotes | [Port 8768](http://127.0.0.1:8768/?view=git) |
| Run the test suite | Choose **DevPulse: Run tests** or use the Testing sidebar | Use **DevPulse: Debug tests** for breakpoints |

For a first breakpoint, open [devpulse/server.py](devpulse/server.py) and click the gutter beside the call to `self.server.live.report`. Start the debugger and click **Refresh now** in the port 8766 dashboard. Inspect `days`, press **F10** to step over the report, and expand `payload` in Variables. Use **F5** to continue and **Shift+F5** to stop debugging. Clear the breakpoint when finished because the dashboard polls while open.

The auto-reload task watches Python files under `devpulse`, including the ML package, and assets in `devpulse/web`. Saving one restarts that development server and reloads its browser page. The server terminal prints HTTP requests and errors. Stop tasks with **Terminal → Terminate Task** or Ctrl+C in their terminals. Each mode has a separate port, so a breakpoint in one server does not pause the others.

PowerShell equivalents for development and monitoring, each in a separate terminal, are below.

```powershell
.\.venv\Scripts\python.exe -m devpulse.dev watch --port 8767
.\.venv\Scripts\python.exe -m devpulse.dev monitor --port 8767
```

## Live Git behavior

The dashboard polls every ten seconds while open. **Refresh now** forces a check. A new commit updates totals, recent commits, file hotspots, contributors and branches. An ordinary file save only updates the code preview when auto-reload is running. A disconnected source is retried and never replaced by synthetic results.

- The default source is this project's working tree. Set `--repo` on the server command to select another trusted local root. Requests cannot select filesystem paths. Git reads committed history locally, without fetching or changing the source. Only the selected repository is served per process.
- Live ranges include today in UTC, based on commit timestamps. Comparison windows have the same length. Overall counts deduplicate commits across local branches and detached HEAD. Each branch count includes reachable shared ancestors. Contributor totals group by author name. The latest 25 commits and top 20 contributors and files are shown.
- Churn counts added and deleted text lines. Replacements contribute to both. Renames count as deletion and addition. Binary changes count toward file activity only. Merge commits count once with no extra line changes.
- The server builds an in-memory SQLite snapshot and refreshes it when branch tips, checkout or UTC day change. Alert evidence is stored separately on disk. This local version supports up to 10,000 commits within the 180-day comparison horizon and a 30-second timeout per Git command.
- `GET /api/git?days=30` returns the live report. `GET /api/git.csv?days=30` exports daily totals. Both accept 7, 14, 30 or 90 days. The live view omits PR review and deployment metrics because local Git lacks those records.

## Engineering trends and alerts

Open [Insights](http://127.0.0.1:8765/?view=insights). The date selector controls the open feed, file hotspots, branch counts and daily Git CSV. Switch to **History** to see every recorded alert for this repository, including acknowledged, dismissed and expired findings. **View evidence** shows the rule calculation, commit IDs, subjects, authors and change totals. A daily spike also includes its baseline by day.

The **Rules** button shows the active configuration. Edit [rules.json](rules.json) in the DevPulse project and save. The next live request picks up the change, even without a new commit. Use **Refresh now** for an immediate check. If a rule is invalid, Insights displays an error until you fix the file. The basic Live Git metrics remain available.

| Setting | Initial behavior |
| --- | --- |
| `large_change` | One alert per commit exceeding 500 additions, 300 deletions or 15 files. All exceeded limits appear together. Equality passes. |
| `daily_spike` | A completed day must exceed 2.5 times its preceding 28-day average and reach at least 5 commits or 500 lines of churn for the corresponding metric. Each metric is evaluated separately. |
| `minimum_active_days` | At least 4 of those 28 days must contain commits. Days without commits count as zero after the start of known Git history. |
| `inactive_branch_days` | Mark a branch inactive when its tip commit is at least 30 UTC calendar days old. This label is independent of the selected range. |

Set either alert rule's `enabled` field to `false` to disable it. Counts must be positive integers. The baseline accepts 7–90 days and the multiplier must be above 1 and at most 1000.

**Weekly trends** compares the last two completed Monday–Sunday weeks in UTC and shows up to eight complete weeks. Select a row to see its commits. With limited history, the dashboard shows the available coverage and waits for enough data. Select any hotspot path for commit evidence with line counts specific to that file. Hotspots are ranked by commit count, then by churn.

**Storage and refresh.** Open Live Git and Insights pages poll every ten seconds. Live API requests evaluate a rolling 90-day period on changes to the Git snapshot or rules. No monitoring runs with all clients closed. Alert state is keyed by working tree path and commit ID or spike date in the Git-ignored `data/alerts.sqlite3`. This file stores the latest matching calculation and commit metadata, including author names and subjects. It stores no file contents. Repeated scans preserve the first detection time and review state. **Reopen** restores an alert to the open feed when it still matches the active rules and selected dates. Renaming the working tree starts a separate history.

## Start the local server

Open [DevPulse AI](http://127.0.0.1:8765/) if the server is already running. Otherwise, run the following in PowerShell from the project directory, then open the same link. This workspace already has a virtual environment. To recreate it on another machine with Python 3.12, run `python -m venv --without-pip .venv` first.

```powershell
.\.venv\Scripts\python.exe -m devpulse.server
```

The server listens only on `127.0.0.1` and creates the sample database if it is missing. Use `--port 8766` for a different port or `--db data/sample.sqlite3` to open a different snapshot. Press Ctrl+C in the server terminal to stop it.

## Explore the sample dashboard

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

## Offline ML preparation (Modules 6.1 and 6.2)

The dashboard still runs with the standard library. The optional ML commands use the project's Python 3.12 virtual environment. [requirements-ml.txt](requirements-ml.txt) pins the Windows x64 wheels and their hashes. To restore the environment on that platform with approved package access, run `.\.venv\Scripts\python.exe -m ensurepip` followed by `.\.venv\Scripts\python.exe -m pip --require-virtualenv install -r requirements-ml.txt`.

In VS Code, choose **Terminal → Run Task** and select **DevPulse: Prepare ML datasets**, **DevPulse: Verify ML datasets** or **DevPulse: Check live Git coverage**. The equivalent PowerShell commands are

```powershell
.\.venv\Scripts\python.exe -m devpulse.ml prepare
.\.venv\Scripts\python.exe -m devpulse.ml verify
.\.venv\Scripts\python.exe -m devpulse.ml coverage
```

Preparation reads the sample database's seed and end date, then recreates the synthetic history in memory. If the database is absent the defaults are seed 8421 and yesterday UTC. For a fixed snapshot, add `--as-of 2026-12-22 --seed 8421` to both preparation and verification. The SQLite snapshot and JSON report live under `data/ml/` and stay out of Git. Existing files are checked and preserved. Verification rebuilds every row, checks SQLite integrity and compares the report, package versions and stored values. Use a different seed or end date to prepare another snapshot.

| Table | Inputs available at the end of a UTC day | Outcome |
| --- | --- | --- |
| `activity` | Daily commits, line counts, contributors, 7- and 30-day means, weekly changes | Totals for commits, additions, deletions and churn over the following seven days |
| `anomaly` | Current activity and baselines computed through the previous day | `y_injected` marks artificial bursts, large diffs and quiet days for evaluation only |
| `file_activity` | Recent touches, churn, authors and days since the last change for previously observed paths | Whether that file changes in the next seven days |

All five repositories share the same chronological 70/15/15 split of 210 days. Historical windows can use earlier partitions. Seven-day outcomes must fit entirely within their own partition. The report lists the input columns, which exclude identifiers and labels. Controlled anomaly examples appear only in validation and test. Original days have no real anomaly classification. The synthetic file paths simulate editing patterns and preserve each commit's line totals. These examples cannot establish real-world accuracy.

Coverage reads local Git history for the last 180 complete UTC days in memory. Preliminary checks use 90 days of history for forecasting, 60 active days for anomaly detection and 500 commits for file activity. File-level coverage and predictive quality still require separate evaluation. No live history enters the synthetic snapshot. Each model requires separate approval before training. LLM and RAG work is reserved for Module 7.

## Seven-day Ridge forecasts (Module 6.3)

Open the [local evaluation report](data/ml/ridge-v1-2026-12-22-8421/report.html) in a browser. Expand a target to see actual and predicted totals for each synthetic repository. In VS Code, **Terminal → Run Task → DevPulse: Verify Ridge forecasts** checks the saved results without retraining. The equivalent PowerShell command is

```powershell
.\.venv\Scripts\python.exe -m devpulse.ml.forecast verify
```

One multi-output Ridge estimator used 18 features, fixed α = 1 and the SVD solver. Both the feature means and standard deviations came exclusively from 555 training rows with outcomes through October 20, 2026. No settings were selected using validation or test scores. Each forecast uses information available at the end of its cutoff day to estimate the next seven days. Predictions are evaluated unrounded.

| Synthetic test target | Ridge MAE | Prior week MAE | 30-day rate MAE | Ridge RMSE | Ridge R² | Ridge WAPE |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Commits | 8.23 | 12.02 | 10.42 | 11.33 | 0.875 | 11.0% |
| Added lines | 585.30 | 746.07 | 696.93 | 874.40 | 0.792 | 14.2% |
| Deleted lines | 253.78 | 317.82 | 246.85 | 324.22 | 0.783 | 16.2% |
| Churn | 748.42 | 1,000.99 | 923.39 | 1,095.48 | 0.820 | 13.2% |

The 125 test forecasts per target span five repositories and 25 cutoff dates from November 21 to December 15, 2026. Adjacent seven-day windows share six days. The prior-week estimate repeats the last seven days. The 30-day estimate multiplies the trailing daily average by seven. MAE and RMSE are in commits or lines. WAPE divides total absolute error by total observed volume.

The earlier 120 validation forecasts favored the 30-day estimate on three targets. Pooled test R² reflects differences in repository size. Within individual repositories, 14 of the 20 test R² scores were negative. These results do not establish reliable tracking of weekly changes or live performance.

The local folder holds numeric parameters in `model.json`, all held-out forecasts in `predictions.csv`, detailed scores in `metrics.json` and the offline HTML report. Git excludes these artifacts. Verification regenerates the original synthetic snapshot in memory, checks its identity, applies the saved coefficients and compares the outputs. The separate `train-once` action is reserved for an approved fit and refuses to replace this run. No training runs automatically in tests, the dashboard or VS Code tasks.

## Comparing Ridge forecasts (Module 6.3.1)

Open the [local comparison report](data/ml/comparison-631/ridge-v2/report.html) to expand the repository results. Run **DevPulse: Verify Ridge comparison** in VS Code or use the following command to replay both models without fitting.

```powershell
.\.venv\Scripts\python.exe -m devpulse.ml.comparison verify
```

The [experiment design](data/ml/comparison-631/design.json) records the original model digest, new synthetic seeds, dates and feature order. The new simulation includes shared workload, seasonal staffing, release cycles and brief pauses. For each cutoff the candidate uses only observed counts across the five repositories, including 7–56 day windows, recent volatility, changes and activity four weeks before the forecast week. The inputs and targets use a scale based on the repository's trailing eight-week average commit count. The simulator's internal schedule is excluded.

Ridge v2 used one multi-output fit with a fixed penalty of 100 and the SVD solver. Its 3,340 daily training rows come from 730 days ending August 18, 2026, in seed 6310. The first 55 days supply history and each outcome requires seven further days. Only the training partition supplies feature means and standard deviations. Nine subsequent weeks served as validation. Neither estimator was tuned or refit during rolling evaluation. Each forecast uses the observations available at its own cutoff.

| Test set | Forecasts per target | Targets with lower MAE for v2 |
| --- | ---: | ---: |
| Release cycles and pauses, seeds 6310–6314 | 225 | 4 of 4 |
| Original generator, new seeds 8422–8426 | 225 | 1 of 4 |
| Original Module 6.3 test, seed 8421 | 125 | 0 of 4 |

The first two groups use the same nine non-overlapping weeks ending October 27 through December 22, 2026. The follow-up group using the original generator was added after seeing the first results. Their equal-weight summary is exploratory. The original daily test has overlapping horizons and is reported separately. The simulation, history length, inputs and regularization changed together. Retain v1 as the reference until improved performance transfers more consistently.

The comparison folder is local and excluded from Git. The [full metrics](data/ml/comparison-631/ridge-v2/all_metrics.csv) and [repository metrics](data/ml/comparison-631/ridge-v2/all_repos.csv) include both historical averages. The [candidate](data/ml/comparison-631/ridge-v2/model.json) is separate from the original model. Preparation and verification never train. The one-time fitting action refuses to reuse a run directory and requires separate approval for any new fit.

## Random Forest comparison (Module 6.3.2)

Open the [local forest report](data/ml/forest-632/report.html) and expand each test set for repository details. Run **DevPulse: Verify Random Forest comparison** in VS Code or replay the saved models in PowerShell.

```powershell
.\.venv\Scripts\python.exe -m devpulse.ml.forest verify
```

One multi-output Random Forest Regressor used the same 3,340 synthetic training rows and 33 features as Ridge v2. Its 256 bootstrap trees use depth at most 10, at least 24 samples per leaf, a 60% feature fraction and seed 6320. Each target is divided by the trailing weekly commit scale and then by its training standard deviation to balance the split criterion. No parameters were tuned.

Both Ridge models are frozen. The comparison checks their previous predictions before adding the forest. Ten additional histories use seeds 6321–6325 for the release-cycle simulation and 8431–8435 for the original generator. Each history covers the same nine non-overlapping forecast weeks across five repositories. The combined scores pool 450 forecasts per target and exclude earlier benchmarks.

| MAE on ten new histories | Ridge v1 | Ridge v2 | Random Forest |
| --- | ---: | ---: | ---: |
| Commits | 9.46 | 8.52 | 8.45 |
| Added lines | 663.84 | 609.03 | 597.08 |
| Deleted lines | 241.17 | 229.21 | 228.30 |
| Churn | 831.89 | 764.70 | 754.02 |

The small average gains vary by history. The forest lost to Ridge v1 and v2 on all four original test targets. The 30-day rate also beat the forest on three targets in the five new histories from the original generator. Keep the reference models for future evaluations. These experiments do not establish accuracy on live repositories.

The [model settings](data/ml/forest-632/model.json), numeric tree arrays, [predictions](data/ml/forest-632/predictions.csv) and [scores](data/ml/forest-632/metrics.csv) stay in the ignored local data directory. Verification checks the data and model hashes, traverses the saved trees, compares outputs to the original scikit-learn predictions, and checks the generated files. Verification and tests never refit. The one-time fit action refuses to replace the saved run.

## Isolation Forest anomaly detection (Module 6.4)

Open the [local anomaly report](data/ml/isolation-64/report.html) to inspect the confusion matrix, scenario detection rates, repository breakdown and every missed case and false alarm in the primary test. Run **DevPulse: Verify Isolation Forest** in VS Code or replay it with

```powershell
.\.venv\Scripts\python.exe -m devpulse.ml.isolation verify
```

One Isolation Forest used 256 trees, 256 samples per tree and random seed 6400. The fit used 585 unmodified synthetic repository days through October 20, 2026. It received no labels. The 17 inputs compare commits, additions, deletions, churn and contributors with their trailing 7-day and 30-day means and the previous four matching weekdays. Two more inputs measure commits per contributor and churn per commit. Each injected example is a separate variation on a day. It cannot change another day's history.

Higher scores indicate shorter isolation paths. An alert requires a score strictly above the eighth-highest score among 155 unmodified validation days. This limits validation false alarms to seven under a 5% budget. The threshold remains fixed for all subsequent tests. The primary test covers November 21 through December 22, 2026.

| Evaluation | Detected | False alarms | Precision | Recall | F1 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Primary test | 99/100 | 11/160 | 90.00% | 99.00% | 94.29% |
| Milder changes on the same days | 47/100 | 11/160 | 81.03% | 47.00% | 59.49% |
| Five additional histories | 500/500 | 50/800 | 90.91% | 100.00% | 95.24% |

The primary test includes fourfold bursts, large line changes and complete inactivity. The follow-up uses doubled activity, smaller line changes and roughly halved counts. The two tests share controls. Additional seeds 6401–6405 use the original scenarios. An alert on any unmodified day counts as a false alarm for this benchmark. On the primary test, eight of 50 weekend controls triggered alerts, compared with three of 110 weekdays. Anomalies occur frequently by design, so precision here may exceed live precision. Existing live alert rules are unchanged.

The [settings](data/ml/isolation-64/model.json), numeric trees, [scored examples](data/ml/isolation-64/predictions.csv) and [metrics](data/ml/isolation-64/metrics.json) stay local. Verification rebuilds the inputs, checks file hashes, compares replayed scores to scikit-learn, recalculates the cutoff and verifies the saved outputs. The fit action refuses to replace an existing run.

## Seven-day file-change classifier (Module 6.5)

Open the [local file-change report](data/ml/file-change-65/report.html) for a confusion matrix, ranking comparisons and examples from the final test week. In VS Code run **DevPulse: Verify file-change predictions**, or replay the saved classifier from PowerShell.

```powershell
.\.venv\Scripts\python.exe -m devpulse.ml.file_change verify
```

One Random Forest Classifier predicts whether a previously observed file changes at least once in the next seven complete UTC days. It used 256 trees, a maximum depth of 12, at least 30 samples per leaf and seed 6500. Its 26,382 training rows have outcomes through October 20, 2026. The eight original file inputs are supplemented by daily touch frequency, the fraction of days with activity and the fraction of completed seven-day windows with a change, looking back up to 84 days. File names and repository identifiers only identify rows and help form rankings. Ties use a deterministic hash of the path.

Each primary test cutoff ranks 48 observed files per repository across five repositories. The 25 daily cutoffs from November 21 to December 15, 2026 have overlapping seven-day windows. A fixed 0.50 threshold produced 69.07% accuracy, below the 70.83% achieved by predicting a change when the file changed in at least half the prior weekly windows. Always predicting a change reached 68.53% accuracy.

| Ranking | Precision at 5 | Precision at 10 | ROC-AUC |
| --- | ---: | ---: | ---: |
| Random Forest | 96.96% | 91.12% | 0.727 |
| Historical weekly rate | 92.80% | 90.24% | 0.727 |
| Prior 30-day touch count | 92.48% | 82.40% | 0.672 |

The top five included 606 changes in 625 selections. The same file may appear at multiple cutoffs. A follow-up with five new synthetic seeds (6501–6505) and three non-overlapping weeks each gave 97.60% precision at five. The generator favors repeatedly edited files, so these results support synthetic prioritization only. New paths and live performance remain unevaluated.

The [model settings](data/ml/file-change-65/model.json), numeric tree arrays, [held-out predictions](data/ml/file-change-65/predictions.csv) and [metrics](data/ml/file-change-65/metrics.json) stay in the ignored local data directory. Verification regenerates the synthetic inputs, checks file-change outcomes against commit records and reproduces the saved scikit-learn probabilities without fitting. The training command refuses to overwrite an existing run.

## ML dashboard (Module 6.6)

1. In VS Code, use **File → Open Folder** and select `E:\projects\DEV PULSE AI`, the folder containing `.vscode` and `.venv`.
2. Press **Ctrl+Shift+B** to run **DevPulse: Run with auto-reload**. The terminal prints the ML dashboard URL. [Open port 8767](http://127.0.0.1:8767/?view=ml).
3. Select a repository and compare **Ridge v1**, **Ridge v2** and the **Random Forest Regressor**. Select a forecast card to change the chart. Open a file row or an anomaly to inspect the supporting activity.
4. Use **Model performance** to review the five loaded models and **Live Git readiness** to refresh coverage for the selected local working tree. For Python breakpoints, choose **DevPulse: Debug ML dashboard** in **Run and Debug** and press **F5**. This uses port 8766 and the existing Python Debugger extension.

The forecast uses the synthetic snapshot through December 22, 2026 and estimates totals for December 23–29. Forecasts and file scores run from the saved model parameters. The file heatmap shows past touches, and anomaly evidence comes from the synthetic test period. All Git coverage is based on the last 180 completed UTC days. The live coverage minimums are preliminary and model scores apply to the synthetic source only.

The ML view expects the existing artifacts under `data/ml` and packages in the project virtual environment. A clean checkout needs those local artifacts to display predictions. Overview, reviews, deployments and Live Git remain available with the standard library.

## Sample analytics API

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
