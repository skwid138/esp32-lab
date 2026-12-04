#!/usr/bin/env python3
"""patched_env.py — set up an override environment with the Updater fix.

Environment patched-<version> compiles a git worktree of the local branch
lab/update-label-fix-<version> (arduino-esp32 fork clone) as the sketchbook
platform hardware/espressif/esp32, using the tools of the installed core
core-<version> read-only. It never modifies the installed core.

Steps:
1. Require core-<version> to be installed (scripts/toolchain.sh install).
2. Require the branch; with --create-branch, create it from tag <version> by
   applying experiments/update-partition-label/patch/update-honour-partition-label.diff.
3. Add a worktree of the branch inside the environment's sketchbook if missing.
4. Verify the branch is the tag plus changes to libraries/Update/src/Updater.cpp only.
5. Write platform.local.txt in the worktree: every platform.txt property that the
   release package rewrites to {runtime.tools.X.path}, with X resolved to the
   installed core's tool directory. This mirrors the release's own platform.txt.
6. Write the environment's arduino-cli.yaml (scripts/toolchain.sh config).

Prints JSON ("version": 1). Exit codes: 0 ready, 1 precondition failed,
2 usage, 3 missing dependency.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
PATCH = REPO / "experiments/update-partition-label/patch/update-honour-partition-label.diff"
CHANGED_FILE = "libraries/Update/src/Updater.cpp"
RUNTIME_TOOL = re.compile(r"\{runtime\.tools\.(\{build\.chip_variant\}-libs|[A-Za-z0-9_.-]+?)\.path\}")
COMMIT_MESSAGE = """fix(update): honour the partition label for file system updates

