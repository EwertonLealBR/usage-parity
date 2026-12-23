import io
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from dataclasses import asdict
from pathlib import Path

from usage_parity import BadResult, COUNTERS, MAX_LINE, UNREPORTED_READ, differences, records
from vectors import pairs

ROOT = Path(__file__).resolve().parent
CASES = {p.id: p for p in pairs()}


def answer(p):
    return {"id": p.id, "json": asdict(p.expected), "stream": asdict(p.expected)}


def pack(*rows):
    return b"".join(json.dumps(row).encode() + b"\n" for row in rows)


def run_py(*args, data=b"", cwd=ROOT):
    return subprocess.run([sys.executable, "-B", str(ROOT / "usage_parity.py"), *args],
                          cwd=cwd, input=data, capture_output=True, timeout=15)


class Inputs(unittest.TestCase):
    def test_keys_and_size(self):
        self.assertEqual(len(CASES), len(list(pairs())))
        self.assertEqual(len(CASES), 14)
        self.assertEqual(set(p.api for p in pairs()), {"messages", "responses", "chat"})

    def test_expected_is_absent_from_exports(self):
        for p in pairs():
            self.assertEqual(set(p.export()), {"id", "api", "body", "sse"})
            self.assertTrue(p.export()["sse"].endswith("\n\n"))

    def test_expected_consistency(self):
        for p in pairs():
            e = p.expected
            self.assertEqual(e.input + e.output, e.total)
            self.assertGreaterEqual(e.input, e.read + e.write)
            if e.by_ttl is not None:
                self.assertEqual(sum(e.by_ttl.values()), e.write)

    def test_counters_agree_across_different_wire_formats(self):
        self.assertEqual(CASES["chat.cached"].expected, CASES["messages.cached"].expected)
        self.assertEqual(CASES["chat.cached"].expected, CASES["responses.cached"].expected)
        self.assertNotEqual(CASES["messages.cached"].body["usage"]["input_tokens"],
                            CASES["responses.cached"].body["usage"]["input_tokens"])

    def test_stream_order(self):
        for p in pairs():
            frames = p.export()["sse"].strip().split("\n\n")
            if p.api == "chat":
                self.assertEqual(frames.pop(), "data: [DONE]")
            else:
                for frame, event in zip(frames, p.events, strict=True):
                    self.assertTrue(frame.startswith("event: " + event["type"] + "\n"))
            self.assertEqual([json.loads(f.split("data: ", 1)[1]) for f in frames], list(p.events))

    def test_multibyte_in_stream_survives_json_lines(self):
        for api in ("messages", "chat"):
            exported = run_py("cases", "--api", api)
            self.assertEqual(exported.returncode, 0)
            for row in exported.stdout.splitlines():
                self.assertIn("Olá".encode(), json.loads(row)["sse"].encode())

    def test_chat_usage_arrives_after_stop(self):
        for p in pairs():
            if p.api == "chat":
                self.assertTrue(all(e["usage"] is None for e in p.events[:-1]))
                self.assertEqual(p.events[-2]["choices"][0]["finish_reason"], "stop")
                self.assertEqual(p.events[-1]["choices"], [])
                self.assertEqual(p.events[-1]["usage"], p.body["usage"])

    def test_responses_terminal(self):
        for p in pairs():
            if p.api == "responses":
                self.assertIsNone(p.events[0]["response"]["usage"])
                self.assertEqual(p.events[-1]["type"], "response." + p.body["status"])
                self.assertEqual(p.events[-1]["response"], p.body)
        self.assertEqual(CASES["responses.incomplete"].body["status"], "incomplete")

    def test_messages_terminal_partial_update(self):
        for p in pairs():
            if p.api == "messages":
                start = p.events[0]["message"]["usage"]
                delta = p.events[-2]["usage"]
                self.assertEqual(start | delta, p.body["usage"])
                self.assertGreater(start["output_tokens"], 0)
        self.assertNotIn("input_tokens", CASES["messages.carry"].events[-2]["usage"])
        self.assertEqual(CASES["messages.refresh"].events[-2]["usage"]["input_tokens"], 40)

    def test_read_presence_matches_inputs(self):
        for p in pairs():
            usage = p.body["usage"]
            if p.api == "messages":
                present = "cache_read_input_tokens" in usage
            else:
                details = "prompt_tokens_details" if p.api == "chat" else "input_tokens_details"
                present = "cached_tokens" in usage.get(details, {})
            self.assertEqual(present, p.id not in UNREPORTED_READ, p.id)


