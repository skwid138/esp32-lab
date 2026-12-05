# Results: update-partition-label on a Heltec WiFi LoRa 32 V3

> **Run:** 2026-12-04, by the owner, on one Heltec WiFi LoRa 32 V3: ESP32-S3 (QFN56) revision v0.2, 8 MB embedded flash. Each upload, each run and the restore was a separate owner approval ([procedure](update-partition-label-hardware-procedure.md)).
> **Written up from** the sanitized run summaries only: `parse_serial_log.py` output (`INFO`, `RESULT`, `STATE`, `DONE`), `verify_readback.py` JSON, and esptool's write and verify verdicts. Raw captures, flash read-backs and the board's backup stay private, outside Git.
> **Labels:**
> - **[V hw]** observed on the board; the primary record is the private run capture summarised here;
> - **[V]** verified against a cited source or command;
> - **[I]** inference;
> - **[?]** unresolved.
>
> **Design, cases and predictions:** [experiment README](../experiments/update-partition-label/README.md). **Builds:** [PROVENANCE.md](../experiments/update-partition-label/PROVENANCE.md).

## Summary

- **Regression reproduced** [V hw]. On 3.3.2, 3.3.13 and 4.0.0, `Update.begin()` ignored its `label` for every file system command. Requests for `second`, `fat` and `littlefs`, and labels that match nothing, all wrote `first`. `begin()`, `write()` and `end()` reported success, with error 0.
- **Control** [V hw]. 3.3.1 honoured the label: it wrote `second` when asked, both through `U_SPIFFS` and through command 100, the value ArduinoOTA uses. Unmatched labels fell back to the FAT partition `fat`.
- **Fix validated on 3.3.13** [V hw]. The patched build passed all 11 cases. Unmatched labels were rejected before any write, with `UPDATE_ERROR_NO_PARTITION` (10).
- **Predictions held.** Every cell matched the source-based prediction in the experiment README.
- **Independent read-back** after every run agreed with the sketch's own report.
- **Recovery validated.** The board's original full-flash backup was written back and verified, and the original firmware booted.

## Validation states

| State | Status |
|---|---|
| Implemented | Sketch, test layout, host checks, five builds, hardware procedure. The runs changed none of them |
| Automatically validated | Host tests and reproducible builds; see [PROVENANCE.md](../experiments/update-partition-label/PROVENANCE.md) |
| Hardware-validated | All five variants on one board, 2026-12-04. Each run completed (`aborted=0`) and each read-back was consistent. The restore procedure on the same board |
| Not hardware-validated | The fix on 4.0.0 or `master` (inferred from the byte-identical `Updater.cpp`). ArduinoOTA over a network (case 10 calls `Update.begin()` with the same command value). Other chips and flash sizes |

## Tested variants

| Variant | Installed package | Runtime-reported core (`INFO core=`) | ESP-IDF (`INFO idf=`) | OTA file system command | `DONE` |
|---|---|---|---|---|---|
| core-3.3.1 (control) | 3.3.1 | **3.3.0** (see version notes) | v5.5.1-1-g129cd0d247 | `U_SPIFFS` = 100 | `ran=8 skipped=3 pass=5 fail=3` |
| core-3.3.2 | 3.3.2 | 3.3.2 | v5.5.1-255-g07e9bf4970 | `U_FLASHFS` = 100 | `ran=11 skipped=0 pass=4 fail=7` |
| core-3.3.13 | 3.3.13 | 3.3.13 | v5.5.6-436-ga45de8ccca1 | `U_FLASHFS` = 100 | `ran=11 skipped=0 pass=4 fail=7` |
| patched-3.3.13 | tag 3.3.13 plus the [patch](../experiments/update-partition-label/patch/update-honour-partition-label.diff), local branch `lab/update-label-fix-3.3.13` at `93209168a` (unpublished) | 3.3.13 | v5.5.6-436-ga45de8ccca1 | `U_FLASHFS` = 100 | `ran=11 skipped=0 pass=11 fail=0` |
| core-4.0.0 | 4.0.0 | 4.0.0 | v6.1.1-dirty | `U_FLASHFS` = 100 | `ran=11 skipped=0 pass=4 fail=7` |

Every run printed `chip=ESP32-S3 chip_rev=2 flash_bytes=8388608`, started exactly one run and ended with `aborted=0` [V hw].

**Version notes:**
- **3.3.1 reports 3.3.0.** The installed package is 3.3.1, but upstream tag `3.3.1` sets `ESP_ARDUINO_VERSION_PATCH 0`, so the runtime macro reports 3.3.0 [V source]. The owner accepted this exception, and the control was not rebuilt. In this document "3.3.1" always means the installed package. The read-back check for this variant expected the runtime value 3.3.0.
- **ESP-IDF strings** are what each core's precompiled libraries report at runtime. They agree with the IDF releases recorded in PROVENANCE.md (5.5.1, 5.5.1, 5.5.6, 6.1.1). The `-dirty` suffix on 4.0.0 comes from upstream's library build [I]: the installed tree's digest was unchanged by the builds (PROVENANCE.md).
- **The patched build reports 3.3.13**, like the unpatched 3.3.13 build. It is identified by its app image instead:
  - the upload gate checked the app's SHA-256 against PROVENANCE.md before writing;
  - `verify-flash` matched the patched app before and after the run.