Pass label to every file system lookup in UpdateClass::begin() and drop
(void)label. Local lab branch for hardware validation; not submitted.
"""


class Precondition(Exception):
    pass


def git(repo: Path, *args: str, check: bool = True) -> str:
    r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True)
    if check and r.returncode != 0:
        raise Precondition(f"git {' '.join(args)} failed: {r.stderr.strip()}")
    return r.stdout.strip()


def cache_root() -> Path:
    return Path(os.environ.get("ESP32LAB_CACHE", str(Path.home() / ".cache/esp32-lab")))


def single_version_dir(tools: Path, name: str) -> Path:
    versions = sorted(p for p in (tools / name).iterdir() if p.is_dir()) if (tools / name).is_dir() else []
    if len(versions) != 1:
        raise Precondition(f"expected exactly one installed version of tool {name}, found {len(versions)}")
    return versions[0]


def local_overrides(release_platform: Path, worktree_platform: Path, tools: Path, version: str) -> list[str]:
    """Release platform.txt lines that differ from the worktree's and use runtime.tools."""
    def props(path: Path) -> dict[str, str]:
        out = {}
        for line in path.read_text().splitlines():
            if line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            out[key.strip()] = value.strip()
        return out

    release, worktree = props(release_platform), props(worktree_platform)
    lines = []
    for key, value in release.items():
        if key.endswith(".windows") or worktree.get(key) == value:
            continue
        if not RUNTIME_TOOL.search(value) and key != "compiler.sdk.path":
            continue

        def resolve(m: re.Match) -> str:
            name = m.group(1)
            if name == "{build.chip_variant}-libs":
                # Per-chip library packages are versioned like the core itself.
                return str(tools / "{build.chip_variant}-libs" / version)
            return str(single_version_dir(tools, name))

        lines.append(f"{key}={RUNTIME_TOOL.sub(resolve, value)}")
    return lines


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Set up environment patched-<version>: the Updater fix as a sketchbook platform override.",
        epilog="Exit codes: 0 ready, 1 precondition failed, 2 usage, 3 missing dependency.",
    )
    parser.add_argument("version", help="affected release tag, e.g. 3.3.13")
    parser.add_argument("--fork", type=Path, default=Path.home() / "code/arduino-esp32", help="arduino-esp32 clone (default ~/code/arduino-esp32)")
    parser.add_argument("--create-branch", action="store_true", help="create lab/update-label-fix-<version> from the tag if it is missing (a local git write)")
    args = parser.parse_args(argv)

    if not re.fullmatch(r"\d+\.\d+\.\d+", args.version):
        print("usage: version must look like 3.3.13", file=sys.stderr)
        return 2
    if shutil.which("git") is None:
        print("missing dependency: git", file=sys.stderr)
        return 3

    version = args.version
    branch = f"lab/update-label-fix-{version}"
    env_root = cache_root() / "arduino" / f"patched-{version}"
    worktree = env_root / "user/hardware/espressif/esp32"
    core_data = cache_root() / "arduino" / f"core-{version}" / "data/packages/esp32"
    release = core_data / "hardware/esp32" / version
    tools = core_data / "tools"

    try:
        if not (release / "platform.txt").is_file():
            raise Precondition(f"core-{version} is not installed; run scripts/toolchain.sh install {version}")
        if not (args.fork / ".git").exists():
            raise Precondition(f"no git clone at {args.fork}")
        tag_commit = git(args.fork, "rev-parse", f"refs/tags/{version}^{{commit}}")

        branch_exists = git(args.fork, "rev-parse", "--verify", "--quiet", f"refs/heads/{branch}", check=False) != ""
        created = False
        if not branch_exists and not args.create_branch:
            raise Precondition(f"branch {branch} is missing; rerun with --create-branch")
        if not worktree.exists():
            worktree.parent.mkdir(parents=True, exist_ok=True)
            if branch_exists:
                git(args.fork, "worktree", "add", str(worktree), branch)
            else:
                git(args.fork, "worktree", "add", "-b", branch, str(worktree), f"refs/tags/{version}")
                git(worktree, "apply", "--index", str(PATCH))
                git(worktree, "commit", "-q", "-m", COMMIT_MESSAGE)
                created = True
        elif git(worktree, "rev-parse", "--abbrev-ref", "HEAD") != branch:
            raise Precondition(f"{worktree} is not a worktree of {branch}")

        if git(worktree, "status", "--porcelain", "--untracked-files=no"):
            raise Precondition(f"{worktree} has uncommitted changes to tracked files")
        if git(worktree, "merge-base", "HEAD", tag_commit) != tag_commit:
            raise Precondition(f"{branch} does not contain tag {version}")
        changed = git(worktree, "diff", "--name-only", tag_commit, "HEAD").splitlines()
        if changed != [CHANGED_FILE]:
            raise Precondition(f"{branch} must change only {CHANGED_FILE} relative to {version}, changes: {changed}")
        updater = (worktree / CHANGED_FILE).read_text()
        lookups = len(re.findall(r"esp_partition_find_first\(ESP_PARTITION_TYPE_DATA, ESP_PARTITION_SUBTYPE_DATA_[A-Z]+, label\)", updater))

        overrides = local_overrides(release / "platform.txt", worktree / "platform.txt", tools, version)
        header = [
            "# Generated by esp32-lab scripts/patched_env.py. Not part of the branch.",
            f"# Uses the tools of the installed esp32:esp32@{version} read-only, the way",
            "# that release's platform.txt resolves {runtime.tools.*} paths.",
        ]
        (worktree / "platform.local.txt").write_text("\n".join(header + overrides) + "\n")

        r = subprocess.run([str(REPO / "scripts/toolchain.sh"), "config", f"patched-{version}"], capture_output=True, text=True)
        if r.returncode != 0:
            raise Precondition(f"toolchain.sh config failed: {r.stderr.strip()}")
    except Precondition as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    json.dump(
        {
            "version": 1,
            "env": f"patched-{version}",
            "branch": branch,
            "branch_created": created,
            "head": git(worktree, "rev-parse", "HEAD"),
            "tag": version,
            "tag_commit": tag_commit,
            "changed_files": changed,
            "fs_lookups_passing_label": lookups,
            "worktree": str(worktree),
            "platform_local_txt": overrides,
            "fqbn_vendor": "espressif:esp32",
        },
        sys.stdout,
        indent=2,
    )
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
