# CONTEXT.md: domain glossary

Glossary only. One-sentence definitions; no status, specs or notes.

## Language

**Core** (Arduino-ESP32 core): an Espressif Arduino board package release (`esp32:esp32@<version>`) installed from the official package index.

**Isolated environment**: one Arduino CLI configuration with its own data, download-cache, sketchbook and build-cache directories, holding exactly one core (or one override) and nothing from the global Arduino settings.

**Override environment**: an isolated environment whose sketchbook `hardware/espressif/esp32` is a git worktree of a local arduino-esp32 branch, compiled with the tools of the matching installed core.

**Control build**: a build against a release that predates the regression (3.3.1), expected to honour the partition label.

**Affected release**: an Arduino-ESP32 release whose `Update.begin()` ignores its `label` argument for file system commands (3.3.2 and later at the time of writing).

**Patched build**: a build against an override environment carrying the proposed `Updater.cpp` fix on top of an affected release's tag.

**Test layout**: the experiment's `partitions.csv`, whose only file system partitions are the disposable **test partitions** `first`, `second` (SPIFFS), `fat` (FAT) and `littlefs` (LittleFS).

**Case**: one `Update.begin()` call with a given command and label, run from a verified-erased state and reported on one `RESULT` line.

**OTA file system command**: the command value ArduinoOTA passes to `Update.begin()` for a file system (`espota -s`) upload: `U_FLASHFS` from 3.3.2, `U_SPIFFS` (the same value, 100) in 3.3.1.

**Verdict**: the classification of a case from observed facts: setup failure, update failure, wrong partition, correct partition, or an anomaly.

**Label contract**: the documented behaviour that a non-NULL `label` selects the partition with that label; for an unmatched label the experiment expects `UPDATE_ERROR_NO_PARTITION` (the owner's preferred policy, pending maintainers).

**Run token**: the exact serial line the sketch waits for before it erases anything, so that uploading and running are separate operations.

**Read-back**: a read-only `esptool read-flash` of defined flash ranges after a run, compared on the host against the sketch's own report.

**Private backup**: a verified full-flash image of a board taken before its first write, stored outside Git.

## Relationships

- A **core** is installed into exactly one **isolated environment**; an **override environment** borrows the tools of one installed core without modifying it.
- A **patched build** and its **affected release** share a tag and differ only by the fix.
- Each **case** writes at most one **test partition**; its **verdict** compares where the pattern landed with the **label contract**.
- A **read-back** checks the final state left by the last **case** against the sketch's `STATE` lines.

## Example dialogue

> "Did 3.3.13 fail the regression case?" "Yes: `spiffs_label_second` returned success but its verdict was wrong partition: the pattern landed in `first`."
>
> "Is the patched build hardware-validated?" "Only once a board run's `RESULT` lines and read-back agree; a clean compile is automatic validation only."

## Flagged ambiguities

- "Patched" means the proposed fix on a recorded tag, not upstream `master`.
- "Erase" in a hardware approval names the sketch's runtime erase of the test partitions, the upload's overwrite of bootloader, partition table and app, or both; approvals name which.
