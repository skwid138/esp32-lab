# update-partition-label

Hardware reproduction of an Arduino-ESP32 regression: `UpdateClass::begin(size, command, ledPin, ledOn, label)` ignores `label` for file system commands from 3.3.2 on.

## Background

- **Contract.** `Update.h` documents `label` as "Optional partition label for selection". `ArduinoOTAClass::setPartitionLabel()` stores a label and passes it to `Update.begin()` [V source, `libraries/Update/src/Update.h`, `libraries/ArduinoOTA/src/ArduinoOTA.cpp` at tags 3.3.1, 3.3.2, 4.0.0; read 2026-12-04].
- **3.3.1** (`54154c7`). `U_SPIFFS` (value 100) looks up `esp_partition_find_first(DATA, SPIFFS, label)`. If nothing matches, it falls back to the first FAT partition, with a NULL label [V source].
- **From 3.3.2** (`ee98cf3`, PR espressif/arduino-esp32#11856):
  - new commands `U_FLASHFS` (value 100), `U_SPIFFS` (101), `U_FATFS` and `U_LITTLEFS`;
  - every file system lookup passes NULL;
  - 3.3.3 adds `(void)label;` (#11920).

  `Updater.cpp` is byte-identical at 3.3.13, 4.0.0 and `master` `6793dff` [V `cmp`, 2026-12-04].
- **ArduinoOTA.** It passes command 100 for an `espota -s` upload: `U_SPIFFS` in 3.3.1, `U_FLASHFS` from 3.3.2 [V source]. Calling `Update.begin()` directly with that value and a label makes the same call ArduinoOTA makes, without a network transfer. What ArduinoOTA itself does over the network stays an inference from source.
- **Status.** The bug is source-verified and **reproduced on hardware** (2026-12-04, one Heltec WiFi LoRa 32 V3). On the affected releases, labelled `U_SPIFFS` and `U_FLASHFS` calls wrote the first SPIFFS partition whatever the label. The patched 3.3.13 build fixes it on the same board. See [results](../../docs/update-partition-label-results.md).

## Files

| Path | Purpose |
|---|---|
| `update_label_repro/update_label_repro.ino` | The sketch. Destructive when started; see its header |
| `update_label_repro/repro_core.h` | Pure logic: pattern, CRC-32, classifier, layout guard, verdicts. Host-tested |
| `update_label_repro/partitions.csv` | The test layout |
| `patch/update-honour-partition-label.diff` | Proposed fix (plain diff, no author metadata). Applies to 3.3.13, 4.0.0 and `master` |
| `PROVENANCE.md` | Toolchains, revisions, options, artifact SHA-256s, reproduction commands |

Hardware procedure: [docs/update-partition-label-hardware-procedure.md](../../docs/update-partition-label-hardware-procedure.md). Hardware results: [docs/update-partition-label-results.md](../../docs/update-partition-label-results.md).

## Test layout

| Name | Type | Subtype | Offset | Size |
|---|---|---|---|---|
| nvs | data | nvs | 0x9000 | 0x5000 |
| factory | app | factory | 0x10000 | 0x180000 |
| first | data | spiffs | 0x190000 | 0x10000 |
| second | data | spiffs | 0x1A0000 | 0x10000 |
| fat | data | fat | 0x1B0000 | 0x10000 |
| littlefs | data | littlefs | 0x1C0000 | 0x10000 |

- **Flash size.** The table ends at 0x1D0000, so it needs **at least 2 MB** of flash. That reconciles the earlier draft, which said both "at least 2 MB" and "any 4 MB board".
- **Test partitions only.** The four test partitions are the only file system partitions. Every partition `Update.begin()` can select for a file system command is therefore disposable.
- **Fail closed.** The sketch refuses to erase anything if the running table differs (`SETUP_FAIL reason=...`).
- **Board.** On the Heltec WiFi LoRa 32 V3 (8 MB), Arduino uses a sketch-folder `partitions.csv` in place of the board's `default_8MB` table [V: `platform.txt` prebuild hook 3 at every tested core; the generated `partitions.bin` decodes to exactly this CSV with a valid MD5 in every build].

## Run protocol

1. **Boot.** The sketch prints `INFO`, then one `PART` line per file system partition, then `READY token=ERASE-TEST-PARTITIONS core=X.Y.Z` every 2 s. It erases nothing.
2. **Start.** Only the exact line `ERASE-TEST-PARTITIONS` starts a run, once per boot. A reset re-arms the sketch, which then waits again.
3. **Each case:**
   - erase all four test partitions completely, checking each `esp_partition_erase_range()` result;
   - read them back and require every byte to be 0xFF;
   - call `Update.begin(4096, cmd, -1, LOW, label)`, `write()` a 4 KiB pattern unique to the case, then `end(true)`;
   - read all four partitions back completely.
4. **End.** The last case's flash state stays in place. `STATE` lines give each test partition's content and CRC-32, then `DONE`.

The pattern is 16 ASCII bytes `UPDLABEL CASE nn` followed by a case-dependent ramp. It is synthetic and never all 0xFF, since Update skips all-0xFF blocks.

## Cases and expected results

Expected outcomes were inferred from the source [I] before any run. On 2026-12-04 every cell below, and both summary rows, matched on hardware ([results](../../docs/update-partition-label-results.md)). The one version caveat: the 3.3.1 package reports `core=3.3.0` at runtime. "Contract" means the label selects its partition, and an unmatched label fails with `UPDATE_ERROR_NO_PARTITION` (10). That is the owner's preferred policy; the maintainers decide.

| # | Name | Command | Label | Contract | 3.3.1 | 3.3.2, 3.3.13, 4.0.0 | Patched 3.3.13 |
|---|---|---|---|---|---|---|---|
| 1 | spiffs_nolabel | U_SPIFFS | — | first | correct | correct | correct |
| 2 | spiffs_label_first | U_SPIFFS | first | first | correct | correct | correct |
| 3 | otafs_nolabel | OTA FS (100) | — | first | correct | correct | correct |
| 4 | littlefs_label_littlefs | U_LITTLEFS | littlefs | littlefs | skipped | correct | correct |
| 5 | flashfs_label_littlefs | U_FLASHFS | littlefs | littlefs | skipped | **wrong: first** | correct |
| 6 | flashfs_label_fat | U_FLASHFS | fat | fat | skipped | **wrong: first** | correct |
| 7 | spiffs_label_missing | U_SPIFFS | missing | reject | wrong: fat (FAT fallback) | **wrong: first** | rejected (err 10) |
| 8 | spiffs_label_wrong_subtype | U_SPIFFS | littlefs | reject | wrong: fat (FAT fallback) | **wrong: first** | rejected (err 10) |
| 9 | otafs_label_missing | OTA FS (100) | missing | reject | wrong: fat (FAT fallback) | **wrong: first** | rejected (err 10) |
| 10 | otafs_label_second | OTA FS (100) | second | second | correct | **wrong: first** | correct |
| 11 | spiffs_label_second | U_SPIFFS | second | second | correct | **wrong: first** | correct |

Notes on the table:
- **Skipped cases.** 3.3.1 has no `U_FLASHFS` or `U_LITTLEFS`, so cases 4–6 are skipped. A skipped case is reported without erasing or writing anything, so 3.3.1 evaluates 11 cases but runs the erase-and-update cycle for 8.
- **Case 3 is not discriminating.** It is the unlabelled positive control for the OTA command.
- **Cases 7–9 on 3.3.1** document that release's fallback for unmatched labels, which bears on the maintainers' policy choice.

| | 3.3.1 | Affected | Patched |
|---|---|---|---|
| Expected `DONE` | `ran=8 skipped=3 pass=5 fail=3` | `ran=11 skipped=0 pass=4 fail=7` | `ran=11 skipped=0 pass=11 fail=0` |
| Final state (read-back) | `second` = case11 | `first` = case11 | `second` = case11 |

On affected releases, a Debug-level build also logs the Updater's own choice, e.g. `SPIFFS Partition: first` (3.3.1's `U_SPIFFS` branch has no such log). The hardware runs logged exactly that.

## Output format

One line per event, `<KIND> key=value ...`, with no spaces inside values. Arduino's debug logs start with `[` and are ignored by the parser.

```text
INFO sketch=update_label_repro sketch_version=1 core=3.3.13 idf=... chip=ESP32-S3 chip_rev=2 flash_bytes=8388608 ota_fs_cmd=U_FLASHFS ota_fs_value=100
PART label=first type=data subtype=0x82 offset=0x190000 size=0x010000
READY token=ERASE-TEST-PARTITIONS core=3.3.13
RUN_START cases=11 core=3.3.13
RESULT case=11 name=spiffs_label_second cmd=U_SPIFFS cmd_value=101 label=second expect=second begin=1 write=4096 end=1 err=0 wrote=first other=0 verdict=WRONG_PARTITION pass=0
STATE label=first offset=0x190000 size=0x010000 content=case11 crc32=0x...
DONE cases=11 ran=11 skipped=0 pass=4 fail=7 aborted=0
```

`verdict` is one of:

| Verdict | Meaning |
|---|---|
| `CORRECT_PARTITION` | update succeeded and the pattern is only in the expected partition |
| `WRONG_PARTITION` | update succeeded but the pattern is only in another partition (any write when rejection is expected) |
| `UPDATE_FAIL` | begin/write/end failed and nothing was written (`err` says why) |
| `UPDATE_FAIL_WITH_WRITE` | failure reported, yet a partition changed |
| `NO_WRITE` | success reported, nothing written |
| `MULTIPLE_WRITES` | the pattern landed in more than one partition |
| `UNEXPECTED_CONTENT` | a partition holds neither erased flash nor this case's pattern |
| `SETUP_FAIL` | erase, erased-check or read failed; the run stops (`aborted=1`) |
| `SKIPPED` | the command doesn't exist in this core |

`pass` is 1 when the case matches the contract.

## Verification

- **On the device:** every case reads all four test partitions back completely.
- **On the host,** read-only, after a run:
  - `esptool read-flash 0x190000 0x40000` (the four test partitions) and `read-flash 0x8000 0x1000` (the table sector);
  - `esptool verify-flash` of all four uploaded images (bootloader, table, the core's `boot_app0.bin`, app);
  - `scripts/verify_readback.py` checks that:
    - each test partition is erased or holds exactly one case pattern;
    - the device table equals the built `partitions.bin` (MD5 too);
    - the sketch's `STATE` content and CRC-32 match the read-back;
    - the last `RESULT`'s `wrote=` matches where the pattern is;
    - exactly one complete run is in the capture;
    - the run reports the expected core.

  It prints only classifications and CRC-32 values, never flash contents.
- **Sanitized summary:** `scripts/parse_serial_log.py` keeps only these lines and whitelisted keys. Its output is the material that may leave `private/`.

**Limitation:** only the final case's state persists for the host read-back. The other ten cases rest on the device's own full read-back. The host read-back cross-checks that method against an independent read path (esptool's flash read).

## Host validation (automatic, not hardware)

Run `scripts/run-tests.sh`:
- `repro_core.h` C++ tests (56 checks);
- Python `unittest` (41 tests). They include:
  - a cross-language check that the Python pattern and CRC-32 equal the C++ ones byte for byte;
  - the upload-recipe resolver;
  - sandboxed runs of every U block from the hardware procedure (stub esptool and arduino-cli, no ports);
- bats (28);
- shellcheck and shfmt.

**Targeted mutation checks** (2026-12-04, scratch copies):
- 31 mutants of the layout guard, classifier, verdicts, CRC and read-back checks, 5 of the patched-environment guards, and 8 of the owner U-block gates (pipefail, port, MAC, checksum, marker, umask).
- The U-block gate run found one gap: an empty MAC record together with an unreadable board. The guard was right; the test was missing and is now added.
- All are killed except two equivalent mutants:
  - the classifier's case-number range check was redundant (0 already means "no header"; two digits cap at 99), so it was removed;
  - `judge()`'s `expectedIndex >= 0` term is implied by `patternCount == 1`.
- The sketch's partition iteration and serial handling run only on hardware.

## Limitations

- **Hardware scope.** One board (ESP32-S3 rev v0.2, 8 MB), one run per variant. Other targets were not run. See [results](../../docs/update-partition-label-results.md), Limitations.
- **Debug level.** The builds use Core Debug Level "Debug" so the Updater logs its choice. That changes logging, not Updater behaviour [I].
- **Patched build scope.** The patched build exists for 3.3.13 only. 4.0.0 has the same `Updater.cpp` [V], so the result transfers [I].
- **Machine-specific checksums.** They are reproducible for these toolchains and build paths (`SOURCE_DATE_EPOCH` pinned). Other paths may change the binaries, because absolute source paths are embedded [I].
