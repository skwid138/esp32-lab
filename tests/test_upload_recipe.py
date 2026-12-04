"""Tests for scripts/upload_recipe.py with synthetic --show-properties output."""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import upload_recipe as ur  # noqa: E402

ARGS = (
    '--chip esp32s3 --port "{{serial.port}}" --baud 230400  --before default-reset --after hard-reset write-flash {erase} -z '
    '--flash-mode keep --flash-freq keep --flash-size keep 0x0 "{d}/s.ino.bootloader.bin" 0x8000 "{d}/s.ino.partitions.bin" '
    '0xe000 "{p}/tools/partitions/boot_app0.bin" 0x10000 "{d}/s.ino.bin" '
)


class UploadRecipeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.up = self.tmp / "upload"
        self.plat = self.tmp / "platform"
        (self.plat / "tools/partitions").mkdir(parents=True)
        self.up.mkdir()
        for name, data in [("s.ino.bootloader.bin", b"boot"), ("s.ino.partitions.bin", b"table"), ("s.ino.bin", b"app")]:
            (self.up / name).write_bytes(data)
        (self.plat / "tools/partitions/boot_app0.bin").write_bytes(b"otadata")

    def props(self, flasher: bool, erase: str = "", erase_cmd: str = "") -> Path:
        lines = [
            "upload.tool=esptool_py",
            "upload.tool.default=esptool_py",
            "upload.speed=230400",
            f"upload.erase_cmd={erase_cmd}",
            f"tools.esptool_py.path={self.tmp}/tools/esptool_py/5.3.1",
            "tools.esptool_py.cmd=esptool",
            "tools.esptool_py.upload.pattern_args=" + ARGS.format(d=self.up, p=self.plat, erase=erase),
        ]
        if flasher:
            lines += [
                f'tools.esptool_py.upload.flash_prefix=python3 "{self.plat}/tools/flasher.py"',
                f'tools.esptool_py.upload.pattern={{upload.flash_prefix}} --esptool "{{path}}/{{cmd}}" --build-dir "{self.up}" {{upload.pattern_args}}',
            ]
        else:
            lines.append('tools.esptool_py.upload.pattern="{path}/{cmd}" {upload.pattern_args}')
        p = self.tmp / "props.txt"
        p.write_text("\n".join(lines) + "\n")
        return p

    def run_main(self, *argv: str) -> tuple[int, dict | None]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = ur.main(list(argv))
        return rc, (json.loads(out.getvalue()) if out.getvalue().strip() else None)

    def test_direct_recipe_lists_all_four_images(self):
        sums = self.tmp / "SHA256SUMS"
        rc, out = self.run_main(str(self.props(flasher=False)), "--port", "/dev/cu.test", "--sums-out", str(sums))
        self.assertEqual(rc, 0, out["problems"])
        self.assertFalse(out["uses_flasher_wrapper"])
        self.assertEqual([i["offset"] for i in out["images"]], ["0x0", "0x8000", "0xe000", "0x10000"])
        self.assertTrue(out["images"][2]["path"].endswith("tools/partitions/boot_app0.bin"))
        self.assertEqual(out["images"][2]["sha256"], hashlib.sha256(b"otadata").hexdigest())
        self.assertEqual((out["baud"], out["chip"], out["after"]), ("230400", "esp32s3", "hard-reset"))
        self.assertEqual((out["flash_mode"], out["flash_freq"], out["flash_size"]), ("keep", "keep", "keep"))
        self.assertIn("/dev/cu.test", out["command"])
        self.assertFalse(out["erase_all"])
        lines = sums.read_text().splitlines()
        self.assertEqual(len(lines), 4)
        self.assertTrue(all(line.split("  ", 1)[1].startswith("/") for line in lines))

    def test_flasher_recipe_is_detected_and_expanded(self):
        rc, out = self.run_main(str(self.props(flasher=True)))
        self.assertEqual(rc, 0, out["problems"])
        self.assertTrue(out["uses_flasher_wrapper"])
        self.assertEqual(out["command"][0], "python3")
        self.assertTrue(out["esptool"].endswith("esptool_py/5.3.1/esptool"))
        self.assertEqual(out["unresolved_placeholders"], [])
        self.assertEqual(len(out["images"]), 4)

    def test_missing_image_fails_and_writes_no_sums(self):
        (self.plat / "tools/partitions/boot_app0.bin").unlink()
        sums = self.tmp / "SHA256SUMS"
        rc, out = self.run_main(str(self.props(flasher=False)), "--sums-out", str(sums))
        self.assertEqual(rc, 1)
        self.assertTrue(any("missing image" in p and "boot_app0.bin" in p for p in out["problems"]))
        self.assertFalse(sums.exists())

    def test_chip_erase_is_flagged(self):
        rc, out = self.run_main(str(self.props(flasher=False, erase="-e")))
        self.assertEqual(rc, 1)
        self.assertTrue(out["erase_all"])
        rc, out = self.run_main(str(self.props(flasher=False, erase_cmd="-e")))
        self.assertEqual(rc, 1)
        self.assertIn("the upload recipe erases the whole chip", out["problems"])

    def test_missing_pattern_is_usage_error(self):
        p = self.tmp / "empty.txt"
        p.write_text("upload.tool=esptool_py\n")
        rc, _ = self.run_main(str(p))
        self.assertEqual(rc, 2)


if __name__ == "__main__":
    unittest.main()
