// Example for the synthetic cases only. Replace readBody and readStream
// with the entry points that feed your dashboard or telemetry exporter.
import { createInterface } from "node:readline";

const flags = process.argv.slice(2);
const sumSnapshots = flags[0] === "--sum-snapshots";
if (flags.length > 1 || (flags.length && !sumSnapshots)) {
  console.error("Usage: node example.mjs [--sum-snapshots]");
  process.exit(2);
}

function counters(api, usage) {
  if (api === "gemini") {
    const input = (usage.promptTokenCount ?? 0) + (usage.toolUsePromptTokenCount ?? 0);
    const output = (usage.candidatesTokenCount ?? 0) + (usage.thoughtsTokenCount ?? 0);
    return {
      input, output, total: usage.totalTokenCount ?? input + output,
      read: usage.cachedContentTokenCount ?? 0, write: 0, by_ttl: null,
    };
  }
  const { input_tokens, output_tokens } = usage;
  if (api === "messages") {
    const read = usage.cache_read_input_tokens ?? 0;
    const write = usage.cache_creation_input_tokens ?? 0;
    const input = input_tokens + read + write;
    const split = usage.cache_creation;
    const by_ttl = split ? {
      "5m": split.ephemeral_5m_input_tokens,
      "1h": split.ephemeral_1h_input_tokens,
    } : null;
    return { input, output: output_tokens, total: input + output_tokens, read, write, by_ttl };
  }
  const chat = api === "chat";
  const details = chat ? usage.prompt_tokens_details : usage.input_tokens_details;
  const split = details?.cache_write_tokens_details;
  return {
    input: chat ? usage.prompt_tokens : input_tokens,
    output: chat ? usage.completion_tokens : output_tokens,
    total: usage.total_tokens,
    read: details?.cached_tokens ?? 0,
    write: details?.cache_write_tokens ?? 0,
    by_ttl: split ? { "30m": split.ttl_30m_tokens, "12h": split.ttl_12h_tokens } : null,
  };
}

function readBody(api, body) {
  return counters(api, api === "gemini" ? body.usageMetadata : body.usage);
}

function readStream(api, sse) {
  // These fixtures have one data line per event. Use an SSE reader for live traffic.
  let usage;
  for (const line of sse.split("\n")) {
    if (!line.startsWith("data: ") || line === "data: [DONE]") continue;
    const event = JSON.parse(line.slice(6));
    if (api === "gemini" && event.usageMetadata) {
      const next = event.usageMetadata;
      const changed = ["promptTokenCount", "toolUsePromptTokenCount", "candidatesTokenCount", "thoughtsTokenCount"]
        .some(key => next[key] != null && next[key] !== usage?.[key]);
      usage = { ...usage, ...next };
      if (changed && next.totalTokenCount == null) delete usage.totalTokenCount;
    }
    if (api === "chat" && event.usage) usage = event.usage;
    if (api === "responses" && ["response.completed", "response.incomplete"].includes(event.type)) {
      usage = event.response.usage;
    }
    if (api === "messages" && event.type === "message_start") usage = event.message.usage;
    if (api === "messages" && event.type === "message_delta" && event.usage) {
      const previous = usage.output_tokens;
      usage = { ...usage, ...event.usage };
      // Intentionally wrong for the red test in the README.
      if (sumSnapshots) usage.output_tokens += previous;
    }
  }
  return counters(api, usage);
}

for await (const line of createInterface({ input: process.stdin, crlfDelay: Infinity })) {
  const { id, api, body, sse } = JSON.parse(line);
  console.log(JSON.stringify({ id, json: readBody(api, body), stream: readStream(api, sse) }));
}
