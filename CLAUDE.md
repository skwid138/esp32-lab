# CLAUDE.md: agent instructions for esp32-lab

A general-purpose ESP32 engineering lab: small, reproducible firmware experiments on disposable development boards.

Start here:
- [README.md](README.md): status, validation table, layout.
- [CONTEXT.md](CONTEXT.md): domain glossary. Use its terms.
- Open GitHub issues: approved scope.
- On the owner's machine, `.project-plans/` (git-ignored): plans and private research.

This is not a Cardputer worktree, not a product repository for one board, and not an arduino-esp32 fork.
- Cardputer work lives in `~/code/cardputer-lab`. Don't change it from here. Reuse its tools only by reading them.
- The owner's arduino-esp32 fork clone is `~/code/arduino-esp32`. Local `lab/*` branches and worktrees are allowed for patched builds. `master` stays a clean upstream mirror. Never push from it.

## Roles

The owner decides direction. The agent owns engineering execution of **approved** work. Propose new experiments or material scope changes before building them. Within approved work, proceed without asking about ordinary implementation details. Scale process to the consequence of failure.

## Hardware boundaries (explicit owner approval every time)

- **Every flash write, erase or upload needs explicit owner approval for that one operation.** That covers:
  - `arduino-cli upload`;
  - `esptool write-flash`, `erase-flash` and `erase-region`;
  - starting a sketch run that erases or writes flash at runtime.

  An approval never carries over to a retry, a rollback or the next variant.
- **Never touch eFuses, flash encryption or secure boot.** No `espefuse` writes, no `--encrypt`, no secure-boot or flash-encryption build options. These are non-goals, not approval items. Every board stays recoverable through its download mode.
- **Only one board is connected** during device operations.
- **Re-verify the port before every device operation.** Identify the board with a read-only command (chip, flash size, USB adapter). Never assume a port path survives a reconnection.
- **Before the first write to a board**, a verified private full-flash backup of that board exists, with its SHA-256 recorded outside Git.
- **No RF.** Experiments here don't transmit. A sketch that enables Wi-Fi, Bluetooth or a LoRa radio needs separate approval after band, antenna and region are checked.
- **Stop on surprises.** If a precondition fails or a result changes the risk, stop before writing and report. Never retry or roll back a destructive step automatically.
- **Agents don't access serial ports or devices** unless the owner delegates a named operation. Prepare the commands; the owner runs them.

## Publication

- `origin` is public. The owner confirmed the publication scope on 2026-12-04:
  - project scaffolding and conventions;
  - portable experiment source and tests;
  - synthetic fixtures;
  - build, inspection and verification scripts;
  - toolchain and dependency pins;
  - sanitized findings and documentation.
- Within that scope, normal branches, atomic commits, pushes, issues and PRs in this repository are authorized, under the conventions and approval boundaries here.
- No upstream issues, comments, PRs, forks or posts without separate approval.
- No GitHub settings changes, CI workflows or new repositories without approval.

## Privacy (origin is public)

- Never commit:
  - MAC addresses, chip unique IDs or USB adapter serial numbers;
  - keys, credentials, Wi-Fi details;
  - Meshtastic or MeshCore configuration, exports, channels, messages or node data;
  - GPS tracks or other personal data;
  - flash images, flash read-backs or raw serial logs;
  - personal paths or private backup references;
  - firmware binaries, build outputs or toolchain caches;
  - private research, plans, upstream issue drafts or confidential findings.

  That covers code, docs, fixtures, issues, PR bodies and review artifacts.
- Private material goes in `private/` (ignored; see [private/README.md](private/README.md)) or outside the repository. Tracked findings are sanitized summaries: `RESULT` lines, checksums of synthetic data, versions.
- Upstream-facing content (repro sketches, patches, issue text) carries no device identifiers, lab context, local paths or unrelated findings.
- Inspect the staged diff before every commit. Use synthetic fixtures only.

## Evidence

