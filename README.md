# usage-parity

[Português do Brasil](README.pt-BR.md) · [Cases and sources](CASES.md) · [Contributing](CONTRIBUTING.md)

A dashboard reports **171 output tokens** for a JSON response and **174** for the same response streamed. The first event said 3. The last said 171, including those first three. Did your adapter add them?

Replay 14 synthetic pairs through the code that feeds your metrics. Check both paths against explicit expected counts. If both paths double-count the same cache read, the test still fails.

**Python 3.10+ · standard library · offline**. The optional example uses Node.js 22+. No provider account, logs or API key needed.

## See the bug in one command

From a checkout, run this deliberately broken example. It exits with status 1.

```sh
python -B usage_parity.py cases --case messages.carry | node example.mjs --sum-snapshots | python -B usage_parity.py check --case messages.carry
```

```text
FAIL messages.carry output expected=171 stream=174
FAIL messages.carry total expected=188 stream=191
```

Run the corrected adapter across the three default APIs, including cache write lifetimes.

```sh
python -B usage_parity.py cases | node example.mjs | python -B usage_parity.py check --level ttl
```

```text
PASS 14 pairs (28 paths), level=ttl
```

## Check Gemini separately

A response with 4 prompt tokens, 3 candidate tokens and 2 thoughts should total 9. Can your metrics still recover that total when the last update omits the prompt? Run these three [Gemini cases](CASES.md#gemini) explicitly. The default set stays at 14 pairs.

```sh
python -B usage_parity.py cases --api gemini | node example.mjs | python -B usage_parity.py check --api gemini --level ttl
```

Expect `PASS 3 pairs (6 paths), level=ttl`. For just the partial update case, use `--case gemini.partial` on both ends. The suite counts thoughts as output and tool prompts as input. With `--missing-read null`, report a null read for `gemini.partial` and zero for `gemini.thoughts`.

## Try your code

1. Pick an API. Run `python -B usage_parity.py cases --api messages`. Other choices are `chat`, `responses` and `gemini`. Each JSON line has an `id`, an `api`, a parsed `body` and an `sse` string. Encode the string as UTF-8 if your reader expects bytes.
2. In a copy of [example.mjs](example.mjs), replace `readBody` and `readStream` with your two measurement paths. Or write a JSON Lines filter in your own language. Reset state between calls. Report the numbers your application actually records, including its total.
3. Pipe the results into `python -B usage_parity.py check --api messages`, or save them and run `python -B usage_parity.py check results.jsonl --api messages`. Use the same selection on both ends.

One result line for the single-case example looks like this.

```json
{"id":"messages.carry","json":{"input":17,"output":171,"total":188,"read":0,"write":0},"stream":{"input":17,"output":171,"total":188,"read":0,"write":0}}
```

| Level | Required on each side |
|---|---|
| `--level totals` | `input` including the entire prompt, `output` including any reasoning, and `total` |
| `--level cache` (default) | Totals plus `read` and `write`, both already counted inside normalized input |
| `--level ttl` | Cache plus `by_ttl`. Return the two counts by lifetime, or `null` when absent. See [the wire examples](CASES.md). |

Counters are nonnegative integers up to 2⁵³ − 1. Record order is free. Each selected ID must occur once. Both sides must be objects. A missing selected counter is a mismatch, even if the expected count is zero. Recognized extra counters are type-checked but only compared at the selected level. Unknown fields, duplicate keys and lines over 16,384 bytes (including the newline) are invalid. Use UTF-8 without a BOM.

Exit status **0** means all selected counters matched. **1** means a mismatch or missing pair. **2** means malformed results, unreadable file or command usage error. A wrong total with matching inputs and outputs often means a cache or reasoning count got added twice.

## Does your adapter only handle JSON?

Keep the default `cases` command and read just `body`. Use `check --path json` and return only `id` and `json`. For streaming-only code, use `check --path stream` and return only `id` and `stream`. The checker rejects extra paths and labels the narrower coverage. The default still requires both.

If your metrics distinguish “unreported” from a measured zero, add `--missing-read null` at level `cache` or `ttl`. The `read` key is still required. Return `null` for `chat.plain`, `messages.carry` and `messages.unsplit`. Return 0 for `chat.zero-cache`. This option changes only the cache-read field.

For example, save the following three lines as `chat.jsonl` and run `python -B usage_parity.py check chat.jsonl --api chat --path json --missing-read null`. Changing the first null to zero should fail.

```jsonl
{"id":"chat.plain","json":{"input":23,"output":5,"total":28,"read":null,"write":0}}
{"id":"chat.cached","json":{"input":12288,"output":27,"total":12315,"read":8192,"write":0}}
{"id":"chat.zero-cache","json":{"input":19,"output":2,"total":21,"read":0,"write":0}}
```

## Scope

These minimal bodies and event streams exercise usage extraction and aggregation. They omit unrelated fields and are unsuitable for strict validation of full SDK responses. Token values are synthetic, independent of the short sample text. No model pricing, live requests, session-log parsing or customer traces. The checker reads results and never executes the adapter.

For byte-boundary bugs, feed the exported SSE string to [sse-shatter](https://github.com/EwertonLealBR/sse-shatter) in your own test. For a usage mismatch that happens with the entire string intact, keep the same case here.

Run `python -B -m unittest discover -v` to test the suite. Two example tests skip if Node is missing. [MIT license](LICENSE).
