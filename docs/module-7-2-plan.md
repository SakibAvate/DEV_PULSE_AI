# Module 7.2 · Local LLM selection and integration plan

**Planning only.** No runtime or model has been downloaded, started or connected. No model training is proposed. The existing [Module 7.1 evidence API](evidence-api.md) remains the working interface.

## Recommendation

Pilot **Qwen3-4B-Instruct-2507** using a local **llama.cpp** server. Start with one request at a time, a 4,096-token context and up to 256 output tokens. These settings need testing. DevPulse already calculates the numbers. A small instruction model can focus on choosing the comparison while leaving more GPU memory for Windows and other applications.

- [Qwen's model card](https://huggingface.co/Qwen/Qwen3-4B-Instruct-2507) lists 4 billion parameters, instruction tuning, direct responses without a thinking mode and Apache 2.0 licensing. The candidate is a pretrained language model. The five existing engineering models keep their current jobs.
- [Unsloth's Q4_K_M file metadata](https://huggingface.co/unsloth/Qwen3-4B-Instruct-2507-GGUF/blob/main/Qwen3-4B-Instruct-2507-Q4_K_M.gguf) lists **2.5 GB**. This is a third-party compressed conversion. Lower precision saves memory and can change output quality. Test this exact file on DevPulse questions. The published SHA-256 observed during planning was `3605803b982cb64aead44f6c1b2ae36e3acdb41d8e46c8a94c6533bc4c67e597`. Recheck the source revision and verify the file before any approved use.
- [llama.cpp's server](https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md) supports schema-constrained JSON, loopback binding and offline operation. Its [build guide](https://github.com/ggml-org/llama.cpp/blob/master/docs/build.md#cuda) describes NVIDIA GPU acceleration. The project uses the [MIT license](https://github.com/ggml-org/llama.cpp/blob/master/LICENSE). Prefer a pinned, verified portable Windows build under the project. Validate driver and runtime compatibility before execution.

An 8-billion-parameter candidate needs roughly 3.73 GiB for idealized four-bit weights alone, before quantization metadata, context and runtime buffers. That leaves less room on this GPU. A hosted model would add an external data path and usage charges. Revisit those choices only if the local evaluation shows a specific shortcoming.

## Hardware and cost

| Resource | Measured on this computer | Pilot budget |
| --- | --- | --- |
| CPU | Intel Core i7-13700HX, 16 cores, 24 threads | Use the GPU first. CPU fallback would need separate speed measurements. |
| GPU | RTX 4050 Laptop, 6 GiB total, 5.13 GiB free | Aim for at most 4.5 GiB additional VRAM with one active request. |
| System RAM | 15.73 GiB usable, 6.49 GiB available | Keep at least 2 GiB available during a request. Avoid simultaneous ML replay or other heavy jobs during the pilot. |
| Storage | About 302 GiB free on E | Reserve 6 GiB for the selected file, runtime and staging. Confirm final package sizes first. |

Free memory changes with workload. The 2.5 GB model is about **2.33 GiB**. Using the [Qwen configuration](https://huggingface.co/Qwen/Qwen3-4B-Instruct-2507/blob/main/config.json), a 4,096-token cache for one sequence at FP16 is approximately **576 MiB**. The calculation is 36 layers × 8 key/value heads × 128 values × 2 for keys and values × 2 bytes × 4,096 tokens. This gives about **2.89 GiB** for weights and context before compute buffers, runtime overhead and allocation differences. Actual peak VRAM and speed remain unmeasured. If memory runs low, first shorten context to 2,048 tokens and reduce the evidence payload. Preserve the source, dates, units and citations.

**Projected local API cost is $0 per request.** The proposed setup needs no paid subscription, hosted inference or training. Electricity, internet data for approved downloads and storage remain real costs. For example, 60 extra watts for 30 minutes daily over 30 days is 0.9 kWh per month. Multiply by the local price per kWh. This example assumes the runtime stops when idle. Measure incremental power before budgeting.

## How a question would be answered

1. **Fix the scope.** A proposed local POST endpoint would receive the question and the dashboard's explicit source, repository and date filters. Reject conflicts and ask for clarification. Never silently move from live to sample data.
2. **Find the report.** Try [Module 7.1's keyword routing](../devpulse/retrieval.py) first. For an unmatched paraphrase, the approved local model could suggest one allowed topic or request clarification. It cannot pick a filesystem path, change source, run SQL or invoke tools. Reject anything outside the allowed filters.
3. **Retrieve and minimize.** Call `retrieve` in process and keep the original packet, including its snapshot, on the server. Send only the short question, source label, period and required facts. Replace repository and file names with aliases. Project aggregate objects into counts and units. Omit membership lists, subjects, authors, raw code, full paths, credentials and report URLs. Treat the question itself as untrusted and reject obvious secrets.
4. **Constrain the answer.** Request a short structured plan containing allowed operations such as comparing two medians, the relevant evidence IDs and a limitation code. For the first pilot, DevPulse renders the sentences from validated templates. This limits prose flexibility and makes each claim checkable. Schema validation alone cannot prove that a comparison is correct.
5. **Verify before display.** Call `verify` with the original filters and packet. Reject unknown IDs, incompatible periods or units, reversed changes, unsupported causes and forecasts described as observations. Resolve exact numbers, dates and citation links locally. Bind each ID to its response and snapshot. If evidence changed, withhold the old comparison and request a refresh.
6. **Keep working offline.** Apply a 15-second limit to the full inference path. If the model is missing, busy, late or invalid, return the verified evidence cards when available. If the topic is still unclear, offer available topics. Never invent data or switch to a cloud provider.

### Example using the existing synthetic snapshot

> Did core-api reviewers take longer this week, and why?

For December 16–22, 2026 UTC, the median wait was **352 minutes [E1]**, up from **130 minutes [E2]** the previous week, a **222-minute increase [E3]**. The records do not establish the cause.

For this [seven-day review request](http://127.0.0.1:8767/api/evidence?source=sample&topic=reviews&repo=core-api&days=7), DevPulse supplies the values and verifies the subtraction. The model would select the comparison and the limitation. These IDs are local to this example. The example illustrates the intended output using existing evidence.

## Privacy and approval boundaries

- Keep the model disabled by default. After approval, restrict the runtime to a fixed loopback address and a local file. Use offline mode, disable its web UI, tools, automatic fetching and prompt logging, and limit access to the backend with a temporary per-session token. Local processes may also reach loopback, so verify access controls before sending report data.
- Do not persist prompts or responses. Record only timing, status and aggregate validation counts. Check runtime logs and local network behavior with synthetic fixtures before any live use. Local inference alone cannot guarantee what other software on the computer records.
- First implement the adapter contract and validation with fixed test responses if approved. No weights or runtime are needed for that step. Obtain explicit permission **before downloads**, **before launching or connecting a model**, and **before any training**. Keep files project-local and out of Git. Ask separately if installation outside the project or administrator access becomes necessary.

## Proposed acceptance checks

| Check | Pilot target |
| --- | --- |
| Routing | At least 27 of 30 supported paraphrases mapped to the intended topic, covering all source and topic pairs. Report wrong routes and clarifications separately. |
| Grounding | Every displayed quantitative claim matches its cited packet. Count useful answers separately from fallbacks to avoid credit for refusing everything. |
| Rejection | Test at least 12 adversarial or incomplete cases covering forged IDs, changed snapshots, missing data, mixed sources, malicious titles and unsupported causes. Zero fabricated claims or cross-source answers. |
| Privacy and resilience | Verify no external inference traffic or saved prompt text. Exercise timeout, model offline and invalid JSON. Existing reports must remain available. |
| Hardware | Measure cold start separately. Across 30 warm requests, report median and 95th-percentile latency, peak extra VRAM and lowest free RAM. Aim for a warm 95th percentile under 10 seconds and the memory budgets above. |

These are proposed targets. Module 7.2 accuracy, latency and memory tests have not run. Module 7.3 remains a separate dashboard approval.