- Label material technical claims:
  - **[V]** verified against a cited primary source;
  - **[S]** secondary or community source;
  - **[I]** inference;
  - **[HW]** needs physical validation;
  - **[?]** unresolved.

  Cite URLs or files with versions or commit SHAs and a date. Earlier conversations are not evidence.
- Keep three states apart in every report, issue and PR:
  - **implemented**;
  - **automatically validated** (host tests, compilation, static checks);
  - **hardware-validated** (observed on a board, with the owner).

  A successful build is evidence about the build, not the device. Never claim a physical result from compilation or simulation.

## Toolchains and builds

- Use isolated Arduino CLI environments, one per core version, through `scripts/toolchain.sh`. Never use or modify the global `~/Library/Arduino15`, `~/Documents/Arduino` or PlatformIO settings.
- Install cores only from Espressif's official index: https://espressif.github.io/arduino-esp32/package_esp32_index.json
- Never modify installed packages. Patched builds use a git worktree as a sketchbook `hardware/` override with the matching installed tools.
- Record provenance in the experiment's `PROVENANCE.md`: CLI version, core and toolchain versions, board options, source revisions, artifact SHA-256s.

## Planning and documentation

- Local plans go in `.project-plans/` (git-ignored), named `yyyy-mm-dd_descriptive-kebab-name.md` with the creation date. Research goes in `research/`, finished or superseded plans in `archive/`.
- `CONTEXT.md` is a glossary only: one-sentence definitions, no status.
- Status and validation state go in `README.md`. Validated findings and hardware procedures go in `docs/`.
- Preserve reproducible research in Git with provenance, exact commands and limitations. Caches (`~/.cache/esp32-lab`, `build/`) are disposable.

## Scripts and tooling

- Read the owner's conventions before writing a substantial script: `~/code/scripts/docs/{CONVENTIONS,EXIT-CODES,ADDING-A-SCRIPT}.md`.
- Reference repos are read-only: `~/code/scripts`, `~/code/ai-dev-bootstrap-mac`, `~/code/cardputer-lab`.
- **CLI contract:**
  - `-h/--help` prints to stdout and exits 0.
  - Machine output is JSON on stdout with top-level `"version": 1`. Logs and errors go to stderr.
  - Exit codes: 0 success, 1 soft "no", 2 usage, 3 missing dependency, 4 unauthenticated, 5 upstream failure.
  - Commands are read-only by default. A device write needs an explicit off-by-default flag and offers a dry run.
- **Shell:** `#!/usr/bin/env bash`, `set -uo pipefail` (not `-e`), bash 3.2-portable, `shfmt -i 2 -ci`, shellcheck, bats.
- **Python:** standard library only unless a dependency is approved; tests use `unittest`.
- Command blocks for the owner to paste must be zsh-safe: no inline comments, no word-split variables, absolute paths.

## Engineering

- Keep hardware access behind narrow interfaces so the logic is testable on the host. In sketches, put pure logic in a header the host tests compile.
- Use TDD for understood behavior. Test failure paths, especially for anything that erases or classifies flash.
- Targeted mutation checks for fail-closed guards and result classification: break each guard in a scratch copy and confirm a test fails. Report the results.
- Comments explain *why*: hardware behavior, timing, constraints.

## Git workflow

- Conventional Commits, small and atomic.
- Branch from `main` as `<type>/<issue>-<slug>`, or `<type>/<slug>` when no issue fits. The initial scaffold was committed directly to `main` before publication.
- Never override `core.hooksPath` or use `--no-verify`. No force pushes or history rewrites of published branches.
- Link PRs with `Closes #N` only when merging fully satisfies the issue; otherwise `Refs #N`. Don't close hardware-dependent issues because code builds.

## Review

Risk-based. Routine changes get a self-review. Anything that erases flash, decides a hardware procedure or feeds an upstream report gets an independent, adversarial review with distinct lenses. Verify each finding before acting on it.
