# Module 7 design · Ask DevPulse

The [local evidence API](evidence-api.md) and [question API](assistant-api.md) implement Modules 7.1 and 7.2. The [Module 7.2 plan](module-7-2-plan.md) records the model selection and proposed targets. The chat interface, connecting a model to live data and any training require separate approval.

## What a user would see

An **Ask DevPulse** panel would open beside the current dashboard. It would show the data source, repository, UTC dates and last refresh above the question. Answers would put the main finding first, with clickable evidence beside each claim. Opening a citation would show the original value, how it was calculated and a link to the matching report.

### Worked example from the saved sample

**Sample data · core-api · December 16–22, 2026 UTC**

> Why were first reviews slower this week? How many took more than four hours?

The median wait for a first review rose from **2 h 10 min** on December 9–15 to **5 h 52 min** on December 16–22, an increase of **3 h 42 min** [1]. More than four hours elapsed for **21 of 36** pull requests this week, up from **13 of 39** the week before [2]. The longer waits affected more than half of this week's reviewed pull requests. The reports don't record reviewer availability or queue assignments, so they can't establish the cause.

| Citation | What opens in the evidence panel |
| --- | --- |
| [1] Overview | `/api/overview?repo=core-api&days=7` gives previous and current median first-review times of 130 and 352 minutes. The difference is 222 minutes. |
| [2] Code reviews | `/api/reviews?repo=core-api&days=7` and the same route with `&period=previous` give 75 first reviews across the two weeks. Count durations strictly over 240 minutes in each group. Show the matching PRs and denominators. |

The user could follow up with **“Which PRs set the median?”** The two middle waits were 327 minutes for PR #2467 and 377 minutes for PR #2435 [2]. Their average is 352 minutes. This explains the statistic without attributing responsibility to an individual.

### A forecast question

> How many commits does Ridge v1 expect for core-api next week?

For the **synthetic** week of December 23–29, 2026, Ridge v1 forecasts **about 124 commits** [3]. The preceding week recorded 134 [4]. Across 25 overlapping test windows for this repository, the mean absolute error was **11.06 commits** [5]. That average error does not give a prediction interval.

All three citations would open different entries in `/api/ml?repo=core-api` for the December 22 snapshot. Under `metrics.commits`, [3] points to `models.ridge.next` (124.479 rounded for display), [4] to `previous`, and [5] to `models.ridge.mae` with the test dates. The assistant would display the forecast dates even if the user asked much later.

## How retrieval and the LLM would work

Retrieval-augmented generation (RAG) means finding the relevant records for each question and giving them to the language model as context. DevPulse would compute the statistics. The LLM would interpret wording, select relevant comparisons and write a short explanation. The five existing ML models would remain responsible for their own predictions and scores.

1. **Resolve scope.** Read the active filters. Interpret “this week” against the displayed snapshot and show the exact dates. If a question conflicts with the source or could refer to two repositories, ask for clarification. Keep follow-ups tied to the same snapshot until the user changes scope or refreshes.
2. **Choose a report.** Map question terms, metric names, PR numbers and alert IDs to an approved list of reports. For example, “wait for feedback” maps to first-review duration. A model may propose an intent and parameters. The server validates them against the selected source and supported windows before any lookup.
3. **Retrieve and calculate locally.** Use structured report fields for totals, medians, ratios and comparisons. Filter by source, repository and dates before matching text or IDs. Rank exact identifiers first, then relevant labels and dates. Calculate over the full eligible set before selecting illustrative rows. Never infer a total from a short list of recent activity.
4. **Build evidence.** Give each fact a short ID. Store the source, repository, snapshot or Git revision set, retrieval time, UTC window, report filters, field or record IDs, value, unit and calculation. Label each fact as observed, calculated, triggered by a rule, forecast or test result. Pass only the needed facts to the LLM.
5. **Check the answer.** Require the LLM to reference approved facts and comparison types. Let DevPulse insert the numbers, dates, identifiers and links. Verify that citations match the claim, scope and direction of change. Reject unsupported causes or recommendations presented as facts. If the model is unavailable or the answer fails validation, show the verified facts and citations directly.
6. **Preserve the evidence.** Keep an in-memory copy of the cited values for the session. When the live repository changes, mark older answers with their original timestamp. Offer a fresh calculation instead of silently replacing cited records.

## Report boundaries

| Question | Evidence to retrieve | Limit to show |
| --- | --- | --- |
| What changed in reviews or delivery? | Sample Overview, Code reviews and Deployments, including PR and deployment IDs | Windows of 7, 14, 30 or 90 complete UTC days. Count reviews by first review and deployments by attempt. |
| Which files changed most? | Live Git totals, file rankings and available file history | Committed changes only. Today can be partial. The top 20 files and latest 25 commits are limited lists. |
| Why did this alert fire? | Recorded Insights evidence via `/api/alerts?id=…`, including the triggering values, rule and contributing commits | Explain the recorded rule and baseline. A threshold crossing alone cannot establish a defect or its cause. |
| Was this unusual? Which files may change? | Synthetic ML report for one repository, including Isolation Forest cases, classifier rankings and test metrics | Separate test cases, probabilities and actual activity. Distinguish ranking precision from overall accuracy. |
| Can I forecast my live repository? | `/api/ml/coverage` for the last 180 completed UTC days | Coverage is a preliminary readiness check. Current forecasts apply only to the synthetic snapshot. |

If the user asks for **live deployment failures**, say that local Git lacks deployment records. Offer to show the sample report only if the user chooses it. Keep missing data distinct from zero. When the prior value is zero, show the absolute change and omit percentage growth.

## Privacy and operational safeguards

- Prefer local inference. No provider is selected. External services, downloads and training each require explicit approval. Keep questions and evidence out of persistent logs by default.
- Use fixed read-only report readers. The current [live evaluation path](../devpulse/live.py) can record new alerts during a refresh. Read existing snapshots and saved evidence without invoking that refresh or changing alert state. If no snapshot exists, explain how to refresh the dashboard.
- Treat commit subjects, PR titles and file names as untrusted data. Send only necessary structured facts and opaque IDs to the model. Resolve display names locally and escape displayed text. Exclude raw code, diffs, credentials and absolute paths. Give the model no shell, SQL, filesystem or network access.
- If reports disagree on scope or freshness, withhold the comparison and identify the mismatch. An unavailable model report must leave other reports usable.

## Proposed stages and acceptance checks

Each stage needs approval before work starts. No stage includes training.

| Stage | Deliverable | Check before completion |
| --- | --- | --- |
| 7.1 | Local report retrieval, calculations and citations, without an LLM | Reproduce both examples from matching snapshots. Test zero and missing values, source isolation, partial days and unchanged alert history. |
| 7.2 | An approved inference adapter and answer validation | Test paraphrases, invented citations, reversed comparisons, malicious titles, unsupported causes and offline fallback. Every displayed numerical claim must resolve to verified evidence. |
| 7.3 | Dashboard panel, follow-ups and evidence navigation | Verify each citation opens the correct evidence. Test scope changes, stale answers, keyboard navigation and mobile layout. Recheck the existing dashboard. |
