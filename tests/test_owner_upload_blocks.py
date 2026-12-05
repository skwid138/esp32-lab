"""The U blocks in the hardware procedure must stop before writing on any failed check.

Each U block is extracted from docs/update-partition-label-hardware-procedure.md
and run under `zsh -f` in a sandbox:
- esptool and arduino-cli are stubs on PATH;
- the serial-port glob points at a temporary directory instead of /dev;
- HOME is a temporary directory holding synthetic artifacts.

No device or real port is touched. A separate test checks the recorded
checksums against the real build outputs when build/ exists.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOC = ROOT / "docs/update-partition-label-hardware-procedure.md"
PORT = "/dev/cu.usbserial-0001"
SUM_LINE = re.compile(r'([0-9a-f]{64}) "(\$HOME/[^"]+)"')
MAC = "a0:b1:c2:d3:e4:f5"

ESPTOOL_STUB = """#!/bin/sh
echo "esptool $*" >>"$STUB_LOG"
[ -n "$STUB_ESPTOOL_FAIL" ] && exit 2
echo "Chip type: ESP32-S3 (QFN56) (revision v0.2)"
echo "MAC: $STUB_DEVICE_MAC"
echo "MAC: $STUB_DEVICE_MAC"
exit 0
"""
ARDUINO_STUB = """#!/bin/sh
echo "arduino-cli $*" >>"$STUB_LOG"
echo "Hash of data verified."
exit "${STUB_UPLOAD_RC:-0}"
"""


def u_blocks() -> dict[str, str]:
    text = DOC.read_text()
    blocks = {}
    for m in re.finditer(r"\*\*U-(\S+): upload\.\*\*.*?```sh\n(.*?)```", text, re.S):
        blocks[m.group(1)] = m.group(2)
    return blocks


@unittest.skipUnless(shutil.which("zsh"), "zsh not installed")
class OwnerUploadBlockTest(unittest.TestCase):
    def setUp(self):
        self.blocks = u_blocks()
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.home = self.tmp / "home"
        self.bin = self.tmp / "bin"
        self.dev = self.tmp / "dev"
        for d in (self.home, self.bin, self.dev):
            d.mkdir()
        for name, body in (("esptool", ESPTOOL_STUB), ("arduino-cli", ARDUINO_STUB)):
            p = self.bin / name
            p.write_text(body)
            p.chmod(p.stat().st_mode | stat.S_IEXEC)
        (self.tmp / "mac.txt").write_text(f"MAC: {MAC.upper()}\n")
        self.log = self.tmp / "stub.log"

    def sandboxed(self, block: str, corrupt_sum: bool = False) -> str:
        """Point the block at the sandbox and give it synthetic artifacts."""
        def synth(m: re.Match) -> str:
            rel = m.group(2)[len("$HOME/"):]
            path = self.home / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(rel.encode())
            digest = hashlib.sha256(rel.encode()).hexdigest()
            if corrupt_sum and rel.endswith("boot_app0.bin"):
                digest = "0" * 64
            return f'{digest} "{m.group(2)}"'

        block = SUM_LINE.sub(synth, block)
        block = block.replace("/dev/cu.usbserial-", f"{self.dev}/cu.usbserial-")
        block = re.sub(r'mac_file="[^"]*"', f'mac_file="{self.tmp}/mac.txt"', block)
        return re.sub(r'evidence="[^"]*"', f'evidence="{self.tmp}/evidence"', block)

    def run_block(self, env: str, ports=("cu.usbserial-0001",), device_mac=MAC, upload_rc=0,
                  esptool_fail=False, corrupt_sum=False) -> subprocess.CompletedProcess:
        for name in ports:
            (self.dev / name).touch()
        script = self.tmp / "block.zsh"
        script.write_text(self.sandboxed(self.blocks[env], corrupt_sum))
        env_vars = {
            "PATH": f"{self.bin}:{os.environ['PATH']}",
            "HOME": str(self.home),
            "STUB_LOG": str(self.log),
            "STUB_DEVICE_MAC": device_mac,
            "STUB_UPLOAD_RC": str(upload_rc),
        }
        if esptool_fail:
            env_vars["STUB_ESPTOOL_FAIL"] = "1"
        return subprocess.run(["zsh", "-f", str(script)], capture_output=True, text=True, env=env_vars, timeout=60)

    def uploads(self) -> int:
        return self.log.read_text().count("arduino-cli ") if self.log.exists() else 0

    def marker(self) -> bool:
        return (self.tmp / "evidence/UPLOAD-OK").exists()

    def test_every_variant_has_a_u_block(self):
        self.assertEqual(sorted(self.blocks), sorted(["core-3.3.1", "core-3.3.2", "core-3.3.13", "patched-3.3.13", "core-4.0.0"]))

    def test_block_shape(self):
        for env, block in self.blocks.items():
            lines = block.strip().splitlines()
            self.assertEqual(lines[:2], ["(", "umask 077"], env)
            self.assertEqual(lines[-2:], [lines[-2], ")"], env)
            self.assertEqual(lines[-2], "echo UPLOAD-OK", env)
            self.assertIn("( set -o pipefail; arduino-cli ", block, env)
            self.assertIn(f"| tee \"$evidence/upload-", block, env)
            for line in lines:
                self.assertFalse(line.endswith("\\ "), env)
            for prep in ('mkdir -p "$evidence" ||', 'rm -f "$evidence/UPLOAD-OK" ||', "-name '*_flashed.bin' -delete ||"):
                self.assertIn(prep, block, env)
            order = [block.index(k) for k in ("ports=(", "read-mac", "shasum -a 256 -c", " upload ")]
            self.assertEqual(order, sorted(order), env)
            self.assertEqual(len(SUM_LINE.findall(block)), 4, env)
            self.assertIn("boot_app0.bin", block, env)
            self.assertNotIn("set -o pipefail\n", block.split("( set -o pipefail;")[0], env)
            self.assertFalse(any(line.lstrip().startswith("#") for line in lines), env)
            self.assertIn(f"-p {PORT}", block, env)
            self.assertIn("UploadSpeed=230400", block, env)
            self.assertIn("-b 230400 --after hard-reset read-mac", block, env)
            self.assertIn('mac_file="/ABSOLUTE/PATH/TO/PRIVATE/BACKUP/mac.txt"', block, env)

    def test_success_prints_upload_ok_and_writes_marker(self):
        for env in self.blocks:
            with self.subTest(env=env):
                self.setUp()
                r = self.run_block(env)
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                self.assertTrue(r.stdout.rstrip().endswith("UPLOAD-OK"), r.stdout)
                self.assertTrue(self.marker())
                self.assertEqual(self.uploads(), 1)
                self.assertNotIn(MAC, r.stdout + r.stderr)
                logs = list((self.tmp / "evidence").glob("upload-*.txt"))
                self.assertEqual(len(logs), 1)
                self.assertEqual(oct(logs[0].stat().st_mode & 0o777), "0o600")

    def test_stops_before_upload(self):
        cases = {
            "two ports": dict(ports=("cu.usbserial-0001", "cu.usbserial-0002")),
            "wrong port": dict(ports=("cu.usbserial-0002",)),
            "no port": dict(ports=()),
            "MAC mismatch": dict(device_mac="a0:b1:c2:d3:e4:00"),
            "esptool failure": dict(esptool_fail=True),
            "artifact checksum": dict(corrupt_sum=True),
        }
        for name, kw in cases.items():
            with self.subTest(case=name):
                self.setUp()
                r = self.run_block("core-3.3.1", **kw)
                self.assertNotEqual(r.returncode, 0, name)
                self.assertIn("STOP:", r.stdout, name)
                self.assertEqual(self.uploads(), 0, name)
                self.assertFalse(self.marker(), name)
                self.assertNotIn("UPLOAD-OK", r.stdout, name)

    def test_missing_mac_record_stops(self):
        (self.tmp / "mac.txt").unlink()
        r = self.run_block("core-3.3.1")
        self.assertIn("STOP: board MAC does not match", r.stdout)
        self.assertEqual(self.uploads(), 0)

    def test_missing_mac_record_and_unreadable_board_stop(self):
        # An empty record against empty esptool output must not count as a match.
        (self.tmp / "mac.txt").write_text("no address here\n")
        r = self.run_block("core-3.3.1", esptool_fail=True)
        self.assertIn("STOP: board MAC does not match", r.stdout)
        self.assertEqual(self.uploads(), 0)
        self.assertFalse(self.marker())

    def test_failed_preparation_stops_the_upload(self):
        def upload_dir():
            d = self.home / "code/esp32-lab/build/core-3.3.1/upload"
            d.mkdir(parents=True, exist_ok=True)
            return d
        cases = {
            "evidence folder": lambda: (self.tmp / "evidence").write_text("a file, not a folder\n"),
            "stale marker": lambda: ((self.tmp / "evidence/UPLOAD-OK").mkdir(parents=True),
                                     (self.tmp / "evidence/UPLOAD-OK/keep").write_text("x")),
            "fast-reflash reference": lambda: ((upload_dir() / "app_flashed.bin").mkdir(),
                                               (upload_dir() / "app_flashed.bin/keep").write_text("x")),
        }
        for name, prepare in cases.items():
            with self.subTest(case=name):
                self.setUp()
                prepare()
                r = self.run_block("core-3.3.1")
                self.assertNotEqual(r.returncode, 0, name)
                self.assertIn("STOP:", r.stdout, name)
                self.assertEqual(self.uploads(), 0, name)
                self.assertNotEqual(r.stdout.rstrip().splitlines()[-1], "UPLOAD-OK", name)

    def test_failed_upload_is_not_masked_by_tee(self):
        r = self.run_block("core-3.3.1", upload_rc=2)
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(self.uploads(), 1)
        self.assertNotIn("UPLOAD-OK", r.stdout)
        self.assertFalse(self.marker())


class RecordedChecksumsTest(unittest.TestCase):
    """The checksums in the U blocks equal the current build outputs (when built)."""

    def test_recorded_sums_match_build(self):
        build = ROOT / "build"
        if not build.is_dir():
            self.skipTest("build/ not present; run scripts/build-matrix.sh")
        home = os.path.expanduser("~")
        checked = 0
        for env, block in u_blocks().items():
            for digest, path in SUM_LINE.findall(block):
                real = Path(path.replace("$HOME", home, 1))
                if not real.is_file():
                    self.skipTest(f"{real} missing; run scripts/build-matrix.sh")
                self.assertEqual(hashlib.sha256(real.read_bytes()).hexdigest(), digest, f"{env}: {path}")
                checked += 1
        self.assertEqual(checked, 20)


if __name__ == "__main__":
    unittest.main()