class Checker(unittest.TestCase):
    def setUp(self):
        self.p = CASES["messages.carry"]
        self.one = {self.p.id: self.p}
        self.row = answer(self.p)

    def compare(self, level="ttl"):
        return list(differences(self.one, {self.p.id: self.row}, level))

    def test_correct_unordered(self):
        data = pack(*(answer(p) for p in reversed(list(pairs()))))
        self.assertEqual(list(differences(CASES, records(io.BytesIO(data), CASES), "ttl")), [])

    def test_wrong_but_equal_counters_fail(self):
        for side in ("json", "stream"):
            self.row[side]["total"] += 1
        self.assertEqual(self.compare(), ["messages.carry total expected=188 json=189 stream=189"])

    def test_each_counter_mutation(self):
        checked = 0
        for key, p in CASES.items():
            for side in ("json", "stream"):
                for field in COUNTERS:
                    row = answer(p)
                    del row[side][field]
                    observed = records(io.BytesIO(pack(row)), CASES)
                    self.assertEqual(len(list(differences({key: p}, observed, "ttl"))), 1)
                    checked += 1
        self.assertEqual(checked, 168)

    def test_levels(self):
        del self.row["stream"]["by_ttl"]
        self.assertEqual(self.compare("cache"), [])
        self.assertIn("stream=missing", self.compare()[0])
        del self.row["json"]["write"]
        self.assertEqual(self.compare("totals"), [])
        self.assertIn("json=missing", self.compare("cache")[0])

    def test_omission_differs_from_zero(self):
        self.row["json"]["by_ttl"] = {"1h": 0, "5m": 0}
        self.assertIn("expected=null", self.compare()[0])

    def test_swapped_ttls(self):
        p = CASES["responses.mixed"]
        row = answer(p)
        row["stream"]["by_ttl"] = {"30m": 8160, "12h": 32}
        self.assertEqual(len(list(differences({p.id: p}, {p.id: row}, "ttl"))), 1)

    def test_empty_and_partial(self):
        self.assertEqual(len(list(differences(CASES, {}, "totals"))), len(CASES))
        self.assertEqual(len(list(differences(CASES, {self.p.id: self.row}, "ttl"))), len(CASES)-1)

    def test_duplicate_case_or_key(self):
        for data in (pack(self.row, self.row), b'{"id":"x","id":"y"}',
                     pack(self.row).replace(b'"read": 0', b'"read": 22, "read": 0')):
            with self.assertRaises(BadResult):
                records(io.BytesIO(data), CASES)

    def test_numeric_types(self):
        for value in (True, None, -1, 0.0, 2**53, "1", [], {}, float("nan"), float("inf")):
            self.row["stream"]["input"] = value
            with self.subTest(value=value), self.assertRaises(BadResult):
                records(io.BytesIO(pack(self.row)), CASES)

    def test_wrong_ttl_shape(self):
        for value in ([], {}, {"30m": 1, "12h": 1}, {"5m": 1}, {"5m": False, "1h": 1}):
            self.row["json"]["by_ttl"] = value
            with self.assertRaises(BadResult):
                records(io.BytesIO(pack(self.row)), CASES)

    def test_bad_structure(self):
        for value in ([], None, {}, self.row | {"id": []}, self.row | {"id": "not-a-case"},
                      self.row | {"stream": None}, self.row | {"json": {"unknown": 1}},
                      self.row | {"extra": 1}):
            with self.assertRaises(BadResult):
                records(io.BytesIO(pack(value)), CASES)

    def test_malformed_and_oversize(self):
        for data in (b"\n", b"\xff", b"[", b"\0", b"["*1500 + b"]"*1500,
                     b" "*MAX_LINE + pack(self.row)):
            with self.assertRaises(BadResult):
                records(io.BytesIO(data), CASES)

    def test_crlf_and_no_trailing_newline(self):
        for ending in (b"\r\n", b""):
            buf = io.BytesIO(pack(self.row).rstrip() + ending)
            self.assertEqual(records(buf, CASES), {self.p.id: self.row})