## Results per case

Each cell is the partition the case's pattern landed in (`wrote=`).

| # | Case | Command | Label | Contract | 3.3.1 | 3.3.2 | 3.3.13 | 4.0.0 | Patched 3.3.13 |
|---|---|---|---|---|---|---|---|---|---|
| 1 | spiffs_nolabel | `U_SPIFFS` | — | first | first | first | first | first | first |
| 2 | spiffs_label_first | `U_SPIFFS` | first | first | first | first | first | first | first |
| 3 | otafs_nolabel | OTA FS (100) | — | first | first | first | first | first | first |
| 4 | littlefs_label_littlefs | `U_LITTLEFS` | littlefs | littlefs | skipped | littlefs | littlefs | littlefs | littlefs |
| 5 | flashfs_label_littlefs | `U_FLASHFS` | littlefs | littlefs | skipped | **first** | **first** | **first** | littlefs |
| 6 | flashfs_label_fat | `U_FLASHFS` | fat | fat | skipped | **first** | **first** | **first** | fat |
| 7 | spiffs_label_missing | `U_SPIFFS` | missing | reject | **fat** | **first** | **first** | **first** | rejected, err 10 |
| 8 | spiffs_label_wrong_subtype | `U_SPIFFS` | littlefs | reject | **fat** | **first** | **first** | **first** | rejected, err 10 |
| 9 | otafs_label_missing | OTA FS (100) | missing | reject | **fat** | **first** | **first** | **first** | rejected, err 10 |
| 10 | otafs_label_second | OTA FS (100) | second | second | second | **first** | **first** | **first** | second |
| 11 | spiffs_label_second | `U_SPIFFS` | second | second | second | **first** | **first** | **first** | second |

How to read the table:
- **Plain partition name:** `CORRECT_PARTITION`, `pass=1`.
- **Bold:** `WRONG_PARTITION`, `pass=0`. The update reported success every time: `begin=1 write=4096 end=1 err=0`.
- **"rejected, err 10":** `UPDATE_FAIL` with `begin=0 write=0 end=0 err=10 wrote=none`. The label contract counts this as a pass.
- **"skipped":** `SKIPPED`, `reason=command_not_in_core`.
- **Command values** [V hw, `cmd_value`]:
  - `U_SPIFFS` is 100 in 3.3.1 and 101 from 3.3.2;
  - `U_LITTLEFS` is 103;
  - `U_FLASHFS`, and so the OTA FS command, is 100.
- **No collateral writes:** every case in every run reported `other=0`, so no test partition other than the one in `wrote=` changed.

**What the matrix shows:**
- **From 3.3.2 every file system request lands in `first`,** whatever the label and the command. Two cases show it most directly:
  - case 10, the ArduinoOTA path (command 100 with label `second`);
  - case 11, the direct `U_SPIFFS` call.
- **Cases 1–4 pass on the affected releases only by coincidence:** they pass no label, or a label that names the first partition of its type. They are positive controls, not discriminating cases.
- **3.3.1 falls back to `fat` for unmatched labels** (cases 7–9), with success reported. Case 8 included: its label names an existing partition, but of another subtype. This bears on the maintainers' choice between failing and falling back.
- **The patch** sends every label to its partition, across subtypes for `U_FLASHFS` (cases 5, 6 and 10). It rejects unmatched labels in `begin()`, before anything is written.

### Verdicts that occurred

| Verdict | Meaning | Occurred in |
|---|---|---|
| `CORRECT_PARTITION` | the update succeeded and the pattern is only in the expected partition | every pass except patched cases 7–9 |
| `WRONG_PARTITION` | the update succeeded but the pattern is only in another partition; any write counts when rejection is expected | 3.3.1 cases 7–9; 3.3.2, 3.3.13 and 4.0.0 cases 5–11 |
| `UPDATE_FAIL` | begin, write or end failed and nothing was written (`err` says why) | patched cases 7–9 (`err=10`) |
| `SKIPPED` | the command doesn't exist in this core | 3.3.1 cases 4–6 |

