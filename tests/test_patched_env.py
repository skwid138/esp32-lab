"""Tests for scripts/patched_env.py against synthetic git repositories.

No network, no real arduino-esp32 checkout: each test builds a tiny fake fork
with a tag and a fake installed core under a temporary ESP32LAB_CACHE.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import patched_env as pe  # noqa: E402

UPDATER_NULL = "\n".join(
    [
        "bool UpdateClass::begin(size_t size, int command, int ledPin, uint8_t ledOn, const char *label) {",
        "  (void)label;",
        "  p = esp_partition_find_first(ESP_PARTITION_TYPE_DATA, ESP_PARTITION_SUBTYPE_DATA_SPIFFS, NULL);",
        "}",
        "",
    ]
)
UPDATER_FIXED = UPDATER_NULL.replace("  (void)label;\n", "").replace("SPIFFS, NULL)", "SPIFFS, label)")
GIT_PLATFORM = "tools.esptool_py.path={runtime.platform.path}/tools/esptool\ncompiler.sdk.path={tools.esp32-arduino-libs.path}/{build.chip_variant}\nname=ESP32 Arduino\n"
RELEASE_PLATFORM = (
    "tools.esptool_py.path={runtime.tools.esptool_py.path}\n"
    "tools.esptool_py.path.windows={runtime.tools.esptool_py.path}\n"
    "tools.esp32-arduino-libs.path={runtime.tools.{build.chip_variant}-libs.path}\n"
    "compiler.sdk.path={tools.esp32-arduino-libs.path}\n"
    "name=ESP32 Arduino\n"
)


def sh(cwd: Path, *args: str) -> str:
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}
    return subprocess.run(args, cwd=cwd, check=True, capture_output=True, text=True, env=env).stdout


class PatchedEnvTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.cache = self.tmp / "cache"
        self.fork = self.tmp / "fork"
        (self.fork / "libraries/Update/src").mkdir(parents=True)
        (self.fork / "libraries/Update/src/Updater.cpp").write_text(UPDATER_NULL)
        (self.fork / "platform.txt").write_text(GIT_PLATFORM)
        sh(self.fork, "git", "init", "-q", "-b", "master")
        sh(self.fork, "git", "add", ".")
        sh(self.fork, "git", "-c", "commit.gpgsign=false", "commit", "-q", "-m", "release")
        sh(self.fork, "git", "tag", "9.9.9")
        core = self.cache / "arduino/core-9.9.9/data/packages/esp32"
        (core / "hardware/esp32/9.9.9").mkdir(parents=True)
        (core / "hardware/esp32/9.9.9/platform.txt").write_text(RELEASE_PLATFORM)
        (core / "tools/esptool_py/5.0.0").mkdir(parents=True)
        (core / "tools/esp32s3-libs/9.9.9").mkdir(parents=True)

    def make_branch(self, extra_file: bool = False):
        sh(self.fork, "git", "checkout", "-q", "-b", "lab/update-label-fix-9.9.9", "9.9.9")
        (self.fork / "libraries/Update/src/Updater.cpp").write_text(UPDATER_FIXED)
        if extra_file:
            (self.fork / "platform.txt").write_text(GIT_PLATFORM + "# changed\n")
        sh(self.fork, "git", "-c", "commit.gpgsign=false", "commit", "-q", "-am", "fix")
        sh(self.fork, "git", "checkout", "-q", "master")

    def run_env(self, *extra: str) -> tuple[int, dict | None, str]:
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.dict(os.environ, {"ESP32LAB_CACHE": str(self.cache)}), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = pe.main(["9.9.9", "--fork", str(self.fork), *extra])
        text = out.getvalue()
        return rc, (json.loads(text) if text.strip() else None), err.getvalue()

    def test_ready_with_updater_only_branch(self):
        self.make_branch()
        rc, out, err = self.run_env()
        self.assertEqual(rc, 0, err)
        self.assertEqual(out["changed_files"], ["libraries/Update/src/Updater.cpp"])
        self.assertEqual(out["fs_lookups_passing_label"], 1)
        local = (Path(out["worktree"]) / "platform.local.txt").read_text()
        tools = self.cache / "arduino/core-9.9.9/data/packages/esp32/tools"
        self.assertIn(f"tools.esptool_py.path={tools}/esptool_py/5.0.0", local)
        self.assertIn(f"tools.esp32-arduino-libs.path={tools}/{{build.chip_variant}}-libs/9.9.9", local)
        self.assertIn("compiler.sdk.path={tools.esp32-arduino-libs.path}\n", local)
        self.assertNotIn(".windows", local)
        self.assertNotIn("name=", local)
        self.assertTrue((self.cache / "arduino/patched-9.9.9/arduino-cli.yaml").is_file())
        # The fork's own checkout is untouched.
        self.assertEqual(sh(self.fork, "git", "rev-parse", "--abbrev-ref", "HEAD").strip(), "master")
        self.assertEqual((self.fork / "libraries/Update/src/Updater.cpp").read_text(), UPDATER_NULL)

    def test_missing_branch_needs_flag(self):
        rc, _, err = self.run_env()
        self.assertEqual(rc, 1)
        self.assertIn("--create-branch", err)

    def test_branch_touching_other_files_is_refused(self):
        self.make_branch(extra_file=True)
        rc, _, err = self.run_env()
        self.assertEqual(rc, 1)
        self.assertIn("must change only libraries/Update/src/Updater.cpp", err)

    def test_missing_core_is_refused(self):
        shutil.rmtree(self.cache / "arduino/core-9.9.9")
        self.make_branch()
        rc, _, err = self.run_env()
        self.assertEqual(rc, 1)
        self.assertIn("core-9.9.9 is not installed", err)

    def test_ambiguous_tool_versions_are_refused(self):
        (self.cache / "arduino/core-9.9.9/data/packages/esp32/tools/esptool_py/5.1.0").mkdir()
        self.make_branch()
        rc, _, err = self.run_env()
        self.assertEqual(rc, 1)
        self.assertIn("exactly one installed version of tool esptool_py", err)

    def test_dirty_worktree_is_refused(self):
        self.make_branch()
        rc, out, _ = self.run_env()
        self.assertEqual(rc, 0)
        (Path(out["worktree"]) / "libraries/Update/src/Updater.cpp").write_text(UPDATER_NULL)
        rc, _, err = self.run_env()
        self.assertEqual(rc, 1)
        self.assertIn("uncommitted changes", err)

    def test_bad_version_is_usage_error(self):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = pe.main(["latest"])
        self.assertEqual(rc, 2)


if __name__ == "__main__":
    unittest.main()
