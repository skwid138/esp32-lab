#!/usr/bin/env python3
"""parse_serial_log.py — extract update_label_repro events from a serial capture.

Keeps only the sketch's own machine-readable lines (INFO, PART, READY,
SETUP_FAIL, RUN_START, RESULT, STATE, DONE) and only whitelisted keys, so the
JSON output is a sanitized summary that can be promoted out of private/.
Everything else in the capture (boot ROM output, core debug logs) is dropped.

Exit codes: 0 parsed a complete run (DONE with aborted=0), 1 no complete run,
2 usage.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

KEYS = {
    "INFO": {"sketch", "sketch_version", "core", "idf", "chip", "chip_rev", "flash_bytes", "ota_fs_cmd", "ota_fs_value"},
    "PART": {"label", "type", "subtype", "offset", "size"},
    "READY": {"token", "core"},
    "SETUP_FAIL": {"reason"},
    "RUN_START": {"cases", "core"},
    "RESULT": {
        "case", "name", "cmd", "cmd_value", "label", "expect", "begin", "write", "end",
        "err", "wrote", "other", "verdict", "reason", "pass",
    },
    "STATE": {"label", "offset", "size", "content", "crc32"},
    "DONE": {"cases", "ran", "skipped", "pass", "fail", "aborted"},
}
# A kind keyword at the start of the line, optionally after a monitor timestamp.
LINE = re.compile(r"^(?:\[[^\]]*\]\s*)?(INFO|PART|READY|SETUP_FAIL|RUN_START|RESULT|STATE|DONE)((?:\s+[a-z_0-9]+=\S*)*)\s*$")
TOKEN = re.compile(r"([a-z_0-9]+)=(\S*)")
VALUE = re.compile(r"^[A-Za-z0-9_.:+\-]*$")


def parse_lines(lines) -> list[dict]:
    events = []
    for raw in lines:
        m = LINE.match(raw.rstrip("\r\n"))
        if not m:
            continue
        kind = m.group(1)
        fields = {}
        for key, value in TOKEN.findall(m.group(2)):
            if key in KEYS[kind] and VALUE.match(value):
                fields[key] = value
        events.append({"kind": kind, **fields})
    return events


def summarize(events: list[dict]) -> dict:
    """Group events by the last run in the capture (after the last RUN_START)."""
    starts = [i for i, e in enumerate(events) if e["kind"] == "RUN_START"]
    run = events[starts[-1] :] if starts else []
    info = [e for e in events if e["kind"] == "INFO"]
    done = next((e for e in run if e["kind"] == "DONE"), None)
    return {
        "info": info[-1] if info else None,
        "partitions": [e for e in events if e["kind"] == "PART"][-8:],
        "setup_fail": [e for e in events if e["kind"] == "SETUP_FAIL"][:1],
        "runs_started": len(starts),
        "run_core": run[0].get("core") if run else None,
        "results": [e for e in run if e["kind"] == "RESULT"],
        "state": [e for e in run if e["kind"] == "STATE"],
        "done": done,
        "complete": bool(done) and done.get("aborted") == "0",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Extract update_label_repro events from a serial capture as sanitized JSON.")
    parser.add_argument("log", type=Path, help="serial capture (text)")
    args = parser.parse_args(argv)
    try:
        text = args.log.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    summary = summarize(parse_lines(text.splitlines()))
    json.dump({"version": 1, "log": args.log.name, **summary}, sys.stdout, indent=2)
    sys.stdout.write("\n")
    return 0 if summary["complete"] else 1


if __name__ == "__main__":
    sys.exit(main())
