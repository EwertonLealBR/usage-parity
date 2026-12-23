# Reading the cases

Each case is a minimal JSON body and an SSE string representing the same usage. The numbers below are the target counters for **both** paths. A missing cache count means zero in these synthetic cases. Do not infer that every provider reports all usage on an interrupted stream.

| Case | Input | Output | Total | Read | Write | What to watch |
|---|---:|---:|---:|---:|---:|---|
| chat.plain | 23 | 5 | 28 | 0 | 0 | Usage follows the stop event |
| chat.cached | 12288 | 27 | 12315 | 8192 | 0 | 17 reasoning tokens are already in the output |
| chat.zero-cache | 19 | 2 | 21 | 0 | 0 | An explicit zero is valid |
| responses.cached | 12288 | 27 | 12315 | 8192 | 0 | Same observation as chat.cached |
| responses.mixed | 16384 | 18 | 16402 | 4096 | 8192 | 32 writes at 30m, 8160 at 12h |
| responses.short | 8200 | 4 | 8204 | 0 | 8192 | All writes at 30m |
| responses.long | 8200 | 4 | 8204 | 0 | 8192 | All writes at 12h |
| responses.unsplit | 8200 | 4 | 8204 | 0 | 8192 | Write count known, lifetime omitted |
| responses.incomplete | 41 | 8 | 49 | 0 | 0 | A terminal incomplete response still reports usage here |
| messages.carry | 17 | 171 | 188 | 0 | 0 | Start says 3, final says 171 |
| messages.cached | 12288 | 27 | 12315 | 8192 | 0 | 4096 ordinary input plus 8192 reads |
| messages.mixed | 16384 | 18 | 16402 | 4096 | 8192 | 32 writes at 5m, 8160 at 1h |
| messages.refresh | 4136 | 23 | 4159 | 4096 | 0 | Ordinary input changes from 34 to 40 |
| messages.unsplit | 8200 | 4 | 8204 | 0 | 8192 | Last event carries only output usage |

## Gemini

| Case | Input | Output | Total | Read | Write | What to watch |
|---|---:|---:|---:|---:|---:|---|
| gemini.thoughts | 4 | 5 | 9 | 0 | 0 | 3 candidate tokens plus 2 thoughts, explicit zero reads |
| gemini.tools | 8197 | 7 | 8204 | 4096 | 0 | 8192 prompt tokens already include cache reads. Add 5 tool input tokens once |
| gemini.partial | 4 | 5 | 9 | 0 | 0 | First total is 5. Two identical updates omit the prompt and total |

[GenerateContent usage metadata](https://ai.google.dev/api/generate-content#UsageMetadata) separates tool input and thoughts. For this suite, add tool input to the prompt and thoughts to candidate output. A gateway that exposes only candidate tokens as completions needs a separate thought count to reproduce this normalized output. Read the reported total independently when present. The examples have no write breakdown (`by_ttl` is null).

The partial sequence is a synthetic adapter stress test inspired by [Free Model Aggregator #13](https://github.com/AryanPatelx/free-model-aggregator/issues/13). It makes no claim about the order of live provider events. Keep fields omitted by later snapshots. When a component changes without a fresh total, recompute from the four components. With `--missing-read null`, only `gemini.partial` in this group requires `read: null`.

## What each API actually reports

**Chat Completions.** These examples assume [include_usage](https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create/). The final usage chunk has empty choices. Don't return at the first finish reason. The cached portion is inside the prompt count. [Reasoning tokens](https://developers.openai.com/api/docs/guides/reasoning) already contribute to output.

**Responses.** The [terminal event](https://developers.openai.com/api/reference/resources/responses/streaming-events) contains the response object. With [cache write details](https://developers.openai.com/api/docs/guides/prompt-caching), subtract reads and writes from input only if you need the ordinary, uncached portion. For `responses.mixed` that is 16,384 − 4,096 − 8,192 = 4,096. The normalized `input` is still 16,384. The `by_ttl` value is `{"30m":32,"12h":8160}`.

**Anthropic Messages.** [Prompt caching](https://platform.claude.com/docs/en/build-with-claude/prompt-caching) separates ordinary input, reads and creation. Add these once for normalized input. [Streaming](https://platform.claude.com/docs/en/build-with-claude/streaming) reports cumulative counts. Update each field that arrives and preserve earlier values for omitted fields. The `by_ttl` value in `messages.mixed` is `{"5m":32,"1h":8160}`.

If no breakdown appears, use `"by_ttl":null`, including in the two `unsplit` cases. A short-only or long-only breakdown includes an explicit zero for the other lifetime. The checker never picks a single expiration policy for an application.

## Why these tests exist

[OpenLLMetry #4868](https://github.com/traceloop/openllmetry/issues/4868) documents the 3 + 171 discrepancy. [OpenCode Cache Manager #75](https://github.com/noppu-labs/opencode-cache-manager/issues/75) illustrates how a correct aggregate can hide a missing lifetime split. The inputs here are synthetic. These links provide context and imply no affiliation or adoption.
