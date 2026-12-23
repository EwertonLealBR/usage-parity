"""Synthetic usage fragments. Expected counters are hand-written, never parsed from inputs."""
from __future__ import annotations

import json
from dataclasses import dataclass


@dataclass(frozen=True)
class Expected:
    input: int
    output: int
    total: int
    read: int
    write: int
    by_ttl: dict[str, int] | None = None


@dataclass(frozen=True)
class Pair:
    id: str
    body: dict
    events: tuple[dict, ...]
    expected: Expected

    @property
    def api(self):
        return self.id.split(".")[0]

    def export(self):
        lines = []
        for event in self.events:
            if self.api in ("responses", "messages"):
                lines.append("event: " + event["type"])
            data = json.dumps(event, ensure_ascii=False, separators=(",", ":"))
            lines.extend(("data: " + data, ""))
        if self.api == "chat":
            lines.extend(("data: [DONE]", ""))
        return {"id": self.id, "api": self.api, "body": self.body, "sse": "\n".join(lines) + "\n"}


def chat(name, usage, expected):
    base = {"id": "chatcmpl_demo", "model": "demo", "created": 1700000000}
    body = {
        **base, "object": "chat.completion", "usage": usage,
        "choices": [{"index": 0, "message": {"role": "assistant", "content": "Olá"},
                     "finish_reason": "stop"}],
    }

    def chunk(delta, finish=None):
        return {**base, "object": "chat.completion.chunk", "usage": None,
                "choices": [{"index": 0, "delta": delta, "finish_reason": finish}]}

    return Pair("chat." + name, body, (
        chunk({"role": "assistant", "content": ""}),
        chunk({"content": "Olá"}),
        chunk({}, "stop"),
        {**base, "object": "chat.completion.chunk", "choices": [], "usage": usage},
    ), expected)


def responses(name, usage, expected, status="completed"):
    base = {"object": "response", "id": "resp_demo", "model": "demo", "output": []}
    body = {**base, "usage": usage, "status": status}
    if status == "incomplete":
        body["incomplete_details"] = {"reason": "max_output_tokens"}
    return Pair("responses." + name, body, (
        {"type": "response.created", "sequence_number": 0,
         "response": {**base, "status": "in_progress", "usage": None}},
        {"type": "response." + status, "sequence_number": 1, "response": body},
    ), expected)


def messages(name, usage, start, delta, expected):
    base = {"id": "msg_demo", "type": "message", "model": "demo",
            "role": "assistant", "stop_sequence": None}
    body = {**base, "content": [{"type": "text", "text": "Olá"}],
            "stop_reason": "end_turn", "usage": usage}
    return Pair("messages." + name, body, (
        {"type": "message_start", "message": {
            **base, "content": [], "stop_reason": None, "usage": start}},
        {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}},
        {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "Olá"}},
        {"type": "content_block_stop", "index": 0},
        {"type": "message_delta", "delta": {"stop_reason": "end_turn", "stop_sequence": None},
         "usage": delta},
        {"type": "message_stop"},
    ), expected)


def gemini_pairs():
    """Opt-in GenerateContent usage. The partial snapshots simulate an adapter boundary."""
    thoughts = {"usageMetadata": {
        "promptTokenCount": 4, "cachedContentTokenCount": 0, "candidatesTokenCount": 3,
        "thoughtsTokenCount": 2, "totalTokenCount": 9,
    }}
    yield Pair("gemini.thoughts", thoughts, (thoughts,), Expected(4, 5, 9, 0, 0))
    tools = {"usageMetadata": {
        "promptTokenCount": 8192, "cachedContentTokenCount": 4096, "toolUsePromptTokenCount": 5,
        "candidatesTokenCount": 4, "thoughtsTokenCount": 3, "totalTokenCount": 8204,
    }}
    yield Pair("gemini.tools", tools, (tools,), Expected(8197, 7, 8204, 4096, 0))
    final = {"usageMetadata": {"promptTokenCount": 4, "candidatesTokenCount": 3,
                               "thoughtsTokenCount": 2, "totalTokenCount": 9}}
    first = {"usageMetadata": {"promptTokenCount": 4, "candidatesTokenCount": 1, "totalTokenCount": 5}}
    update = {"usageMetadata": {"candidatesTokenCount": 3, "thoughtsTokenCount": 2}}
    yield Pair("gemini.partial", final, (first, update, update), Expected(4, 5, 9, 0, 0))


