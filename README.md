# esp32-lab

Small, reproducible ESP32 firmware experiments on disposable development boards.

Each experiment keeps its portable source, synthetic fixtures, host checks and sanitized findings here. Toolchains, build outputs, backups and raw device evidence stay out of Git (see [CLAUDE.md](CLAUDE.md) and [private/README.md](private/README.md)).

## Experiments

### `update-partition-label`

Hardware reproduction of an Arduino-ESP32 regression. From 3.3.2, `Update.begin()` ignores its `label` argument for file system updates. The command alone picks the partition: the first one its subtype search finds (for `U_FLASHFS`, the first SPIFFS, then FAT, then LittleFS partition). `ArduinoOTA.setPartitionLabel()` relies on that label, so from the source it is expected to have no effect. See [experiments/update-partition-label/](experiments/update-partition-label/) and the [hardware results](docs/update-partition-label-results.md).

| State | Status |
|---|---|
| Implemented | Reproduction sketch with fail-closed layout guard, test layout, host checks, isolated toolchains (3.3.1, 3.3.2, 3.3.13, 4.0.0), patched 3.3.13 override, hardware procedure |
| Automatically validated | All five variants build reproducibly. Each core's upload recipe was resolved, and all four upload images are checksummed. Host tests pass (56 C++ checks, 41 Python tests, 28 bats tests), including sandboxed runs of the owner upload blocks. Targeted mutation checks. See [PROVENANCE.md](experiments/update-partition-label/PROVENANCE.md) |
| Hardware-validated | **Yes, on one board** (Heltec WiFi LoRa 32 V3, 2026-12-04, owner-run per the [procedure](docs/update-partition-label-hardware-procedure.md)). The regression reproduced on 3.3.2, 3.3.13 and 4.0.0: labelled `U_SPIFFS` and `U_FLASHFS` requests, made as direct `Update.begin()` calls, all wrote the first SPIFFS partition. The 3.3.1 control honours the label. The patched 3.3.13 build passes all 11 cases. Every run's independent read-back was consistent, and the board's original firmware was restored and verified. Not run: the fix on 4.0.0 or `master` (same `Updater.cpp`, inferred), an ArduinoOTA network transfer, dedicated `U_FATFS`, other chips. See [results](docs/update-partition-label-results.md) |

## Layout

```text
experiments/<name>/   portable sketch(es), partitions.csv, PROVENANCE.md, experiment README
scripts/              host tooling: isolated toolchains, builds, partition and read-back checks
tests/                bats and unittest suites, host C++ tests for sketch logic
docs/                 hardware procedures and validated findings
private/              ignored: backups, raw serial logs, read-backs (README only is tracked)
.project-plans/       ignored: local plans and private research
```

## Quick start (host only)

```sh
scripts/toolchain.sh install 3.3.1
scripts/toolchain.sh install 3.3.2
scripts/toolchain.sh install 3.3.13
scripts/toolchain.sh install 4.0.0
scripts/patched_env.py 3.3.13 --create-branch
scripts/toolchain.sh cli patched-3.3.13 -- core update-index
scripts/build-matrix.sh > build/matrix.json
scripts/run-tests.sh
```

Toolchains live in `~/.cache/esp32-lab` (override with `ESP32LAB_CACHE`). Builds go to `build/`. Neither touches a device.

## Repository settings

Owner actions for CodeQL and Dependabot: [docs/github-settings.md](docs/github-settings.md). License: MIT ([LICENSE](LICENSE)).

## Boards

| Board | Chip | Flash | Console | Role |
|---|---|---|---|---|
| Heltec WiFi LoRa 32 V3 | ESP32-S3 (QFN56) rev v0.2 | 8 MB | CP2102 USB-UART (UART0) | Disposable test board; a private verified full-flash backup exists and was restored after the 2026-12-04 runs |
