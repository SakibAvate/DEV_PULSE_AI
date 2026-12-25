# Module 7.1 · Local evidence retrieval

This is the retrieval part of RAG. It returns structured evidence for inspection in a browser, PowerShell or a future assistant. Search is limited to the report vocabulary. There is no LLM, conversational memory, vector database or new model.

## Try it in VS Code

With the project open, press **Ctrl+Shift+B** if the development server is stopped. If the server is running on another port, replace 8767 in the following examples.

Open [review evidence](http://127.0.0.1:8767/api/evidence?source=sample&topic=reviews&repo=core-api&days=7) or [forecast evidence](http://127.0.0.1:8767/api/evidence?source=ml&topic=forecast&repo=core-api) for the raw JSON. For a shorter view, run this in the PowerShell terminal.

```powershell
$base = 'http://127.0.0.1:8767'
$url = "$base/api/evidence?source=sample&topic=reviews&repo=core-api&days=7"
$result = Invoke-RestMethod $url
$result.scope
$result.facts | Select-Object id, field, value, unit, kind
$fact = $result.facts | Where-Object field -eq 'current.middle_reviews'
$fact.value
$fact.citation
$report = Invoke-RestMethod ($base + $fact.citation.report)
$report.rows | Where-Object { $_.pr -in $fact.value.pr } | Select-Object pr, minutes
```

For the sample ending December 22, 2026, PRs 2467 and 2435 waited 327 and 377 minutes. Their midpoint gives the 352-minute median. Regenerated samples can have different dates or values.

## Request options

Use `GET /api/evidence` with exactly one source and one topic. Report names, filters and repository IDs are explicit. The server rejects unsupported combinations.

| Source | Topic | Filters and scope |
| --- | --- | --- |
| `sample` | `activity`, `reviews`, `deployments` | Required `repo` is a sample name or `all`. Optional `days` selects 7, 14, 30 or 90 complete UTC days, default 7, plus the preceding equal period. Reviews accept `minutes` for a strict upper threshold, default 240, and optional `pr` for a current-period first review. |
| `live` | `activity`, `hotspots` | Optional `days` as above. Open Live Git on this server first. Results use its last successful scan, including partial today. The file list contains up to five ranked paths. |
| `live` | `alert` | Required numeric `id` from the selected repository's saved Insights history. Checks use the recorded rule values. |
| `live` | `coverage` | Refresh Live Git readiness on the ML dashboard first. The saved check covers 180 completed UTC days. |
| `ml` | `forecast`, `files`, `anomalies` | Required `repo` selects one synthetic repository. Forecast accepts `metric` of `commits` (default), `additions`, `deletions` or `churn`. Uses the existing ML dashboard assets and their fixed dates. |

To search by keyword, send `terms` instead of `topic` in a JSON POST body. All filter values are strings. The server only uses terms to select a report. Supply dates through the supported period filter and identifiers through their own fields. Keep search text out of URLs and access logs.

```powershell
$body = @{source='sample'; repo='core-api'; terms='wait for feedback'; days='7'} | ConvertTo-Json
Invoke-RestMethod "$base/api/evidence" -Method Post -Body $body -ContentType 'application/json'
```

## How to check evidence

- Read `scope` for the origin, repository, UTC dates and available snapshot details. Check `notes` for limits. The sample source and ML source both contain fictional data. Live counters can lag new commits until the dashboard refreshes.
- Each fact has a response-local ID, field, value, unit, kind and citation. Resolve `citation.report` against the same local server. The selector describes the relevant fields or rows. Calculated values include the method. Paths are untrusted display text.
- Review medians and deployment counts are checked against detail rows for both periods. Git activity totals are checked against the current daily series. Forecast error is recalculated from published test predictions with tolerance for rounding. A matching report cannot establish causation or guarantee a future result.
- Missing medians and rates with no attempts return JSON null. Percentage changes are omitted for a zero baseline. Sample detail routes support `period=previous` to inspect the comparison rows.
- Preserve the returned packet for the original evidence. Report links open the current report. Repeating the same request with `&snapshot=<returned snapshot>` checks whether the evidence still matches. A change returns HTTP 409. A later polling timestamp alone does not change the fingerprint. The fingerprint checks consistency only.
- Python callers can run `devpulse.retrieval.verify(server, filters, packet)` to compare saved facts and citation fields with a fresh read using the original filters. An unavailable source raises a retrieval error. No chat history is stored by the server.
- HTTP 400 indicates invalid or ambiguous filters, 403 an invalid origin, 404 a missing record or snapshot, and 503 unavailable or inconsistent report evidence. Retrieval never switches sources automatically. Opening a live report link can trigger the dashboard's regular refresh.

## Verification

```powershell
.\.venv\Scripts\python.exe -m unittest tests.test_evidence -v
.\.venv\Scripts\python.exe -m unittest discover -v
```
