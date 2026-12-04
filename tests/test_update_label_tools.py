"""Tests for scripts/check_partitions.py, parse_serial_log.py and verify_readback.py.

Synthetic data only. Run: python3 -m unittest discover -s tests -p 'test_*.py'
"""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import check_partitions as cp  # noqa: E402
import parse_serial_log as psl  # noqa: E402
import verify_readback as vr  # noqa: E402

LAYOUT_CSV = ROOT / "experiments/update-partition-label/update_label_repro/partitions.csv"
CORE_HEADER_DIR = ROOT / "experiments/update-partition-label/update_label_repro"
HOST_TEST = ROOT / "tests/host/test_repro_core.cpp"
REGION_OFFSET = 0x190000
REGION_LEN = 0x40000


def to_bin(entries: list[dict]) -> bytes:
    body = b"".join(
        cp.ENTRY.pack(cp.ENTRY_MAGIC, e["type"], e["subtype"], e["offset"], e["size"], e["name"].encode().ljust(16, b"\0"), e["flags"])
        for e in entries
    )
    md5 = b"\xeb\xeb" + b"\xff" * 14 + hashlib.md5(body).digest()
    return (body + md5).ljust(0xC00, b"\xff")


def run_main(module, argv: list[str]) -> tuple[int, dict | None, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            rc = module.main(argv)
        except SystemExit as exc:  # argparse usage errors
            rc = exc.code
    text = out.getvalue()
    return rc, (json.loads(text) if text.strip() else None), err.getvalue()


def region_with(holders: dict[str, int]) -> bytearray:
    """A read-back of 0x190000..0x1D0000 with the given label -> case patterns."""
    region = bytearray(b"\xff" * REGION_LEN)
    offsets = {"first": 0x190000, "second": 0x1A0000, "fat": 0x1B0000, "littlefs": 0x1C0000}
    for label, case_no in holders.items():
        start = offsets[label] - REGION_OFFSET
        region[start : start + vr.PATTERN_LEN] = vr.pattern(case_no)
    return region


def run_log(region: bytes, last_case: int, last_name: str, wrote: str, aborted: int = 0, runs: int = 1) -> str:
    lines = ["ESP-ROM:esp32s3-20210327", "[   512][D][esp32-hal.c:1] noise", "INFO sketch=update_label_repro sketch_version=1 core=3.3.13"]
    lines += ["READY token=ERASE-TEST-PARTITIONS"]
    for _ in range(runs):
        lines.append("RUN_START cases=11 core=3.3.13")
    lines.append(f"RESULT case={last_case} name={last_name} cmd=U_SPIFFS cmd_value=101 label=second expect=second begin=1 write=4096 end=1 err=0 wrote={wrote} other=0 verdict=X pass=0")
    offsets = {"first": 0x190000, "second": 0x1A0000, "fat": 0x1B0000, "littlefs": 0x1C0000}
    if not aborted:
        for label, off in offsets.items():
            data = bytes(region[off - REGION_OFFSET : off - REGION_OFFSET + 0x10000])
            content, _ = vr.classify(data)
            lines.append(f"STATE label={label} offset=0x{off:06x} size=0x010000 content={content} crc32=0x{zlib.crc32(data):08x}")
    lines.append(f"DONE cases=11 ran=11 skipped=0 pass=8 fail=3 aborted={aborted}")
    return "\n".join(lines) + "\n"


class CheckPartitionsTest(unittest.TestCase):
    def test_layout_csv_is_valid_for_8mb_and_needs_2mb(self):
        rc, out, _ = run_main(cp, [str(LAYOUT_CSV), "--test-layout"])
        self.assertEqual(rc, 0, out)
        self.assertEqual(out["version"], 1)
        self.assertEqual(out["end"], "0x1d0000")
        self.assertEqual(out["min_flash_size_mb"], 2)
        self.assertEqual([e["name"] for e in out["entries"]], ["nvs", "factory", "first", "second", "fat", "littlefs"])

    def test_layout_does_not_fit_1mb(self):
        rc, out, _ = run_main(cp, [str(LAYOUT_CSV), "--flash-size", "1M"])
        self.assertEqual(rc, 1)
        self.assertTrue(any("beyond flash size" in e for e in out["errors"]))

    def test_rejects_overlap_alignment_and_duplicates(self):
        csv = "nvs,data,nvs,0x9000,0x5000,\nfactory,app,factory,0x10800,0x100000,\nx,data,spiffs,0x100000,0x10000,\nx,data,spiffs,0x200000,0x1800,\n"
        with tempfile.TemporaryDirectory() as d:
            p = Path(d, "t.csv")
            p.write_text(csv)
            rc, out, _ = run_main(cp, [str(p)])
        self.assertEqual(rc, 1)
        errors = " | ".join(out["errors"])
        self.assertIn("factory: offset 0x10800 not aligned", errors)
        self.assertIn("x: offset 0x100000 overlaps", errors)
        self.assertIn("x: duplicate name", errors)
        self.assertIn("not a positive multiple", errors)

    def test_test_layout_rejects_extra_fs_partition(self):
        text = LAYOUT_CSV.read_text() + "spiffs,data,spiffs,0x1D0000,0x10000,\n"
        with tempfile.TemporaryDirectory() as d:
            p = Path(d, "t.csv")
            p.write_text(text)
            rc, out, _ = run_main(cp, [str(p), "--test-layout"])
        self.assertEqual(rc, 1)
        self.assertIn("test layout: unexpected file system partition spiffs", out["errors"])

    def test_binary_round_trip_and_compare(self):
        entries = cp.parse_csv(LAYOUT_CSV.read_text())
        with tempfile.TemporaryDirectory() as d:
            b = Path(d, "partitions.bin")
            b.write_bytes(to_bin(entries))
            rc, out, _ = run_main(cp, [str(b), "--test-layout", "--compare", str(LAYOUT_CSV)])
            self.assertEqual(rc, 0, out)
            self.assertTrue(out["md5_ok"])
            self.assertTrue(out["compare"]["identical_entries"])
            raw = bytearray(b.read_bytes())
            raw[0x40 + 4] ^= 0x01  # corrupt the third entry's offset
            b.write_bytes(bytes(raw))
            rc, out, _ = run_main(cp, [str(b), "--compare", str(LAYOUT_CSV)])
        self.assertEqual(rc, 1)
        self.assertIn("binary table MD5 does not match its entries", out["errors"])
        self.assertFalse(out["compare"]["identical_entries"])

    def test_missing_file_is_usage_error(self):
        rc, _, err = run_main(cp, ["/nonexistent/partitions.csv"])
        self.assertEqual(rc, 2)
        self.assertIn("error:", err)


class ParseSerialLogTest(unittest.TestCase):
    def test_keeps_only_whitelisted_kinds_and_keys(self):
        lines = [
            "[  1][D][Updater.cpp:271] begin(): SPIFFS Partition: first",
            "RESULT case=12 name=spiffs_label_second cmd=U_SPIFFS wrote=first verdict=WRONG_PARTITION pass=0 mac=aa:bb",
            "[2026-12-04 10:00:00] DONE cases=11 ran=11 skipped=0 pass=8 fail=3 aborted=0",
            "INFO sketch=update_label_repro core=3.3.13 extra=dropped",
            "RESULTS case=1",
        ]
        events = psl.parse_lines(lines)
        self.assertEqual([e["kind"] for e in events], ["RESULT", "DONE", "INFO"])
        self.assertNotIn("mac", events[0])
        self.assertNotIn("extra", events[2])
        self.assertEqual(events[0]["wrote"], "first")

    def test_complete_only_with_unaborted_done_after_last_start(self):
        events = psl.parse_lines(["RUN_START cases=11 core=3.3.1", "DONE cases=11 aborted=0", "RUN_START cases=11 core=3.3.2"])
        summary = psl.summarize(events)
        self.assertEqual(summary["runs_started"], 2)
        self.assertEqual(summary["run_core"], "3.3.2")
        self.assertFalse(summary["complete"])
        self.assertFalse(psl.summarize(psl.parse_lines(["RUN_START cases=1", "DONE cases=1 aborted=1"]))["complete"])
        self.assertTrue(psl.summarize(psl.parse_lines(["RUN_START cases=1", "DONE cases=1 aborted=0"]))["complete"])

    def test_cli_prints_basename_only(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d, "capture.txt")
            p.write_text("RUN_START cases=1\nDONE cases=1 aborted=0\n")
            rc, out, _ = run_main(psl, [str(p)])
        self.assertEqual(rc, 0)
        self.assertEqual(out["log"], "capture.txt")


class VerifyReadbackTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.entries = cp.parse_csv(LAYOUT_CSV.read_text())
        self.table = self.tmp / "partitions.bin"
        self.table.write_bytes(to_bin(self.entries))

    def verify(self, region: bytes, log: str | None, device_table: bytes | None = None) -> tuple[int, dict]:
        dump = self.tmp / "region.bin"
        dump.write_bytes(bytes(region))
        argv = ["--table", str(self.table), "--dump", str(dump), "--dump-offset", "0x190000"]
        if log is not None:
            (self.tmp / "run.txt").write_text(log)
            argv += ["--log", str(self.tmp / "run.txt")]
        if device_table is not None:
            (self.tmp / "table.bin").write_bytes(device_table)
            argv += ["--device-table", str(self.tmp / "table.bin")]
        rc, out, _ = run_main(vr, argv)
        return rc, out

    def test_affected_run_consistent(self):
        region = region_with({"first": 11})
        # A read-back of the whole 0x8000-0x8FFF sector, as the procedure takes it.
        sector = to_bin(self.entries).ljust(0x1000, b"\xff")
        rc, out = self.verify(region, run_log(region, 11, "spiffs_label_second", "first"), sector)
        self.assertEqual(rc, 0, out["mismatches"])
        self.assertEqual([p["content"] for p in out["partitions"]], ["case11", "erased", "erased", "erased"])
        self.assertTrue(out["device_table"]["identical_entries"])

    def test_expect_core(self):
        region = region_with({"first": 11})
        log = run_log(region, 11, "spiffs_label_second", "first")
        dump = self.tmp / "region.bin"
        dump.write_bytes(bytes(region))
        (self.tmp / "run.txt").write_text(log)
        base = ["--table", str(self.table), "--dump", str(dump), "--dump-offset", "0x190000", "--log", str(self.tmp / "run.txt")]
        rc, out, _ = run_main(vr, base + ["--expect-core", "3.3.13"])
        self.assertEqual(rc, 0, out["mismatches"])
        rc, out, _ = run_main(vr, base + ["--expect-core", "3.3.1"])
        self.assertEqual(rc, 1)
        self.assertIn("log: run reports core 3.3.13, expected 3.3.1", out["mismatches"])

    def test_fixed_run_consistent(self):
        region = region_with({"second": 11})
        rc, out = self.verify(region, run_log(region, 11, "spiffs_label_second", "second"))
        self.assertEqual(rc, 0, out["mismatches"])

    def test_log_claim_disagreeing_with_flash_is_flagged(self):
        region = region_with({"first": 11})
        log = run_log(region, 11, "spiffs_label_second", "second")
        rc, out = self.verify(region, log)
        self.assertEqual(rc, 1)
        self.assertIn("last RESULT says wrote=second, read-back shows first", out["mismatches"])

    def test_state_crc_mismatch_is_flagged(self):
        region = region_with({"second": 11})
        log = run_log(region, 11, "spiffs_label_second", "second")
        region[0x30000 + 5] = 0x00  # flash changed after the device reported it (littlefs)
        rc, out = self.verify(region, log)
        self.assertEqual(rc, 1)
        joined = " | ".join(out["mismatches"])
        self.assertIn("littlefs: device reported erased, read-back is other", joined)
        self.assertIn("littlefs: device CRC-32", joined)

    def test_stale_pattern_from_earlier_case_is_flagged(self):
        region = region_with({"second": 11, "fat": 6})
        rc, out = self.verify(region, run_log(region, 11, "spiffs_label_second", "second"))
        self.assertEqual(rc, 1)
        self.assertTrue(any("more than one test partition" in m for m in out["mismatches"]))
        self.assertTrue(any("earlier case: fat" in m for m in out["mismatches"]))

    def test_foreign_content_is_flagged_without_printing_it(self):
        region = region_with({})
        region[0x10000 : 0x10010] = b"PRIVATE-CONTENT!"
        rc, out = self.verify(region, None)
        self.assertEqual(rc, 1)
        self.assertIn("second: neither erased nor a single test pattern", out["mismatches"])
        self.assertNotIn("PRIVATE", json.dumps(out))

    def test_aborted_or_repeated_runs_are_flagged(self):
        region = region_with({"first": 11})
        rc, out = self.verify(region, run_log(region, 11, "spiffs_label_second", "first", aborted=1))
        self.assertEqual(rc, 1)
        self.assertTrue(any("no DONE line" in m for m in out["mismatches"]))
        rc, out = self.verify(region, run_log(region, 11, "spiffs_label_second", "first", runs=2))
        self.assertEqual(rc, 1)
        self.assertTrue(any("expected exactly one run" in m for m in out["mismatches"]))

    def test_short_dump_and_wrong_device_table(self):
        rc, out = self.verify(bytes(0x20000), None)
        self.assertEqual(rc, 1)
        self.assertTrue(any("outside the read-back" in m for m in out["mismatches"]))
        other = [dict(e) for e in self.entries]
        other[2]["offset"] = 0x200000
        rc, out = self.verify(region_with({}), None, to_bin(other))
        self.assertEqual(rc, 1)
        self.assertIn("device partition table differs from --table", out["mismatches"])
        rc, out = self.verify(region_with({}), None, b"\xff" * 0xC00)
        self.assertEqual(rc, 1)
        self.assertIn("device partition table MD5 missing or wrong", out["mismatches"])

    def test_classify_mirrors_core_rules(self):
        self.assertEqual(vr.classify(b"\xff" * 0x10000), ("erased", None))
        p = vr.pattern(12) + b"\xff" * (0x10000 - 4096)
        self.assertEqual(vr.classify(p), ("case12", 12))
        self.assertEqual(vr.classify(p[:-1] + b"\x00")[0], "other")
        self.assertEqual(vr.classify(vr.pattern(0) + b"\xff" * 4096)[0], "other")
        self.assertEqual(vr.classify(vr.pattern(5)), ("case05", 5))


@unittest.skipUnless(shutil.which("c++"), "no host C++ compiler")
class CrossLanguageTest(unittest.TestCase):
    """The Python mirror must produce exactly the bytes the sketch writes."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.exe = os.path.join(cls.tmp, "test_repro_core")
        subprocess.run(
            ["c++", "-std=c++17", "-Wall", "-Wextra", "-Werror", "-I", str(CORE_HEADER_DIR), str(HOST_TEST), "-o", cls.exe],
            check=True,
        )

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp)

    def test_pattern_and_crc_match_cpp(self):
        for case_no in (1, 7, 11, 12, 99):
            out = subprocess.run([self.exe, "--dump-pattern", str(case_no)], check=True, capture_output=True, text=True).stdout.split()
            self.assertEqual(bytes.fromhex(out[0]), vr.pattern(case_no), case_no)
            self.assertEqual(int(out[1], 16), zlib.crc32(vr.pattern(case_no)), case_no)


if __name__ == "__main__":
    unittest.main()
