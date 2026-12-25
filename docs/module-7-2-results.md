# Module 7.2 · Synthetic pilot results

The pilot ran locally on the RTX 4050 Laptop GPU with Qwen3-4B-Instruct-2507 Q4_K_M and llama.cpp b13710. It used the existing synthetic ML reports, a generated sample ending December 22, 2026 and fictional Git, coverage and alert records. No live Git records went to the model. All runs used the same pretrained weights. Only routing rules, prompts and evidence selection changed.

## What was evaluated

The [benchmark](../devpulse/pilot.py) defines 30 questions across ten report and source combinations. Each question has an expected topic and operation. An answer counts as correct when both match. Validation rereads the report, checks its snapshot, compares the cited entries with the fresh facts and verifies the IDs appear in the sentence. Templates supply numbers and phrasing. A correct citation alone does not guarantee the operation addresses the question.

| Pass on the same 30 questions | Correct reports | Correct operations | Answers with verified citations |
| --- | ---: | ---: | ---: |
| Fixed simulation, baseline | 19 | 19 | 19 |
| First Qwen integration | 29 | 23 | 23 |
| Added aggregate measurements and clearer option descriptions | 29 | 29 | 29 |
| Added Git check-in synonyms | 30 | 30 | 30 |
| Final regression run | 30 | 30 | 30 |

**Independent check.** Ten additional paraphrases were written after the main development pass. The first run reached the correct report for all ten and chose the intended operation for **9 of 10**. A tree ensemble question returned the Ridge forecast. Restricting that phrase to the Random Forest operation corrected the case, and all ten passed on reuse. Treat the second score as a regression check. The small synthetic sample cannot establish accuracy on real developer questions.

**Model-only routing.** With keyword shortcuts bypassed, Qwen chose the intended topic on 28 of the 30 main prompts. In the full pipeline, 68 of 68 citations matched the source reports in the last run. The 12 safeguard cases passed, including rejection of conflicting sources, incorrect snapshots and missing PRs. The model selected allowed operations only. No unsupported blame or fabricated citation reached the answer text.

## Performance on the last run

| Measurement | Result |
| --- | ---: |
| First installation startup, including checks and extraction | 74.31 s |
| Final startup, including integrity checks | 10.68 s |
| Median warm response | 258.4 ms |
| 95th percentile warm response | 516.9 ms |
| Peak increase in system GPU memory | 3,006 MiB |
| Lowest available system RAM | 3,698 MiB |

The warm sample covers the 30 main questions, including report lookup, model calls, validation and fallback. The latency statistics exclude model-only routing, the extra paraphrases and safety checks. The hardware figures are approximate system readings during the run. Across 64 sampled TCP rows for the inference process, all observed endpoints were local. Sampling cannot establish complete network isolation. The runtime required a temporary access key and rejected an unauthenticated request.

## Verification and reproduction

- 109 automated tests passed in 19.274 seconds. These tests use fixtures and simulated inference. They are separate from the real Qwen evaluation.
- The local HTTP check returned the cited review comparison (130 to 352 minutes) and a Random Forest estimate of about 124 commits. It rejected a request for live data with HTTP 400.
- See [VS Code tasks and PowerShell example](assistant-api.md). The [original planning targets](module-7-2-plan.md) predate implementation. Raw case results are retained locally under `data/llm` and excluded from Git.
- The four benchmark filenames end in `1798207430697303200`, `1798207498469630200`, `1798207575005263400` and `1798207637314573600`, respectively, before the JSON extension. The extra ten prompts were evaluated only in the last two passes.
