# Ask DevPulse · Modules 7.2 and 7.3

The dashboard uses the [Module 7.1 evidence packets](evidence-api.md). Qwen can select a supported answer from the available choices. Python checks the evidence again and supplies the values and citations. An ambiguous question can prompt a topic choice. If an answer cannot be validated, DevPulse can show verified facts instead. See the [synthetic evaluation results](module-7-2-results.md) for measured performance and limitations.

## Running it in VS Code

Open the project folder. Pick one mode at a time to avoid competing for GPU memory.

| Mode | VS Code action | Behavior |
| --- | --- | --- |
| Simulation | Press **Ctrl+Shift+B** for the development server on port 8767 | Fixed choices exercise retrieval and rendering without an LLM. The other regular dashboard tasks also use simulation. |
| Local Qwen | **Terminal → Run Task → DevPulse: Run local Qwen (synthetic only)** | Opt-in server on port 8769. Wait for the ready message. The question endpoint accepts only `sample` and `ml`. Stop with Ctrl+C. |
| Synthetic benchmark | **Terminal → Run Task → DevPulse: Benchmark local Qwen (synthetic only)** | Loads the same model, uses fictional data for every report type, writes test results under `data/llm`, then shuts down. |

The two local tasks require the approved artifacts on this computer. No application task downloads files. The default server stays in simulation even if the weights are present. A separate checkout needs its own approved local artifacts.

### Check the chat live

1. Start the local Qwen task above or run `.\.venv\Scripts\python.exe -u -m devpulse.pilot serve` from the workspace terminal. The file checks and startup can take over a minute. Wait for the chat link before opening the page. If the server is already running, use the link it prints.
2. Open [Ask DevPulse](http://127.0.0.1:8769/?view=chat) and look for **Qwen3 4B · Local**. [Simulation](http://127.0.0.1:8767/?view=chat) displays **Simulation · No model**. The server terminal shows requests and the answer shows elapsed time.
3. With **Engineering reports**, **core-api** and **Last 7 days**, select **How did first review time change?** On the December 22 sample, the median rose from 130 to 352 minutes. Open E2 to check December 9–15 and follow the source link to inspect the report JSON.
4. Type **How many took over 4 hours?** and press Enter. The same sample shows 21 of 36 PRs, compared with 13 of 39 previously. Try **Which PRs set the median?** for the two middle observations.
5. Select **ML reports** and ask **Which files are likely to change?** The saved ML results use their own dates. No training runs when you ask a question.

**New chat**, a page reload or changing filters clears the conversation. Use the small close button beside the follow-up topic to keep the transcript and drop its context. Follow-ups can reuse the topic and snapshot. The model does not receive a conversation history. Use explicit names and numeric thresholds for best results.

The dashboard reads `GET /api/chat/status` and sends `POST /api/chat` with a question, string filters and optional context containing only `topic` and `snapshot`. Chat accepts only `sample` and `ml` in every mode. A stale snapshot returns HTTP 409. Refresh the reports and ask again. The Live Git page remains separate from chat.

### PowerShell example for the question API

Use 8767 for simulation or 8769 for an explicitly started Qwen pilot. Keep private details out of questions.

```powershell
$base = 'http://127.0.0.1:8767'
$body = @{
    question = 'Why were first reviews slower?'
    filters = @{source='sample'; repo='core-api'; days='7'}
} | ConvertTo-Json
$reply = Invoke-RestMethod "$base/api/ask" -Method Post -ContentType 'application/json' -Body $body
$reply | Select-Object mode, status, answer, notes
$reply.scope
$reply.citations | Select-Object id, field, value, unit
```

The request accepts only `question` and `filters`. Use a single line of up to 256 characters. Supply the source and repository explicitly. The [filter table](evidence-api.md#request-options) explains periods, PR numbers, thresholds and forecast metrics. Use `question` in place of `terms`. You may supply a supported `topic` to disambiguate. The adapter never accepts provider configuration, URLs or model replies from HTTP clients.

## Interpreting the response

- `answered` includes one validated operation, a sentence, citation IDs, the original cited facts, scope and snapshot. The citation report URL is relative to the same DevPulse server. IDs belong to a single response.
- `clarify` asks for a specific report. Ambiguous or unsupported sources never trigger an automatic switch.
- `evidence` returns verified facts without an answer if the model times out, is busy, produces an invalid selection or the requested calculation is unavailable. An unverified or changed packet produces an error instead.
- HTTP 400 indicates invalid or conflicting inputs, 403 a foreign origin, 404 a missing record, 409 a changed snapshot and 503 unavailable evidence.

### What the model decides

First the server tries the keyword router. When a question has no match, the model can choose one topic permitted by the selected source or ask for clarification. The server then retrieves the evidence and builds a set of allowed operations. The model selects a report operation or abstains. DevPulse checks that choice, rereads the original packet and supplies the final numbers, phrasing, caveats and citations from local templates. This limits answers to supported comparisons and rankings. A valid operation may still miss the user's intent. Check the scope, notes and citations.

The simulator uses a small fixed paraphrase map and selects the first eligible operation. Its test pass rate measures application behavior only. Model benchmarks include the deterministic keyword and validation stages. They measure the combined pipeline on a small fixture set.

## Privacy and runtime

- The [pinned launcher](../devpulse/local_llm.py) checks SHA-256 for the model and both archives. It extracts the server executable and DLLs into the ignored project directory and verifies their contents on reuse. Missing or modified files stop startup. The runtime uses a temporary access key, loopback, offline mode, one 4,096-token slot and a 15-second inference budget. No training or hosted inference is configured.
- The question endpoint uses POST. The provider receives the redacted question, source label, permitted choices and, for answer selection, relevant numeric scalars and dates. Report links, paths, authors, commit subjects and nested records stay on the DevPulse side. Redaction is best effort. Do not submit credentials. The local server's access logs show the endpoint and status. The adapter has no persistent chat history.
- Benchmark results contain case numbers, expected and selected operations, status, resource samples and timings. GPU figures are system-wide and other applications can affect them. TCP sampling is a spot check for the runtime process during evaluation. It cannot rule out all network activity.
- Approved artifacts are the [Unsloth Q4_K_M conversion](https://huggingface.co/unsloth/Qwen3-4B-Instruct-2507-GGUF/blob/a06e946bb6b655725eafa393f4a9745d460374c9/Qwen3-4B-Instruct-2507-Q4_K_M.gguf) of [Qwen3-4B-Instruct-2507](https://huggingface.co/Qwen/Qwen3-4B-Instruct-2507) and [llama.cpp b13710](https://github.com/ggml-org/llama.cpp/releases/tag/b13710) for Windows x64 CUDA 12.4. They stay under `data/llm` outside Git.

### Verification without a model

```powershell
.\.venv\Scripts\python.exe -m unittest tests.test_assistant tests.test_local_llm -v
.\.venv\Scripts\python.exe -m unittest discover -v
```
