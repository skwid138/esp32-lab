#!/usr/bin/env python3
"""verify_readback.py — check a flash read-back against update_label_repro's report.

Takes a read-only esptool read-back of the test partitions (and optionally of
the partition table) and checks, on the host:
- each test partition is either erased or holds exactly one case's synthetic
  pattern, with nothing else written;
- the partition table on the device matches the built partitions.bin;
- the sketch's STATE lines (content and CRC-32 per partition) and its last
  RESULT line agree with what the host reads.

Never prints flash contents: only classifications and CRC-32 values. A failed
run can leave the previous firmware's data in these ranges, so read-backs stay
in private/.

Exit codes: 0 consistent, 1 inconsistent, 2 usage or unreadable input.
"""

from __future__ import annotations

import argparse
import json
import sys
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import check_partitions as cp  # noqa: E402
import parse_serial_log as psl  # noqa: E402

PATTERN_LEN = 4096
HEADER_PREFIX = b"UPDLABEL CASE "


def pattern(case_no: int) -> bytes:
    """Mirror of repro::fillPattern in repro_core.h."""
    header = f"UPDLABEL CASE {case_no % 100:02d}".encode("ascii")
    body = bytes(((i * 7 + case_no * 29) & 0xFF) for i in range(len(header), PATTERN_LEN))
    return header + body


def classify(data: bytes) -> tuple[str, int | None]:
    """Mirror of repro::Classifier: ("erased"|"caseNN"|"other", case number)."""
    if data.count(0xFF) == len(data):
        return "erased", None
    if len(data) >= PATTERN_LEN and data.startswith(HEADER_PREFIX):
        digits = data[len(HEADER_PREFIX) : len(HEADER_PREFIX) + 2]
        if digits.isdigit():
            n = int(digits)
            rest = data[PATTERN_LEN:]
            if 1 <= n <= 99 and data[:PATTERN_LEN] == pattern(n) and rest.count(0xFF) == len(rest):
                return f"case{n:02d}", n
    return "other", None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Check a read-back of the update-label test partitions against the sketch's report.",
        epilog="Exit codes: 0 consistent, 1 inconsistent, 2 usage or unreadable input.",
    )
    parser.add_argument("--table", type=Path, required=True, help="the built partitions.bin (or partitions.csv)")
    parser.add_argument("--dump", type=Path, required=True, help="read-back covering the test partitions")
    parser.add_argument("--dump-offset", required=True, help="flash offset of the read-back's first byte, e.g. 0x190000")
    parser.add_argument("--log", type=Path, help="serial capture of the run")
    parser.add_argument("--expect-core", help="core version the run must report, e.g. 3.3.1 (needs --log)")
    parser.add_argument("--device-table", type=Path, help="read-back of the table sector, 0x1000 bytes from 0x8000")
    args = parser.parse_args(argv)

    try:
        dump_offset = cp.parse_int(args.dump_offset)
        entries, _ = cp.load_table(args.table)
        dump = args.dump.read_bytes()
        log_text = args.log.read_text(encoding="utf-8", errors="replace") if args.log else None
        device_raw = args.device_table.read_bytes() if args.device_table else None
    except (OSError, cp.TableError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    mismatches: list[str] = []
    by_name = {e["name"]: e for e in entries}
    partitions = []
    for label in cp.TEST_LAYOUT:
        e = by_name.get(label)
        if e is None:
            mismatches.append(f"table has no test partition {label}")
            continue
        start = e["offset"] - dump_offset
        end = start + e["size"]
        if start < 0 or end > len(dump):
            mismatches.append(f"{label}: 0x{e['offset']:x}+0x{e['size']:x} is outside the read-back")
            continue
        data = dump[start:end]
        content, case_no = classify(data)
        partitions.append(
            {
                "label": label,
                "offset": f"0x{e['offset']:06x}",
                "size": f"0x{e['size']:06x}",
                "content": content,
                "case": case_no,
                "crc32": f"0x{zlib.crc32(data):08x}",
            }
        )

    holders = [p for p in partitions if p["case"] is not None]
    for p in partitions:
        if p["content"] == "other":
            mismatches.append(f"{p['label']}: neither erased nor a single test pattern")
    if len(holders) > 1:
        mismatches.append("more than one test partition holds a pattern: " + ",".join(p["label"] for p in holders))

    device_table = None
    if device_raw is not None:
        try:
            dev_entries, dev_md5 = cp.parse_bin(device_raw)
        except cp.TableError as exc:
            dev_entries, dev_md5 = [], {"md5_ok": False}
            mismatches.append(f"device table: {exc}")
        same = cp.comparable(dev_entries) == cp.comparable(entries)
        device_table = {"identical_entries": same, "md5_ok": dev_md5.get("md5_ok")}
        if not same:
            mismatches.append("device partition table differs from --table")
        if dev_md5.get("md5_ok") is not True:
            mismatches.append("device partition table MD5 missing or wrong")

    log_checks = None
    if log_text is not None:
        summary = psl.summarize(psl.parse_lines(log_text.splitlines()))
        state = {s.get("label"): s for s in summary["state"]}
        results = summary["results"]
        last = results[-1] if results else None
        log_checks = {
            "complete": summary["complete"],
            "runs_started": summary["runs_started"],
            "last_case": last.get("name") if last else None,
            "last_wrote": last.get("wrote") if last else None,
            "run_core": summary["run_core"],
        }
        if args.expect_core and summary["run_core"] != args.expect_core:
            mismatches.append(f"log: run reports core {summary['run_core']}, expected {args.expect_core}")
        if not summary["complete"]:
            mismatches.append("log: no DONE line with aborted=0 after the last RUN_START")
        if summary["runs_started"] != 1:
            mismatches.append(f"log: expected exactly one run, found {summary['runs_started']}")
        for p in partitions:
            s = state.get(p["label"])
            if s is None:
                mismatches.append(f"log: no STATE line for {p['label']}")
                continue
            if s.get("content") != p["content"]:
                mismatches.append(f"{p['label']}: device reported {s.get('content')}, read-back is {p['content']}")
            if s.get("crc32", "").lower() != p["crc32"]:
                mismatches.append(f"{p['label']}: device CRC-32 {s.get('crc32')} != read-back {p['crc32']}")
        if last is not None:
            expected_wrote = "+".join(p["label"] for p in holders if p["case"] == int(last.get("case", "0"))) or "none"
            if last.get("wrote") != expected_wrote:
                mismatches.append(f"last RESULT says wrote={last.get('wrote')}, read-back shows {expected_wrote}")
            stray = [p["label"] for p in holders if p["case"] != int(last.get("case", "0"))]
            if stray:
                mismatches.append("read-back holds a pattern from an earlier case: " + ",".join(stray))

    result = {
        "version": 1,
        "dump": args.dump.name,
        "dump_offset": f"0x{dump_offset:x}",
        "partitions": partitions,
        "device_table": device_table,
        "log": log_checks,
        "mismatches": mismatches,
        "consistent": not mismatches,
    }
    json.dump(result, sys.stdout, indent=2)
    sys.stdout.write("\n")
    return 0 if not mismatches else 1


if __name__ == "__main__":
    sys.exit(main())
