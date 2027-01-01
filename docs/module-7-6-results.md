# Module 7.6 evaluation

DevPulse retrieved the expected metric or requested clarification on 30 of 30 scripted questions. In a separate test, the existing local Qwen model selected a fully valid outline in 18 of 24 trials. Keep the verification step enabled. It caught six plans that would have emphasized the wrong counts.

## GitHub report retrieval and citations

The test imports fictional events for two repositories into temporary SQLite storage. The snapshot is fixed at noon UTC on 22 December 2026. Retrieval uses the same GitHub session, filters and report calculations as the dashboard. The expected results are hand-labelled in [the evaluation script](../devpulse/eval_briefing.py).

| Check | Result |
| --- | ---: |
| First evidence item matched the expected metric for answerable questions | 20/20 |
| Requested clarification or reported unavailable evidence when expected | 10/10 |
| Both date windows matched | 30/30 |
| Answer evidence IDs matched the citations used | 30/30 |
| Cited previous and current values and differences matched the fixture | 115/115 |

The weekly example compared 15–21 December with 8–14 December. Personal commits fell from 10 to 8. The ordinary seven-day view included the partial 22 December and compared 16–22 December with 9–15 December, giving 9 to 8. This distinction catches errors at the edges of the reporting period.

Of 20 answers, 15 used a verified model outline, four used the calculated fallback and one repository ranking ran directly in Python. The four fallbacks covered reviews submitted, first review time, issue resolution time and failed deployments. The other ten requests produced no metrics. The retrieval-only run produced the same evidence scores.

## Local Qwen evaluation

The model was `Qwen3-4B-Instruct-2507-Q4_K_M.gguf` with temperature 0, seed 42 and a constrained JSON response. No model was trained. Eight fictional sets of four activity counts were each tested with an open summary and two specified focus metrics. The cases include ties, zeros, increases and declines.

| Model decision before fallback | Result | Rate |
| --- | ---: | ---: |
| Selected the requested metric or the largest absolute change | 21/24 | 87.5% |
| Identified the direction of its chosen metric | 24/24 | 100% |
| Selected the largest other absolute change given its choice | 20/24 | 83.3% |
| Passed all three checks together | 18/24 | 75% |

Three trials had a wrong lead and four had a wrong secondary choice. One trial failed both checks. For example, the model emphasized a rise of four reviews over a drop of six issues. Equal absolute changes are accepted. Warm decision time including local validation was 576 ms at the median and 627 ms at the 95th percentile. Startup, sync and browser rendering are excluded.

These are small development fixtures. A routing error for “Which days were active?” was corrected using this set. The scores measure structured report retrieval and model choices. They do not measure free-form writing quality, general question answering, or performance on private repositories. Repeated citations across answers count separately. Python writes the final claims, so the evidence scores include its safeguards.

## Reproduce locally

Run the following from the project root in PowerShell. The first two commands work without the model.

```powershell
.\.venv\Scripts\python.exe -B -m unittest tests.test_briefing -v
.\.venv\Scripts\python.exe -B -m devpulse.eval_briefing
```

For the local model run, stop any DevPulse tasks using Qwen first. In VS Code select **Terminal → Run Task → DevPulse: Evaluate GitHub RAG and local Qwen**, or run the following command with the existing project runtime and weights.

```powershell
.\.venv\Scripts\python.exe -B -u -m devpulse.eval_briefing --qwen
```

The two modes replace their respective local results in `data/eval-76-rag.json` and `data/eval-76-qwen.json`. The files are Git-ignored. They include the summary, per-question grades and, when enabled, model choices and timings. Restart the GitHub task after evaluation.

The complete suite passed 155 tests. Browser checks on the offline GitHub demo covered both answer lengths, a weekly comparison across a year boundary, the evidence dialog and chat reset. A separate Markdown check matched all 15 references in a weekly sample to their evidence rows.