None of the anomaly verdicts occurred in any run: `UPDATE_FAIL_WITH_WRITE`, `NO_WRITE`, `MULTIPLE_WRITES`, `UNEXPECTED_CONTENT` or `SETUP_FAIL`. The full list is in the [experiment README](../experiments/update-partition-label/README.md#output-format).

### The Updater's own log

The builds use Core Debug Level "Debug" [V hw]:
- **3.3.2, 3.3.13 and 4.0.0:** the Updater's `log_d` named `first` for each of the five `U_SPIFFS` cases and each of the five `U_FLASHFS` cases, and `littlefs` for case 4.
- **Patched build:** it named the requested partition in every successful case and logged no partition for the rejected ones.
- **3.3.1:** its `U_SPIFFS` branch has no such log.

`parse_serial_log.py` drops these lines. This cross-check was counted from the private captures and is summarised here, not copied.

## Method

Variants ran in the order 3.3.1, 3.3.2, 3.3.13, patched 3.3.13, 4.0.0 ([procedure §2](update-partition-label-hardware-procedure.md#2-order)). Each variant had five steps:
1. **Upload (U)** [V hw]:
   - **Gate:** checked the port, the board's identity and the four images' SHA-256 against PROVENANCE.md.
   - **Write:** the core's own resolved upload recipe ([PROVENANCE.md](../experiments/update-partition-label/PROVENANCE.md#upload-recipe-resolved-per-core)). esptool wrote exactly the four planned images, each reported "Hash of data verified": bootloader at 0x0, partition table at 0x8000, `boot_app0.bin` at 0xE000, app at 0x10000.
   - **Sizes:** the written sizes equal the artifact sizes in PROVENANCE.md. There was no chip erase.
2. **Verify before the run** [V hw]: a separate `esptool verify-flash` of all four images matched every digest.
3. **Boot check (B)** [V hw]: `INFO` reported the expected runtime core, chip and flash size, and the layout guard accepted the running table.
4. **Run (R)** [V hw]:
   - the run token started one run of 11 cases;
   - each case erased and verified all four test partitions, ran `Update.begin()`, `write()` and `end(true)` with a 4 KiB pattern unique to the case, then read all four partitions back in full.
5. **Read-back (V)** [V hw]:
   - `esptool read-flash` of 0x190000+0x40000 (the four test partitions) and of the table sector at 0x8000;
   - `verify_readback.py`;
   - `verify-flash` of the four images again.

**Tools.** esptool 5.7.0 (Homebrew) ran the verify and read-back commands. Each core's bundled esptool ran its upload: 5.1.0 for 3.3.1 and 3.3.2, 5.3.1 for 3.3.13, patched 3.3.13 and 4.0.0. Board options: `DebugLevel=debug,EraseFlash=none,UploadSpeed=230400`.

## Independent read-back

`verify_readback.py` on each run's host read-back [V hw]:

| Variant | `first` | `second` | `fat` | `littlefs` | Last case `wrote=` | Device table | `consistent` | Mismatches |
|---|---|---|---|---|---|---|---|---|
| 3.3.1 | erased | case11 | erased | erased | second | identical, MD5 ok | true | none |
| 3.3.2 | case11 | erased | erased | erased | first | identical, MD5 ok | true | none |
| 3.3.13 | case11 | erased | erased | erased | first | identical, MD5 ok | true | none |
| patched 3.3.13 | erased | case11 | erased | erased | second | identical, MD5 ok | true | none |
| 4.0.0 | case11 | erased | erased | erased | first | identical, MD5 ok | true | none |

**CRC-32 per 64 KiB test partition** (synthetic data): erased flash is `0xdeab7e4e` and the case-11 pattern is `0x41883fa4`. For all five runs the sketch's `STATE` lines and the host read-back agree.

**Log checks:** every capture was complete, with one run started and `spiffs_label_second` as the last case.

**Firmware integrity:** `verify-flash` of the four uploaded images matched before and after every run, 10 checks with 4 digests each. The firmware under test was the recorded build and did not change during the run.

The host read-back therefore confirms the device's classification of the final case through an independent read path. Cases 1–10 rest on the device's own full read-back (see Limitations).

## Restore validation

After the 4.0.0 run, the owner wrote the board's private, verified full-flash backup (8 MiB) back at 0x0 ([procedure §5](update-partition-label-hardware-procedure.md#5-restoration-x-restore)):
- a whole-flash `verify-flash` against the same file reported the digest matched [V hw];
- the original Meshtastic firmware then booted normally (owner observation).

This validates the recovery procedure on this board. It is not evidence about the experiment.

## Limitations

- **One board:** one chip type and revision (ESP32-S3 v0.2) and one flash size. The Updater's partition selection is target-independent code [I]; other targets were not run.
- **One run per variant, no repeats.** The code path is deterministic [I].
- **Final case only.** Only case 11's flash state persists for the host read-back. Cases 1–10 rest on the sketch's own complete read-back of all four partitions.
- **ArduinoOTA itself was not exercised.** ArduinoOTA passes command 100 with the label from `setPartitionLabel()` [V source]. Case 10 makes that call directly, so `setPartitionLabel()` having no effect on 3.3.2 and later is an inference [I].
- **The fix ran on 3.3.13 only.** `Updater.cpp` has the same blob (`b85c966130e8`) at 3.3.13, 4.0.0 and `master` `6793dff027` (re-checked 2026-12-04), so the patch applies unchanged and is expected to behave the same there [I]. It was not compiled for or run on 4.0.0 or `master`.
- **Rejection is a lab choice.** It is the owner's preferred label contract; the maintainers decide. Under a fallback policy, 3.3.1's cases 7–9, and the patched build's rejections, would be judged differently.
- **Debug-level builds.** The log level changes logging, not Updater behaviour [I].
