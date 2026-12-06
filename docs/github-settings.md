# GitHub settings: owner actions

> **Date:** 2026-12-04. Recommendations only. The agent changed no GitHub settings and added no workflows or Dependabot configuration.
> **Status (2026-12-05)** [V, read-only `gh api`]:
> - the repository is public;
> - CodeQL default setup is configured for `c-cpp` and `python` and runs on pull requests;
> - Dependabot vulnerability alerts are enabled;
> - there is still no `.github/` directory, so no workflows and no `dependabot.yml`.
> **Repository languages so far:** C/C++ (Arduino sketch `.ino`, `repro_core.h`, host test `.cpp`), Python (standard library scripts and tests), Bash (scripts, bats tests). No GitHub Actions workflows, package manifests or submodules.

## CodeQL: default setup, Python plus C/C++ without a build

Owner action, after the first push: Settings → Code security → Code scanning → CodeQL analysis → Edit (default setup). Select:
- **Python**;
- **C/C++**.

Add **GitHub Actions** when the first workflow exists.

Why:
- **C/C++ needs no build in default setup.** It uses build mode `none` for C/C++. GitHub rates that mode's accuracy "Good" (manual builds "Best") and notes that generated code is not analysed [V, GitHub docs "CodeQL code scanning for compiled languages", read 2026-12-04].
- **Coverage.** This covers `repro_core.h` and the host test. The `.ino` sketch is probably not extracted: it is not a C/C++ file extension, and Arduino generates the compiled `.ino.cpp` during the build [I].
- **Tracing the real Arduino cross-build isn't worth it.** It would need an advanced workflow that installs arduino-cli and an Arduino-ESP32 core (about 1.1–2 GB of downloads per core) on every run, for a test sketch.
- **A cheaper upgrade, if deeper C++ analysis is wanted later:** an advanced setup with build mode `manual` that compiles `tests/host/test_repro_core.cpp` with the runner's host compiler, taking seconds.
- **Bash has no CodeQL support.** shellcheck covers it locally through `scripts/run-tests.sh`.

## Dependabot: no configuration yet

- **Nothing to track.** Dependabot supports no ecosystem present here:
  - no Python manifest, since the scripts use the standard library only;
  - no workflows;
  - no submodules;
  - no Arduino, PlatformIO or ESP-IDF ecosystem at all [V: GitHub's supported-ecosystems page, searched 2026-12-04].
- **Core versions are pinned elsewhere.** They live in `scripts/build-matrix.sh` and are installed from Espressif's index; Dependabot cannot watch them.
- **When the first workflow is added,** add `.github/dependabot.yml` with a weekly, grouped `github-actions` entry:

  ```yaml
  version: 2
  updates:
    - package-ecosystem: github-actions
      directory: /
      schedule:
        interval: weekly
      groups:
        actions:
          patterns: ["*"]
  ```

## CI (later, not now)

The host checks in `scripts/run-tests.sh` take about a minute and need no hardware or Arduino toolchain:
- the C++ logic tests;
- Python `unittest`;
- bats;
- shellcheck and shfmt.

They are the natural first workflow once the owner wants CI. Proposing it would be a separate change.
