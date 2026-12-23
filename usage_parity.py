"""Emit paired usage fixtures and check counters from an external adapter."""
from __future__ import annotations

import argparse
import json
import sys
from contextlib import nullcontext
from dataclasses import asdict

from vectors import gemini_pairs, pairs


LEVELS = {"totals": 3, "cache": 5, "ttl": 6}
APIS = ("chat", "responses", "messages", "gemini")
PATHS = {"both": ("json", "stream"), "json": ("json",), "stream": ("stream",)}
UNREPORTED_READ = {"chat.plain", "messages.carry", "messages.unsplit", "gemini.partial"}
COUNTERS = ("input", "output", "total", "read", "write", "by_ttl")
MAX_LINE = 16_384
MAX_COUNT = (1 << 53) - 1  # interoperable integer range for JS adapters


class BadResult(ValueError):
    """Malformed adapter output. Diagnostics never quote arbitrary adapter text."""


def unique(pairs_):
    obj = {}
    for key, value in pairs_:
        if key in obj:
            raise BadResult("duplicate JSON key")
        obj[key] = value
    return obj


def reject_number(_):
    raise BadResult("use integer counters")


def decode(line):
    try:
        return json.loads(line.decode("utf-8"), object_pairs_hook=unique,
                          parse_constant=reject_number, parse_float=reject_number)
    except BadResult:
        raise
    except (ValueError, RecursionError):
        raise BadResult("invalid UTF-8 JSON") from None


def count(value):
    return type(value) is int and 0 <= value <= MAX_COUNT


def shape(value, api, missing_read):
    if not isinstance(value, dict) or value.keys() - set(COUNTERS):
        raise BadResult("expected a counter object with known fields")
    for key, number in value.items():
        if key == "by_ttl":
            if number is None:
                continue
            allowed = {"responses": {"30m", "12h"}, "messages": {"5m", "1h"}}
            if (not isinstance(number, dict) or api not in allowed
                    or number.keys() != allowed[api] or not all(map(count, number.values()))):
                raise BadResult("invalid by_ttl breakdown")
        elif key == "read" and number is None and missing_read == "null":
            continue
        elif not count(number):
            raise BadResult("expected non-negative safe integers")


def records(stream, selected, path="both", missing_read="zero"):
    found = {}
    number = 0
    while line := stream.readline(MAX_LINE + 1):
        number += 1
        try:
            if len(line) > MAX_LINE:
                raise BadResult("line exceeds 16384 bytes")
            obj = decode(line)
            if not isinstance(obj, dict) or obj.keys() != {"id", *PATHS[path]}:
                raise BadResult("expected id and " + " and ".join(PATHS[path]))
            key = obj["id"]
            if type(key) is not str or key not in selected:
                raise BadResult("unknown or unselected case")
            if key in found:
                raise BadResult("duplicate case")
            for side in PATHS[path]:
                shape(obj[side], selected[key].api, missing_read)
            found[key] = obj
        except BadResult as e:
            raise BadResult(f"line {number}: {e}") from None
    return found


def render(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def differences(selected, actual, level, path="both", missing_read="zero"):
    fields = COUNTERS[:LEVELS[level]]
    for key, pair in selected.items():
        if key not in actual:
            yield f"{key} missing " + ("pair" if path == "both" else path)
            continue
        expected = asdict(pair.expected)
        if missing_read == "null" and key in UNREPORTED_READ:
            expected["read"] = None
        sides = {s: actual[key][s] for s in PATHS[path]}
        for field in fields:
            mismatches = []
            for side, data in sides.items():
                if field not in data:
                    mismatches.append(f"{side}=missing")
                elif data[field] != expected[field]:
                    mismatches.append(f"{side}={render(data[field])}")
            if mismatches:
                yield f"{key} {field} expected={render(expected[field])} " + " ".join(mismatches)


def select(args):
    # Keep the unfiltered contract stable for adapters that only support the original APIs.
    available = (*pairs(), *gemini_pairs()) if args.api or args.case else pairs()
    return {p.id: p for p in available
            if (not args.api or p.api == args.api) and (not args.case or p.id == args.case)}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    commands = parser.add_subparsers(dest="command", required=True)
    emit = commands.add_parser("cases", help="print synthetic inputs in JSON Lines", allow_abbrev=False)
    check = commands.add_parser("check", help="compare reported counters", allow_abbrev=False)
    check.add_argument("results", nargs="?", default="-", help="JSON Lines file (default stdin)")
    check.add_argument("--level", choices=LEVELS, default="cache")
    check.add_argument("--path", choices=PATHS, default="both",
                       help="require only the named result path (default both)")
    check.add_argument("--missing-read", choices=("zero", "null"), default="zero",
                       help="expected read when the API omits the cache read counter")
    for sub in (emit, check):
        scope = sub.add_mutually_exclusive_group()
        scope.add_argument("--api", choices=APIS, help="select one API (Gemini requires explicit selection)")
        scope.add_argument("--case", choices=[p.id for p in (*pairs(), *gemini_pairs())])
    args = parser.parse_args(argv)
    selected = select(args)
    if args.command == "cases":
        for pair in selected.values():
            print(render(pair.export()))
        return 0
    if args.level == "totals" and args.missing_read == "null":
        parser.error("--missing-read null requires --level cache or ttl")
    try:
        source = nullcontext(sys.stdin.buffer) if args.results == "-" else open(args.results, "rb")
        with source as stream:
            actual = records(stream, selected, args.path, args.missing_read)
    except BadResult as e:
        print(f"ERROR {e}", file=sys.stderr)
        return 2
    except OSError:
        print("ERROR cannot read results", file=sys.stderr)
        return 2
    issues = list(differences(selected, actual, args.level, args.path, args.missing_read))
    for issue in issues:
        print(f"FAIL {issue}")
    if issues:
        return 1
    n = len(selected)
    if args.path == "both":
        label = "pair" if n == 1 else "pairs"
        scope = f"{n} {label} ({2 * n} paths)"
    else:
        label = "case" if n == 1 else "cases"
        scope = f"{n} {label} ({args.path} only)"
    policy = ", missing-read=null" if args.missing_read == "null" else ""
    print(f"PASS {scope}, level={args.level}{policy}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