class CLI(unittest.TestCase):
    def test_single_path_has_its_own_coverage_label(self):
        for path in ("json", "stream"):
            rows = [{"id": p.id, path: asdict(p.expected)} for p in pairs()]
            result = run_py("check", "--path", path, "--level", "ttl", data=pack(*rows))
            self.assertEqual(result.returncode, 0)
            self.assertIn(f"14 cases ({path} only)".encode(), result.stdout)
            self.assertNotIn(b"pairs", result.stdout)

    def test_wrong_or_extra_path_is_invalid(self):
        row = answer(CASES["chat.cached"])
        self.assertEqual(run_py("check", "--path", "json", data=pack(row)).returncode, 2)
        del row["stream"]
        self.assertEqual(run_py("check", "--path", "stream", data=pack(row)).returncode, 2)
        self.assertEqual(run_py("check", data=pack(row)).returncode, 2)

    def test_single_path_still_requires_all_selected_cases(self):
        row = {"id": "chat.plain", "json": asdict(CASES["chat.plain"].expected)}
        result = run_py("check", "--path", "json", "--api", "chat", data=pack(row))
        self.assertEqual(result.returncode, 1)
        self.assertIn(b"chat.cached missing json", result.stdout)

    def test_unreported_is_not_an_explicit_zero(self):
        flags = ("check", "--path", "json", "--api", "chat", "--missing-read", "null")
        rows = [{"id": p.id, "json": asdict(p.expected)} for p in pairs() if p.api == "chat"]
        actual = {row["id"]: row["json"] for row in rows}
        self.assertIn(b"chat.plain read expected=null json=0", run_py(*flags, data=pack(*rows)).stdout)
        actual["chat.plain"]["read"] = None
        self.assertEqual(run_py(*flags, data=pack(*rows)).returncode, 0)
        self.assertEqual(run_py(*flags[:-2], data=pack(*rows)).returncode, 2)
        actual["chat.zero-cache"]["read"] = None
        result = run_py(*flags, data=pack(*rows))
        self.assertEqual(result.returncode, 1)
        self.assertIn(b"chat.zero-cache read expected=0 json=null", result.stdout)

    def test_null_is_only_accepted_for_read_and_only_if_checked(self):
        row = answer(CASES["messages.carry"])
        flags = ("check", "--case", row["id"], "--missing-read", "null")
        for side in ("json", "stream"):
            row[side]["read"] = None
        self.assertEqual(run_py(*flags, data=pack(row)).returncode, 0)
        self.assertEqual(run_py(*flags, "--level", "totals", data=pack(row)).returncode, 2)
        row["json"]["write"] = None
        self.assertEqual(run_py(*flags, data=pack(row)).returncode, 2)

    def test_bad_input_is_not_echoed(self):
        for data in (b"private-example", b'{"id":"private-example","json":{},"stream":{}}'):
            result = run_py("check", data=data)
            self.assertEqual(result.returncode, 2)
            self.assertNotIn(b"private-example", result.stdout + result.stderr)
            self.assertNotIn(b"Traceback", result.stderr)

    def test_single_case_in_file(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "pair.jsonl"
            path.write_bytes(pack(answer(CASES["chat.plain"])))
            result = run_py("check", "--case", "chat.plain", path.name, cwd=d)
            self.assertEqual(result.returncode, 0)
            self.assertIn(b"1 pair (", result.stdout)

    def test_invalid_args_and_unreadable_file(self):
        for args in (["check", "--case", "none"], ["cases", "--api", "chat", "--case", "chat.plain"],
                     ["check", "missing-demo.jsonl"]):
            self.assertEqual(run_py(*args).returncode, 2)

    def test_missing_and_unselected(self):
        self.assertEqual(run_py("check", data=b"").returncode, 1)
        data = pack(answer(CASES["chat.plain"]))
        self.assertEqual(run_py("check", "--api", "messages", data=data).returncode, 2)

    def test_gemini_is_opt_in_and_uses_data_only(self):
        default = [json.loads(line)["id"] for line in run_py("cases").stdout.splitlines()]
        self.assertEqual(default, list(CASES))
        emitted = run_py("cases", "--api", "gemini")
        self.assertEqual(emitted.returncode, 0, emitted.stderr)
        rows = [json.loads(line) for line in emitted.stdout.splitlines()]
        self.assertEqual([r["id"] for r in rows], ["gemini.thoughts", "gemini.tools", "gemini.partial"])
        for row in rows:
            self.assertEqual(set(row), {"id", "api", "body", "sse"})
            self.assertEqual(row["api"], "gemini")
            self.assertTrue(row["sse"].endswith("\n\n"))
            for event in row["sse"].split("\n\n")[:-1]:
                self.assertTrue(event.startswith("data: "))
                self.assertIn("usageMetadata", json.loads(event[6:]))
        self.assertEqual(json.loads(run_py("cases", "--case", "gemini.partial").stdout), rows[-1])

    def test_gemini_lost_prompt_and_stale_total(self):
        flags = ("check", "--case", "gemini.partial", "--path", "stream", "--missing-read", "null")
        counts = dict(input=4, output=5, total=9, read=None, write=0)
        row = {"id": "gemini.partial", "stream": counts}
        self.assertEqual(run_py(*flags, data=pack(row)).returncode, 0)
        counts.update(input=0, total=5)
        result = run_py(*flags, data=pack(row))
        self.assertEqual(result.returncode, 1)
        self.assertIn(b"input expected=4 stream=0", result.stdout)
        self.assertIn(b"total expected=9 stream=5", result.stdout)

    def test_gemini_explicit_zero_is_not_a_missing_read(self):
        flags = ("check", "--case", "gemini.thoughts", "--path", "json", "--missing-read", "null")
        counts = dict(input=4, output=5, total=9, read=0, write=0)
        row = {"id": "gemini.thoughts", "json": counts}
        self.assertEqual(run_py(*flags, data=pack(row)).returncode, 0)
        counts["read"] = None
        self.assertEqual(run_py(*flags, data=pack(row)).returncode, 1)

    @unittest.skipUnless(shutil.which("node"), "Node needed for the optional example")
    def test_js_example(self):
        for scope in ([], ["--api", "messages"], ["--api", "responses"], ["--api", "chat"],
                      ["--api", "gemini"]):
            emitted = run_py("cases", *scope)
            self.assertEqual(emitted.returncode, 0)
            sample = subprocess.run(["node", "example.mjs"], input=emitted.stdout, cwd=ROOT,
                                    capture_output=True, check=True, timeout=15)
            result = run_py("check", *scope, "--level", "ttl", data=sample.stdout)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    @unittest.skipUnless(shutil.which("node"), "Node needed for the optional example")
    def test_js_failure(self):
        scope = ["--case", "messages.carry"]
        emitted = run_py("cases", *scope)
        sample = subprocess.run(["node", "example.mjs", "--sum-snapshots"], input=emitted.stdout,
                                cwd=ROOT, capture_output=True, check=True, timeout=15)
        result = run_py("check", *scope, data=sample.stdout)
        self.assertEqual(result.returncode, 1)
        self.assertIn(b"output expected=171 stream=174", result.stdout)


if __name__ == "__main__":
    unittest.main()