def pairs():
    # No server, prices or tokenizer. These are usage observations, not transcripts.
    yield chat("plain", {"prompt_tokens": 23, "completion_tokens": 5, "total_tokens": 28},
               Expected(23, 5, 28, 0, 0))
    yield chat("cached", {
        "prompt_tokens": 12288, "completion_tokens": 27, "total_tokens": 12315,
        "prompt_tokens_details": {"cached_tokens": 8192},
        "completion_tokens_details": {"reasoning_tokens": 17},
    }, Expected(12288, 27, 12315, 8192, 0))
    yield chat("zero-cache", {
        "prompt_tokens": 19, "completion_tokens": 2, "total_tokens": 21,
        "prompt_tokens_details": {"cached_tokens": 0},
    }, Expected(19, 2, 21, 0, 0))

    yield responses("cached", {
        "input_tokens": 12288, "output_tokens": 27, "total_tokens": 12315,
        "input_tokens_details": {"cached_tokens": 8192},
        "output_tokens_details": {"reasoning_tokens": 17},
    }, Expected(12288, 27, 12315, 8192, 0))
    yield responses("mixed", {
        "input_tokens": 16384, "output_tokens": 18, "total_tokens": 16402,
        "input_tokens_details": {
            "cached_tokens": 4096, "cache_write_tokens": 8192,
            "cache_write_tokens_details": {"ttl_30m_tokens": 32, "ttl_12h_tokens": 8160}},
        "output_tokens_details": {"reasoning_tokens": 8},
    }, Expected(16384, 18, 16402, 4096, 8192, {"30m": 32, "12h": 8160}))
    yield responses("short", {
        "input_tokens": 8200, "output_tokens": 4, "total_tokens": 8204,
        "input_tokens_details": {
            "cached_tokens": 0, "cache_write_tokens": 8192,
            "cache_write_tokens_details": {"ttl_30m_tokens": 8192, "ttl_12h_tokens": 0}},
    }, Expected(8200, 4, 8204, 0, 8192, {"30m": 8192, "12h": 0}))
    yield responses("long", {
        "input_tokens": 8200, "output_tokens": 4, "total_tokens": 8204,
        "input_tokens_details": {
            "cached_tokens": 0, "cache_write_tokens": 8192,
            "cache_write_tokens_details": {"ttl_30m_tokens": 0, "ttl_12h_tokens": 8192}},
    }, Expected(8200, 4, 8204, 0, 8192, {"30m": 0, "12h": 8192}))
    yield responses("unsplit", {
        "input_tokens": 8200, "output_tokens": 4, "total_tokens": 8204,
        "input_tokens_details": {"cached_tokens": 0, "cache_write_tokens": 8192},
    }, Expected(8200, 4, 8204, 0, 8192))
    yield responses("incomplete", {
        "input_tokens": 41, "output_tokens": 8, "total_tokens": 49,
        "input_tokens_details": {"cached_tokens": 0},
        "output_tokens_details": {"reasoning_tokens": 8},
    }, Expected(41, 8, 49, 0, 0), status="incomplete")

    yield messages("carry", {"input_tokens": 17, "output_tokens": 171},
                   {"input_tokens": 17, "output_tokens": 3}, {"output_tokens": 171},
                   Expected(17, 171, 188, 0, 0))
    yield messages("cached", {
        "input_tokens": 4096, "output_tokens": 27, "cache_read_input_tokens": 8192,
        "cache_creation_input_tokens": 0,
    }, {
        "input_tokens": 4096, "output_tokens": 1, "cache_read_input_tokens": 8192,
        "cache_creation_input_tokens": 0,
    }, {"output_tokens": 27}, Expected(12288, 27, 12315, 8192, 0))
    split = {"ephemeral_5m_input_tokens": 32, "ephemeral_1h_input_tokens": 8160}
    yield messages("mixed", {
        "input_tokens": 4096, "output_tokens": 18, "cache_read_input_tokens": 4096,
        "cache_creation_input_tokens": 8192, "cache_creation": split,
    }, {
        "input_tokens": 4096, "output_tokens": 2, "cache_read_input_tokens": 4096,
        "cache_creation_input_tokens": 8192, "cache_creation": split,
    }, {"output_tokens": 18}, Expected(16384, 18, 16402, 4096, 8192, {"5m": 32, "1h": 8160}))
    yield messages("refresh", {
        "input_tokens": 40, "output_tokens": 23, "cache_read_input_tokens": 4096,
        "cache_creation_input_tokens": 0,
    }, {
        "input_tokens": 34, "output_tokens": 1, "cache_read_input_tokens": 4096,
        "cache_creation_input_tokens": 0,
    }, {"input_tokens": 40, "output_tokens": 23, "cache_read_input_tokens": 4096,
        "cache_creation_input_tokens": 0}, Expected(4136, 23, 4159, 4096, 0))
    yield messages("unsplit", {
        "input_tokens": 8, "output_tokens": 4, "cache_creation_input_tokens": 8192,
    }, {"input_tokens": 8, "output_tokens": 1, "cache_creation_input_tokens": 8192},
       {"output_tokens": 4}, Expected(8200, 4, 8204, 0, 8192))
