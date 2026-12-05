# Hardware procedure: update-partition-label on a Heltec WiFi LoRa 32 V3

> **Status:** prepared 2026-12-04. Run by the owner on 2026-12-04: all five variants, then the restore. Results: [update-partition-label-results.md](update-partition-label-results.md).
> **Who runs it:** the owner runs every device command. Each upload (`U-*`), each run (`R-*`) and the restore (`X-restore`) is a separate owner approval. An approval never covers a retry, a rollback or the next variant.
> **Builds:** [PROVENANCE.md](../experiments/update-partition-label/PROVENANCE.md). **Design and expected results:** [experiment README](../experiments/update-partition-label/README.md).

## 0. Board, boundaries and what changes

**Board** [V, owner's read-only identification, 2026-12-04]:
- Heltec WiFi LoRa 32 V3: ESP32-S3 (QFN56) revision v0.2;
- 8 MB embedded flash (manufacturer `c8`, device `4017`), 40 MHz crystal;
- CP2102 USB-UART, last seen as `/dev/cu.usbserial-0001`;
- secure boot and flash encryption disabled; key blocks empty;
- auto-reset into download mode works.

A private verified full-flash backup exists; its path and digest are in private notes.

**Link speed** [V, observed]. This board's USB-UART link fails esptool reads at 460800 and 921600 baud. Every command here uses **230400** baud. The builds set `UploadSpeed=230400`.

**Boundaries:**
- Only this one board is connected.
- Re-verify the port and identity at the start of every session and after any reconnection.
- No eFuse, secure-boot or flash-encryption commands; `espefuse` is not used at all.
- No radio is enabled by the sketch: it never initialises Wi-Fi, Bluetooth or the SX1262.

**Current layout (Meshtastic)** [V, from the backup's partition table]:

| Name | Type/subtype | Offset | Size |
|---|---|---|---|
| nvs | data/nvs | 0x9000 | 0x5000 |
| otadata | data/ota | 0xE000 | 0x2000 |
| app | app/ota_0 | 0x10000 | 0x250000 |
| flashApp | app/ota_1 | 0x260000 | 0xA0000 |
| spiffs | data/spiffs | 0x300000 | 0x100000 |
| (unallocated) | | 0x400000 | 0x400000 |

**What an upload changes.** The official uploader is `arduino-cli upload`, with each core's own recipe resolved from its `platform.txt` and `boards.txt` (PROVENANCE.md, "Upload recipe"). It writes four images, and esptool erases and rewrites only the 4 KiB sectors they cover:
- the build's bootloader at 0x0;
- the build's partition table at 0x8000;
- the installed core's `tools/partitions/boot_app0.bin` at 0xE000 (over Meshtastic's otadata);
- the build's app at 0x10000 (over the start of Meshtastic's app).

There is no chip erase (`EraseFlash=none`). Meshtastic stops booting until the restore. Its `spiffs` data at 0x300000 and the unallocated area are not touched.

**What the sketch changes at runtime:**
- **At every boot** the Arduino core initialises the `nvs` partition (0x9000–0xDFFF, the same place as Meshtastic's). If that NVS data has an incompatible format, the core erases and reformats it [V source: `initArduino()` in `cores/esp32/esp32-hal-misc.c`, 3.3.1 and 4.0.0]. This happens at the first boot after the first upload, so it is part of approval U.
- **Only after the run token,** for each of 11 cases, it:
  - erases all four test partitions, 0x190000–0x1CFFFF (256 KiB, inside Meshtastic's old app area);
  - verifies them erased;
  - lets `Update` write one 4 KiB synthetic pattern into one of them;
  - reads them back.

  That is about 11 erase cycles per sector: negligible wear. It writes nothing else.
- **Fail closed.** It refuses to erase if the running table's file system partitions are not exactly the four test partitions.

## 1. Session preflight (owner, read-only)

1. Disconnect the second Heltec and anything else ESP32-based. Exactly one USB-UART must be present:

   ```sh
   ls /dev/cu.usbserial-*
   ```

2. Identify the board, read-only: chip, revision, flash ID (`c8`/`4017`, 8 MB). Each U block repeats the port check and also compares the board's MAC with the backup's `mac.txt` through a variable, so no MAC is printed or tracked:

   ```sh
   esptool --chip esp32s3 -p /dev/cu.usbserial-0001 -b 230400 flash-id
   esptool --chip esp32s3 -p /dev/cu.usbserial-0001 -b 230400 get-security-info
   ```

   Expected: secure boot and flash encryption disabled. Both commands end with a hard reset. If the sketch is installed, it boots back to `READY` and erases nothing.

3. Host side (no device): build outputs present and unchanged. `scripts/build-matrix.sh` rebuilds them byte-identically if `build/` was cleaned.

   ```sh
   "$HOME/code/esp32-lab/scripts/run-tests.sh"
   ```

## 2. Order

Recommended order:
1. 3.3.1 (control). If the control does not show the label honoured, stop: the method is wrong.
2. 3.3.2.
3. 3.3.13.
4. Patched 3.3.13.
5. 4.0.0.

Each variant has four steps:
- **U:** upload (approval);
- **B:** boot check (read-only);
- **R:** run (approval);
- **V:** read-back (read-only).

Variants overwrite each other's regions, so no restore is needed between them. Restore once at the end (`X-restore`, approval).

If the matrix has to shrink, keep 3.3.1, 3.3.2, 3.3.13 and patched 3.3.13, in that order.

## 3. Approval texts

Copy the text for one step, filling in the variant. Approve one step at a time.

**U-`<variant>` (upload):**

> I approve upload U-`<variant>`: run the U block for `<variant>`. It stops before writing unless:
> - exactly one USB-UART (`/dev/cu.usbserial-0001`) is present;
> - the board's MAC matches the backup record;
> - all four upload artifacts match their recorded SHA-256.
>
> Then the official `arduino-cli upload` writes the update_label_repro build to the Heltec WiFi LoRa 32 V3 at 230400 baud. It erases and rewrites:
> - the bootloader sectors from 0x0000;
> - the partition table at 0x8000–0x8FFF, replacing Meshtastic's table with the test layout;
> - 0xE000–0xFFFF (the core's `boot_app0.bin`, over Meshtastic's otadata);
> - the application sectors from 0x10000 up to the end listed for this variant.
>
> There is no chip erase. The board then resets into the sketch. At boot the Arduino core may erase and reformat the `nvs` partition (0x9000–0xDFFF). The sketch prints `READY` and erases nothing else until the run token is sent. Meshtastic will not boot until restored from the private backup.

**R-`<variant>` (run):**

> I approve run R-`<variant>`: send the line `ERASE-TEST-PARTITIONS` once to the update_label_repro sketch (core `<core>`) on `/dev/cu.usbserial-0001` and capture 120 s of serial output to `private/`.
> - For each of 11 cases, the sketch erases the four test partitions (0x190000–0x1CFFFF, 256 KiB) completely and verifies them erased. `Update.begin()` then writes one synthetic 4 KiB pattern into one of them, and the sketch reads them back.
> - The last case's pattern stays in flash for the read-back.
> - It writes nothing outside 0x190000–0x1CFFFF, apart from the core's own `nvs` handling at boot, and it refuses to erase on any other partition table.
> - No radio is used.
> - If no `RUN_START` line appears, nothing was erased. Re-sending the token then needs a new approval.

**X-restore (restore Meshtastic):** see section 5.

## 4. Variants

Each variant's evidence goes in `private/evidence/update-partition-label/<variant>/`. That covers upload log, boot and run captures, read-backs and the sanitized `summary.json`.

> **Capture noise:** right after a reset the ESP32-S3 ROM can emit a few bytes at another baud rate, which may land on the same line as the sketch's first `INFO` (or `RUN_START`) line. The checks therefore match `INFO sketch=` and `RUN_START` anywhere in the line, and read captures in text mode (`LC_ALL=C grep -a`).

### 1. `core-3.3.1`: control: last release that honours the label

> **Version exception (owner-accepted, 2026-12-04):** Espressif's 3.3.1 release declares its runtime version as 3.3.0 (`cores/esp32/esp_arduino_version.h` at upstream tag `3.3.1` sets `ESP_ARDUINO_VERSION_PATCH 0`, while the package's `platform.txt` says `version=3.3.1`). The sketch prints the runtime macro, so a correct 3.3.1 run reports `core=3.3.0`. Evidence records the installed package version (3.3.1) and the runtime-reported version (3.3.0) separately; the control is not rebuilt or patched to change its metadata. 3.3.2, 3.3.13 and 4.0.0 report their own versions.

| | |
|---|---|
| FQBN | `esp32:esp32:heltec_wifi_lora_32_V3:DebugLevel=debug,EraseFlash=none,UploadSpeed=230400` |
| Upload recipe (resolved) | esptool 5.1.0, esptool called directly; `--chip esp32s3 --baud 230400 --before default-reset --after hard-reset write-flash -z --flash-mode keep --flash-freq keep --flash-size keep`; no chip erase |
| Writes | 0x0 bootloader 20,224 B → 0x0000–0x4FFF; 0x8000 table 3,072 B → 0x8000–0x8FFF; 0xE000 `boot_app0.bin` 8,192 B → 0xE000–0xFFFF; 0x10000 app 326,480 B → 0x10000–0x5FFFF |
| Expected `DONE` | `ran=8 skipped=3 pass=5 fail=3 aborted=0` |
| Expected read-back | `second` holds `case11`; the other three test partitions erased |

**U-core-3.3.1: upload.** Owner approval required. The block stops before writing if the port, the board's MAC or any of the four artifacts doesn't match, and prints `UPLOAD-OK` only if the uploader succeeded. Replace the `mac_file` placeholder with the private backup's `mac.txt`:

```sh
(
umask 077
evidence="$HOME/code/esp32-lab/private/evidence/update-partition-label/core-3.3.1"
upload_dir="$HOME/code/esp32-lab/build/core-3.3.1/upload"
mac_file="/ABSOLUTE/PATH/TO/PRIVATE/BACKUP/mac.txt"
ports=( /dev/cu.usbserial-*(N) )
if [[ ${#ports} -ne 1 || "$ports[1]" != /dev/cu.usbserial-0001 ]]; then echo "STOP: expected exactly one USB-UART, /dev/cu.usbserial-0001"; exit 1; fi
echo "port ok: /dev/cu.usbserial-0001"
expected_mac="$(grep -Eio '([0-9a-f]{2}:){5}[0-9a-f]{2}' "$mac_file" | head -n 1 | tr '[:upper:]' '[:lower:]')"
device_macs="$(esptool --chip esp32s3 -p /dev/cu.usbserial-0001 -b 230400 --after hard-reset read-mac 2>&1 | grep -Eio '([0-9a-f]{2}:){5}[0-9a-f]{2}' | tr '[:upper:]' '[:lower:]' | sort -u)"
if [[ -z "$expected_mac" ]] || ! grep -Fqx "$expected_mac" <<< "$device_macs"; then echo "STOP: board MAC does not match the backup record"; exit 1; fi
echo "MAC matches the backup record"
printf '%s  %s\n' \
  f0733191bf618ec796115ecc378b5311264723f3d0a3650fd098e386ffd6531b "$HOME/code/esp32-lab/build/core-3.3.1/upload/update_label_repro.ino.bootloader.bin" \
  746955f95404d2dbf927a7d5c8ba7e2ce3980402c6d7e7dc27a625f780499e53 "$HOME/code/esp32-lab/build/core-3.3.1/upload/update_label_repro.ino.partitions.bin" \
  f94c5d786a7a8fab06ac5d10e33bf37711a6697636dc037559ea19cc410a17f0 "$HOME/.cache/esp32-lab/arduino/core-3.3.1/data/packages/esp32/hardware/esp32/3.3.1/tools/partitions/boot_app0.bin" \
  7a637adf06f2a389d5b1e7d76eb23cac3df5091208e5e4b839416eec1db40173 "$HOME/code/esp32-lab/build/core-3.3.1/upload/update_label_repro.ino.bin" \
  | shasum -a 256 -c || { echo "STOP: upload artifact checksum mismatch"; exit 1; }
mkdir -p "$evidence" || { echo "STOP: cannot create the evidence folder"; exit 1; }
rm -f "$evidence/UPLOAD-OK" || { echo "STOP: cannot remove the stale UPLOAD-OK marker"; exit 1; }
[[ ! -e "$evidence/UPLOAD-OK" ]] || { echo "STOP: a stale UPLOAD-OK marker is still present"; exit 1; }
find "$upload_dir" -name '*_flashed.bin' -delete || { echo "STOP: cannot remove the fast-reflash reference files"; exit 1; }
[[ -z "$(find "$upload_dir" -name '*_flashed.bin' -print)" ]] || { echo "STOP: fast-reflash reference files remain"; exit 1; }
( set -o pipefail; arduino-cli --config-file "$HOME/.cache/esp32-lab/arduino/core-3.3.1/arduino-cli.yaml" \
  upload "$HOME/code/esp32-lab/experiments/update-partition-label/update_label_repro" \
  --input-dir "$upload_dir" \
  -b "esp32:esp32:heltec_wifi_lora_32_V3:DebugLevel=debug,EraseFlash=none,UploadSpeed=230400" \
  -p /dev/cu.usbserial-0001 -v 2>&1 \
  | tee "$evidence/upload-$(date -u +%Y%m%dT%H%M%SZ).txt" ) || { echo "STOP: the upload failed; do not continue"; exit 1; }
date -u +%Y-%m-%dT%H:%M:%SZ > "$evidence/UPLOAD-OK" || { echo "STOP: cannot write the UPLOAD-OK marker"; exit 1; }
echo UPLOAD-OK
)
```

**B-core-3.3.1: boot check** (owner, read-only for flash). Runs only after `UPLOAD-OK`. Start it, then press RST once within 5 seconds:

```sh
test -f "$HOME/code/esp32-lab/private/evidence/update-partition-label/core-3.3.1/UPLOAD-OK" && "$HOME/code/esp32-lab/scripts/capture-serial.sh" --config "$HOME/.cache/esp32-lab/arduino/core-3.3.1/arduino-cli.yaml" --port /dev/cu.usbserial-0001 --out "$HOME/code/esp32-lab/private/evidence/update-partition-label/core-3.3.1/boot.txt" --seconds 20
LC_ALL=C grep -a -E 'INFO sketch=|^PART |^READY |SETUP_FAIL' "$HOME/code/esp32-lab/private/evidence/update-partition-label/core-3.3.1/boot.txt"
```

Proceed only if all of these hold:
- `INFO ... core=3.3.0` (runtime version; installed package 3.3.1, see the version exception above);
- four `PART` lines: `first`, `second`, `fat`, `littlefs` at 0x190000/0x1A0000/0x1B0000/0x1C0000;
- `READY token=ERASE-TEST-PARTITIONS core=3.3.0`;
- no `SETUP_FAIL`.

**R-core-3.3.1: run.** Owner approval required:

```sh
"$HOME/code/esp32-lab/scripts/capture-serial.sh" --config "$HOME/.cache/esp32-lab/arduino/core-3.3.1/arduino-cli.yaml" --port /dev/cu.usbserial-0001 --out "$HOME/code/esp32-lab/private/evidence/update-partition-label/core-3.3.1/run.txt" --seconds 120 --send-run-token
LC_ALL=C grep -a -E 'RUN_START |^RESULT |^STATE |^DONE |SETUP_FAIL' "$HOME/code/esp32-lab/private/evidence/update-partition-label/core-3.3.1/run.txt"
```

**V-core-3.3.1: read-back and verification** (owner, read-only):

```sh
esptool --chip esp32s3 -p /dev/cu.usbserial-0001 -b 230400 read-flash 0x190000 0x40000 "$HOME/code/esp32-lab/private/evidence/update-partition-label/core-3.3.1/region.bin"
esptool --chip esp32s3 -p /dev/cu.usbserial-0001 -b 230400 read-flash 0x8000 0x1000 "$HOME/code/esp32-lab/private/evidence/update-partition-label/core-3.3.1/table.bin"
esptool --chip esp32s3 -p /dev/cu.usbserial-0001 -b 230400 verify-flash 0x0 "$HOME/code/esp32-lab/build/core-3.3.1/upload/update_label_repro.ino.bootloader.bin" 0x8000 "$HOME/code/esp32-lab/build/core-3.3.1/upload/update_label_repro.ino.partitions.bin" 0xe000 "$HOME/.cache/esp32-lab/arduino/core-3.3.1/data/packages/esp32/hardware/esp32/3.3.1/tools/partitions/boot_app0.bin" 0x10000 "$HOME/code/esp32-lab/build/core-3.3.1/upload/update_label_repro.ino.bin"
python3 "$HOME/code/esp32-lab/scripts/verify_readback.py" --table "$HOME/code/esp32-lab/build/core-3.3.1/upload/update_label_repro.ino.partitions.bin" --dump "$HOME/code/esp32-lab/private/evidence/update-partition-label/core-3.3.1/region.bin" --dump-offset 0x190000 --log "$HOME/code/esp32-lab/private/evidence/update-partition-label/core-3.3.1/run.txt" --device-table "$HOME/code/esp32-lab/private/evidence/update-partition-label/core-3.3.1/table.bin" --expect-core 3.3.0
python3 "$HOME/code/esp32-lab/scripts/parse_serial_log.py" "$HOME/code/esp32-lab/private/evidence/update-partition-label/core-3.3.1/run.txt" > "$HOME/code/esp32-lab/private/evidence/update-partition-label/core-3.3.1/summary.json"
```

### 2. `core-3.3.2`: first affected release

| | |
|---|---|
| FQBN | `esp32:esp32:heltec_wifi_lora_32_V3:DebugLevel=debug,EraseFlash=none,UploadSpeed=230400` |
| Upload recipe (resolved) | esptool 5.1.0, esptool called directly; `--chip esp32s3 --baud 230400 --before default-reset --after hard-reset write-flash -z --flash-mode keep --flash-freq keep --flash-size keep`; no chip erase |
| Writes | 0x0 bootloader 20,224 B → 0x0000–0x4FFF; 0x8000 table 3,072 B → 0x8000–0x8FFF; 0xE000 `boot_app0.bin` 8,192 B → 0xE000–0xFFFF; 0x10000 app 308,400 B → 0x10000–0x5BFFF |
| Expected `DONE` | `ran=11 skipped=0 pass=4 fail=7 aborted=0` |
| Expected read-back | `first` holds `case11`; the other three test partitions erased |

**U-core-3.3.2: upload.** Owner approval required. The block stops before writing if the port, the board's MAC or any of the four artifacts doesn't match, and prints `UPLOAD-OK` only if the uploader succeeded. Replace the `mac_file` placeholder with the private backup's `mac.txt`:

```sh
(
umask 077
evidence="$HOME/code/esp32-lab/private/evidence/update-partition-label/core-3.3.2"
upload_dir="$HOME/code/esp32-lab/build/core-3.3.2/upload"
mac_file="/ABSOLUTE/PATH/TO/PRIVATE/BACKUP/mac.txt"
ports=( /dev/cu.usbserial-*(N) )
if [[ ${#ports} -ne 1 || "$ports[1]" != /dev/cu.usbserial-0001 ]]; then echo "STOP: expected exactly one USB-UART, /dev/cu.usbserial-0001"; exit 1; fi
echo "port ok: /dev/cu.usbserial-0001"
expected_mac="$(grep -Eio '([0-9a-f]{2}:){5}[0-9a-f]{2}' "$mac_file" | head -n 1 | tr '[:upper:]' '[:lower:]')"
device_macs="$(esptool --chip esp32s3 -p /dev/cu.usbserial-0001 -b 230400 --after hard-reset read-mac 2>&1 | grep -Eio '([0-9a-f]{2}:){5}[0-9a-f]{2}' | tr '[:upper:]' '[:lower:]' | sort -u)"
if [[ -z "$expected_mac" ]] || ! grep -Fqx "$expected_mac" <<< "$device_macs"; then echo "STOP: board MAC does not match the backup record"; exit 1; fi
echo "MAC matches the backup record"
printf '%s  %s\n' \
  643a37f935e12aefc7b265c2de821444b1b92310cb84d3e523b13871d3ed88d6 "$HOME/code/esp32-lab/build/core-3.3.2/upload/update_label_repro.ino.bootloader.bin" \
  746955f95404d2dbf927a7d5c8ba7e2ce3980402c6d7e7dc27a625f780499e53 "$HOME/code/esp32-lab/build/core-3.3.2/upload/update_label_repro.ino.partitions.bin" \
  f94c5d786a7a8fab06ac5d10e33bf37711a6697636dc037559ea19cc410a17f0 "$HOME/.cache/esp32-lab/arduino/core-3.3.2/data/packages/esp32/hardware/esp32/3.3.2/tools/partitions/boot_app0.bin" \
  b645f32578a25dd519d5f1bf2727be97f404204e445b72faf29f8ef6723f0b63 "$HOME/code/esp32-lab/build/core-3.3.2/upload/update_label_repro.ino.bin" \
  | shasum -a 256 -c || { echo "STOP: upload artifact checksum mismatch"; exit 1; }
mkdir -p "$evidence" || { echo "STOP: cannot create the evidence folder"; exit 1; }
rm -f "$evidence/UPLOAD-OK" || { echo "STOP: cannot remove the stale UPLOAD-OK marker"; exit 1; }
[[ ! -e "$evidence/UPLOAD-OK" ]] || { echo "STOP: a stale UPLOAD-OK marker is still present"; exit 1; }
find "$upload_dir" -name '*_flashed.bin' -delete || { echo "STOP: cannot remove the fast-reflash reference files"; exit 1; }
[[ -z "$(find "$upload_dir" -name '*_flashed.bin' -print)" ]] || { echo "STOP: fast-reflash reference files remain"; exit 1; }
( set -o pipefail; arduino-cli --config-file "$HOME/.cache/esp32-lab/arduino/core-3.3.2/arduino-cli.yaml" \
  upload "$HOME/code/esp32-lab/experiments/update-partition-label/update_label_repro" \
  --input-dir "$upload_dir" \
  -b "esp32:esp32:heltec_wifi_lora_32_V3:DebugLevel=debug,EraseFlash=none,UploadSpeed=230400" \
  -p /dev/cu.usbserial-0001 -v 2>&1 \
  | tee "$evidence/upload-$(date -u +%Y%m%dT%H%M%SZ).txt" ) || { echo "STOP: the upload failed; do not continue"; exit 1; }
date -u +%Y-%m-%dT%H:%M:%SZ > "$evidence/UPLOAD-OK" || { echo "STOP: cannot write the UPLOAD-OK marker"; exit 1; }
echo UPLOAD-OK
)
```

**B-core-3.3.2: boot check** (owner, read-only for flash). Runs only after `UPLOAD-OK`. Start it, then press RST once within 5 seconds:

```sh
test -f "$HOME/code/esp32-lab/private/evidence/update-partition-label/core-3.3.2/UPLOAD-OK" && "$HOME/code/esp32-lab/scripts/capture-serial.sh" --config "$HOME/.cache/esp32-lab/arduino/core-3.3.2/arduino-cli.yaml" --port /dev/cu.usbserial-0001 --out "$HOME/code/esp32-lab/private/evidence/update-partition-label/core-3.3.2/boot.txt" --seconds 20
LC_ALL=C grep -a -E 'INFO sketch=|^PART |^READY |SETUP_FAIL' "$HOME/code/esp32-lab/private/evidence/update-partition-label/core-3.3.2/boot.txt"
```

Proceed only if all of these hold:
- `INFO ... core=3.3.2`;
- four `PART` lines: `first`, `second`, `fat`, `littlefs` at 0x190000/0x1A0000/0x1B0000/0x1C0000;
- `READY token=ERASE-TEST-PARTITIONS core=3.3.2`;
- no `SETUP_FAIL`.

**R-core-3.3.2: run.** Owner approval required:

```sh
"$HOME/code/esp32-lab/scripts/capture-serial.sh" --config "$HOME/.cache/esp32-lab/arduino/core-3.3.2/arduino-cli.yaml" --port /dev/cu.usbserial-0001 --out "$HOME/code/esp32-lab/private/evidence/update-partition-label/core-3.3.2/run.txt" --seconds 120 --send-run-token
LC_ALL=C grep -a -E 'RUN_START |^RESULT |^STATE |^DONE |SETUP_FAIL' "$HOME/code/esp32-lab/private/evidence/update-partition-label/core-3.3.2/run.txt"
```

**V-core-3.3.2: read-back and verification** (owner, read-only):

```sh
esptool --chip esp32s3 -p /dev/cu.usbserial-0001 -b 230400 read-flash 0x190000 0x40000 "$HOME/code/esp32-lab/private/evidence/update-partition-label/core-3.3.2/region.bin"
esptool --chip esp32s3 -p /dev/cu.usbserial-0001 -b 230400 read-flash 0x8000 0x1000 "$HOME/code/esp32-lab/private/evidence/update-partition-label/core-3.3.2/table.bin"
esptool --chip esp32s3 -p /dev/cu.usbserial-0001 -b 230400 verify-flash 0x0 "$HOME/code/esp32-lab/build/core-3.3.2/upload/update_label_repro.ino.bootloader.bin" 0x8000 "$HOME/code/esp32-lab/build/core-3.3.2/upload/update_label_repro.ino.partitions.bin" 0xe000 "$HOME/.cache/esp32-lab/arduino/core-3.3.2/data/packages/esp32/hardware/esp32/3.3.2/tools/partitions/boot_app0.bin" 0x10000 "$HOME/code/esp32-lab/build/core-3.3.2/upload/update_label_repro.ino.bin"
python3 "$HOME/code/esp32-lab/scripts/verify_readback.py" --table "$HOME/code/esp32-lab/build/core-3.3.2/upload/update_label_repro.ino.partitions.bin" --dump "$HOME/code/esp32-lab/private/evidence/update-partition-label/core-3.3.2/region.bin" --dump-offset 0x190000 --log "$HOME/code/esp32-lab/private/evidence/update-partition-label/core-3.3.2/run.txt" --device-table "$HOME/code/esp32-lab/private/evidence/update-partition-label/core-3.3.2/table.bin" --expect-core 3.3.2
python3 "$HOME/code/esp32-lab/scripts/parse_serial_log.py" "$HOME/code/esp32-lab/private/evidence/update-partition-label/core-3.3.2/run.txt" > "$HOME/code/esp32-lab/private/evidence/update-partition-label/core-3.3.2/summary.json"
```

### 3. `core-3.3.13`: latest 3.x release

| | |
|---|---|
| FQBN | `esp32:esp32:heltec_wifi_lora_32_V3:DebugLevel=debug,EraseFlash=none,UploadSpeed=230400` |
| Upload recipe (resolved) | esptool 5.3.1, via `tools/flasher.py` (diff-based fast reflash; stale `*_flashed.bin` references are deleted first); `--chip esp32s3 --baud 230400 --before default-reset --after hard-reset write-flash -z --flash-mode keep --flash-freq keep --flash-size keep`; no chip erase |
| Writes | 0x0 bootloader 20,000 B → 0x0000–0x4FFF; 0x8000 table 3,072 B → 0x8000–0x8FFF; 0xE000 `boot_app0.bin` 8,192 B → 0xE000–0xFFFF; 0x10000 app 306,400 B → 0x10000–0x5AFFF |
| Expected `DONE` | `ran=11 skipped=0 pass=4 fail=7 aborted=0` |
| Expected read-back | `first` holds `case11`; the other three test partitions erased |

**U-core-3.3.13: upload.** Owner approval required. The block stops before writing if the port, the board's MAC or any of the four artifacts doesn't match, and prints `UPLOAD-OK` only if the uploader succeeded. Replace the `mac_file` placeholder with the private backup's `mac.txt`:

```sh
(
umask 077
evidence="$HOME/code/esp32-lab/private/evidence/update-partition-label/core-3.3.13"
upload_dir="$HOME/code/esp32-lab/build/core-3.3.13/upload"
mac_file="/ABSOLUTE/PATH/TO/PRIVATE/BACKUP/mac.txt"
ports=( /dev/cu.usbserial-*(N) )
if [[ ${#ports} -ne 1 || "$ports[1]" != /dev/cu.usbserial-0001 ]]; then echo "STOP: expected exactly one USB-UART, /dev/cu.usbserial-0001"; exit 1; fi
echo "port ok: /dev/cu.usbserial-0001"
expected_mac="$(grep -Eio '([0-9a-f]{2}:){5}[0-9a-f]{2}' "$mac_file" | head -n 1 | tr '[:upper:]' '[:lower:]')"
device_macs="$(esptool --chip esp32s3 -p /dev/cu.usbserial-0001 -b 230400 --after hard-reset read-mac 2>&1 | grep -Eio '([0-9a-f]{2}:){5}[0-9a-f]{2}' | tr '[:upper:]' '[:lower:]' | sort -u)"
if [[ -z "$expected_mac" ]] || ! grep -Fqx "$expected_mac" <<< "$device_macs"; then echo "STOP: board MAC does not match the backup record"; exit 1; fi
echo "MAC matches the backup record"
printf '%s  %s\n' \
  ac49562618058b86de5cb847ad0820731140d10ebb28753d3387a6849c90121b "$HOME/code/esp32-lab/build/core-3.3.13/upload/update_label_repro.ino.bootloader.bin" \
  746955f95404d2dbf927a7d5c8ba7e2ce3980402c6d7e7dc27a625f780499e53 "$HOME/code/esp32-lab/build/core-3.3.13/upload/update_label_repro.ino.partitions.bin" \
  f94c5d786a7a8fab06ac5d10e33bf37711a6697636dc037559ea19cc410a17f0 "$HOME/.cache/esp32-lab/arduino/core-3.3.13/data/packages/esp32/hardware/esp32/3.3.13/tools/partitions/boot_app0.bin" \
  cb5bfe2b99c52133bc17d9e777bcabd69f3657c9bbdc509674c5e2c3204b95df "$HOME/code/esp32-lab/build/core-3.3.13/upload/update_label_repro.ino.bin" \
  | shasum -a 256 -c || { echo "STOP: upload artifact checksum mismatch"; exit 1; }
mkdir -p "$evidence" || { echo "STOP: cannot create the evidence folder"; exit 1; }
rm -f "$evidence/UPLOAD-OK" || { echo "STOP: cannot remove the stale UPLOAD-OK marker"; exit 1; }
[[ ! -e "$evidence/UPLOAD-OK" ]] || { echo "STOP: a stale UPLOAD-OK marker is still present"; exit 1; }
find "$upload_dir" -name '*_flashed.bin' -delete || { echo "STOP: cannot remove the fast-reflash reference files"; exit 1; }
[[ -z "$(find "$upload_dir" -name '*_flashed.bin' -print)" ]] || { echo "STOP: fast-reflash reference files remain"; exit 1; }
( set -o pipefail; arduino-cli --config-file "$HOME/.cache/esp32-lab/arduino/core-3.3.13/arduino-cli.yaml" \
  upload "$HOME/code/esp32-lab/experiments/update-partition-label/update_label_repro" \
  --input-dir "$upload_dir" \
  -b "esp32:esp32:heltec_wifi_lora_32_V3:DebugLevel=debug,EraseFlash=none,UploadSpeed=230400" \
  -p /dev/cu.usbserial-0001 -v 2>&1 \
  | tee "$evidence/upload-$(date -u +%Y%m%dT%H%M%SZ).txt" ) || { echo "STOP: the upload failed; do not continue"; exit 1; }
date -u +%Y-%m-%dT%H:%M:%SZ > "$evidence/UPLOAD-OK" || { echo "STOP: cannot write the UPLOAD-OK marker"; exit 1; }
echo UPLOAD-OK
)
```

**B-core-3.3.13: boot check** (owner, read-only for flash). Runs only after `UPLOAD-OK`. Start it, then press RST once within 5 seconds:

```sh
test -f "$HOME/code/esp32-lab/private/evidence/update-partition-label/core-3.3.13/UPLOAD-OK" && "$HOME/code/esp32-lab/scripts/capture-serial.sh" --config "$HOME/.cache/esp32-lab/arduino/core-3.3.13/arduino-cli.yaml" --port /dev/cu.usbserial-0001 --out "$HOME/code/esp32-lab/private/evidence/update-partition-label/core-3.3.13/boot.txt" --seconds 20
LC_ALL=C grep -a -E 'INFO sketch=|^PART |^READY |SETUP_FAIL' "$HOME/code/esp32-lab/private/evidence/update-partition-label/core-3.3.13/boot.txt"
```

Proceed only if all of these hold:
- `INFO ... core=3.3.13`;
- four `PART` lines: `first`, `second`, `fat`, `littlefs` at 0x190000/0x1A0000/0x1B0000/0x1C0000;
- `READY token=ERASE-TEST-PARTITIONS core=3.3.13`;
- no `SETUP_FAIL`.

**R-core-3.3.13: run.** Owner approval required:

```sh
"$HOME/code/esp32-lab/scripts/capture-serial.sh" --config "$HOME/.cache/esp32-lab/arduino/core-3.3.13/arduino-cli.yaml" --port /dev/cu.usbserial-0001 --out "$HOME/code/esp32-lab/private/evidence/update-partition-label/core-3.3.13/run.txt" --seconds 120 --send-run-token
LC_ALL=C grep -a -E 'RUN_START |^RESULT |^STATE |^DONE |SETUP_FAIL' "$HOME/code/esp32-lab/private/evidence/update-partition-label/core-3.3.13/run.txt"
```

**V-core-3.3.13: read-back and verification** (owner, read-only):

```sh
esptool --chip esp32s3 -p /dev/cu.usbserial-0001 -b 230400 read-flash 0x190000 0x40000 "$HOME/code/esp32-lab/private/evidence/update-partition-label/core-3.3.13/region.bin"
esptool --chip esp32s3 -p /dev/cu.usbserial-0001 -b 230400 read-flash 0x8000 0x1000 "$HOME/code/esp32-lab/private/evidence/update-partition-label/core-3.3.13/table.bin"
esptool --chip esp32s3 -p /dev/cu.usbserial-0001 -b 230400 verify-flash 0x0 "$HOME/code/esp32-lab/build/core-3.3.13/upload/update_label_repro.ino.bootloader.bin" 0x8000 "$HOME/code/esp32-lab/build/core-3.3.13/upload/update_label_repro.ino.partitions.bin" 0xe000 "$HOME/.cache/esp32-lab/arduino/core-3.3.13/data/packages/esp32/hardware/esp32/3.3.13/tools/partitions/boot_app0.bin" 0x10000 "$HOME/code/esp32-lab/build/core-3.3.13/upload/update_label_repro.ino.bin"
python3 "$HOME/code/esp32-lab/scripts/verify_readback.py" --table "$HOME/code/esp32-lab/build/core-3.3.13/upload/update_label_repro.ino.partitions.bin" --dump "$HOME/code/esp32-lab/private/evidence/update-partition-label/core-3.3.13/region.bin" --dump-offset 0x190000 --log "$HOME/code/esp32-lab/private/evidence/update-partition-label/core-3.3.13/run.txt" --device-table "$HOME/code/esp32-lab/private/evidence/update-partition-label/core-3.3.13/table.bin" --expect-core 3.3.13
python3 "$HOME/code/esp32-lab/scripts/parse_serial_log.py" "$HOME/code/esp32-lab/private/evidence/update-partition-label/core-3.3.13/run.txt" > "$HOME/code/esp32-lab/private/evidence/update-partition-label/core-3.3.13/summary.json"
```

### 4. `patched-3.3.13`: 3.3.13 plus the proposed fix

| | |
|---|---|
| FQBN | `espressif:esp32:heltec_wifi_lora_32_V3:DebugLevel=debug,EraseFlash=none,UploadSpeed=230400` |
| Upload recipe (resolved) | esptool 5.3.1, via `tools/flasher.py` (diff-based fast reflash; stale `*_flashed.bin` references are deleted first); `--chip esp32s3 --baud 230400 --before default-reset --after hard-reset write-flash -z --flash-mode keep --flash-freq keep --flash-size keep`; no chip erase |
| Writes | 0x0 bootloader 20,000 B → 0x0000–0x4FFF; 0x8000 table 3,072 B → 0x8000–0x8FFF; 0xE000 `boot_app0.bin` 8,192 B → 0xE000–0xFFFF; 0x10000 app 306,336 B → 0x10000–0x5AFFF |
| Expected `DONE` | `ran=11 skipped=0 pass=11 fail=0 aborted=0` |
| Expected read-back | `second` holds `case11`; the other three test partitions erased |

**U-patched-3.3.13: upload.** Owner approval required. The block stops before writing if the port, the board's MAC or any of the four artifacts doesn't match, and prints `UPLOAD-OK` only if the uploader succeeded. Replace the `mac_file` placeholder with the private backup's `mac.txt`:

```sh
(
umask 077
evidence="$HOME/code/esp32-lab/private/evidence/update-partition-label/patched-3.3.13"
upload_dir="$HOME/code/esp32-lab/build/patched-3.3.13/upload"
mac_file="/ABSOLUTE/PATH/TO/PRIVATE/BACKUP/mac.txt"
ports=( /dev/cu.usbserial-*(N) )
if [[ ${#ports} -ne 1 || "$ports[1]" != /dev/cu.usbserial-0001 ]]; then echo "STOP: expected exactly one USB-UART, /dev/cu.usbserial-0001"; exit 1; fi
echo "port ok: /dev/cu.usbserial-0001"
expected_mac="$(grep -Eio '([0-9a-f]{2}:){5}[0-9a-f]{2}' "$mac_file" | head -n 1 | tr '[:upper:]' '[:lower:]')"
device_macs="$(esptool --chip esp32s3 -p /dev/cu.usbserial-0001 -b 230400 --after hard-reset read-mac 2>&1 | grep -Eio '([0-9a-f]{2}:){5}[0-9a-f]{2}' | tr '[:upper:]' '[:lower:]' | sort -u)"
if [[ -z "$expected_mac" ]] || ! grep -Fqx "$expected_mac" <<< "$device_macs"; then echo "STOP: board MAC does not match the backup record"; exit 1; fi
echo "MAC matches the backup record"
printf '%s  %s\n' \
  ac49562618058b86de5cb847ad0820731140d10ebb28753d3387a6849c90121b "$HOME/code/esp32-lab/build/patched-3.3.13/upload/update_label_repro.ino.bootloader.bin" \
  746955f95404d2dbf927a7d5c8ba7e2ce3980402c6d7e7dc27a625f780499e53 "$HOME/code/esp32-lab/build/patched-3.3.13/upload/update_label_repro.ino.partitions.bin" \
  f94c5d786a7a8fab06ac5d10e33bf37711a6697636dc037559ea19cc410a17f0 "$HOME/.cache/esp32-lab/arduino/patched-3.3.13/user/hardware/espressif/esp32/tools/partitions/boot_app0.bin" \
  34c88adb0c19d9d94463e4288515a83784c9808092e04ea8c71d28de3a7cd215 "$HOME/code/esp32-lab/build/patched-3.3.13/upload/update_label_repro.ino.bin" \
  | shasum -a 256 -c || { echo "STOP: upload artifact checksum mismatch"; exit 1; }
mkdir -p "$evidence" || { echo "STOP: cannot create the evidence folder"; exit 1; }
rm -f "$evidence/UPLOAD-OK" || { echo "STOP: cannot remove the stale UPLOAD-OK marker"; exit 1; }
[[ ! -e "$evidence/UPLOAD-OK" ]] || { echo "STOP: a stale UPLOAD-OK marker is still present"; exit 1; }
find "$upload_dir" -name '*_flashed.bin' -delete || { echo "STOP: cannot remove the fast-reflash reference files"; exit 1; }
[[ -z "$(find "$upload_dir" -name '*_flashed.bin' -print)" ]] || { echo "STOP: fast-reflash reference files remain"; exit 1; }
( set -o pipefail; arduino-cli --config-file "$HOME/.cache/esp32-lab/arduino/patched-3.3.13/arduino-cli.yaml" \
  upload "$HOME/code/esp32-lab/experiments/update-partition-label/update_label_repro" \
  --input-dir "$upload_dir" \
  -b "espressif:esp32:heltec_wifi_lora_32_V3:DebugLevel=debug,EraseFlash=none,UploadSpeed=230400" \
  -p /dev/cu.usbserial-0001 -v 2>&1 \
  | tee "$evidence/upload-$(date -u +%Y%m%dT%H%M%SZ).txt" ) || { echo "STOP: the upload failed; do not continue"; exit 1; }
date -u +%Y-%m-%dT%H:%M:%SZ > "$evidence/UPLOAD-OK" || { echo "STOP: cannot write the UPLOAD-OK marker"; exit 1; }
echo UPLOAD-OK
)
```

**B-patched-3.3.13: boot check** (owner, read-only for flash). Runs only after `UPLOAD-OK`. Start it, then press RST once within 5 seconds:

```sh
test -f "$HOME/code/esp32-lab/private/evidence/update-partition-label/patched-3.3.13/UPLOAD-OK" && "$HOME/code/esp32-lab/scripts/capture-serial.sh" --config "$HOME/.cache/esp32-lab/arduino/patched-3.3.13/arduino-cli.yaml" --port /dev/cu.usbserial-0001 --out "$HOME/code/esp32-lab/private/evidence/update-partition-label/patched-3.3.13/boot.txt" --seconds 20
LC_ALL=C grep -a -E 'INFO sketch=|^PART |^READY |SETUP_FAIL' "$HOME/code/esp32-lab/private/evidence/update-partition-label/patched-3.3.13/boot.txt"
```

Proceed only if all of these hold:
- `INFO ... core=3.3.13`;
- four `PART` lines: `first`, `second`, `fat`, `littlefs` at 0x190000/0x1A0000/0x1B0000/0x1C0000;
- `READY token=ERASE-TEST-PARTITIONS core=3.3.13`;
- no `SETUP_FAIL`.

**R-patched-3.3.13: run.** Owner approval required:

```sh
"$HOME/code/esp32-lab/scripts/capture-serial.sh" --config "$HOME/.cache/esp32-lab/arduino/patched-3.3.13/arduino-cli.yaml" --port /dev/cu.usbserial-0001 --out "$HOME/code/esp32-lab/private/evidence/update-partition-label/patched-3.3.13/run.txt" --seconds 120 --send-run-token
LC_ALL=C grep -a -E 'RUN_START |^RESULT |^STATE |^DONE |SETUP_FAIL' "$HOME/code/esp32-lab/private/evidence/update-partition-label/patched-3.3.13/run.txt"
```

**V-patched-3.3.13: read-back and verification** (owner, read-only):

```sh
esptool --chip esp32s3 -p /dev/cu.usbserial-0001 -b 230400 read-flash 0x190000 0x40000 "$HOME/code/esp32-lab/private/evidence/update-partition-label/patched-3.3.13/region.bin"
esptool --chip esp32s3 -p /dev/cu.usbserial-0001 -b 230400 read-flash 0x8000 0x1000 "$HOME/code/esp32-lab/private/evidence/update-partition-label/patched-3.3.13/table.bin"
esptool --chip esp32s3 -p /dev/cu.usbserial-0001 -b 230400 verify-flash 0x0 "$HOME/code/esp32-lab/build/patched-3.3.13/upload/update_label_repro.ino.bootloader.bin" 0x8000 "$HOME/code/esp32-lab/build/patched-3.3.13/upload/update_label_repro.ino.partitions.bin" 0xe000 "$HOME/.cache/esp32-lab/arduino/patched-3.3.13/user/hardware/espressif/esp32/tools/partitions/boot_app0.bin" 0x10000 "$HOME/code/esp32-lab/build/patched-3.3.13/upload/update_label_repro.ino.bin"
python3 "$HOME/code/esp32-lab/scripts/verify_readback.py" --table "$HOME/code/esp32-lab/build/patched-3.3.13/upload/update_label_repro.ino.partitions.bin" --dump "$HOME/code/esp32-lab/private/evidence/update-partition-label/patched-3.3.13/region.bin" --dump-offset 0x190000 --log "$HOME/code/esp32-lab/private/evidence/update-partition-label/patched-3.3.13/run.txt" --device-table "$HOME/code/esp32-lab/private/evidence/update-partition-label/patched-3.3.13/table.bin" --expect-core 3.3.13
python3 "$HOME/code/esp32-lab/scripts/parse_serial_log.py" "$HOME/code/esp32-lab/private/evidence/update-partition-label/patched-3.3.13/run.txt" > "$HOME/code/esp32-lab/private/evidence/update-partition-label/patched-3.3.13/summary.json"
```

### 5. `core-4.0.0`: current major release

| | |
|---|---|
| FQBN | `esp32:esp32:heltec_wifi_lora_32_V3:DebugLevel=debug,EraseFlash=none,UploadSpeed=230400` |
| Upload recipe (resolved) | esptool 5.3.1, via `tools/flasher.py` (diff-based fast reflash; stale `*_flashed.bin` references are deleted first); `--chip esp32s3 --baud 230400 --before default-reset --after hard-reset write-flash -z --flash-mode keep --flash-freq keep --flash-size keep`; no chip erase |
| Writes | 0x0 bootloader 20,096 B → 0x0000–0x4FFF; 0x8000 table 3,072 B → 0x8000–0x8FFF; 0xE000 `boot_app0.bin` 8,192 B → 0xE000–0xFFFF; 0x10000 app 383,008 B → 0x10000–0x6DFFF |
| Expected `DONE` | `ran=11 skipped=0 pass=4 fail=7 aborted=0` |
| Expected read-back | `first` holds `case11`; the other three test partitions erased |

**U-core-4.0.0: upload.** Owner approval required. The block stops before writing if the port, the board's MAC or any of the four artifacts doesn't match, and prints `UPLOAD-OK` only if the uploader succeeded. Replace the `mac_file` placeholder with the private backup's `mac.txt`:

```sh
(
umask 077
evidence="$HOME/code/esp32-lab/private/evidence/update-partition-label/core-4.0.0"
upload_dir="$HOME/code/esp32-lab/build/core-4.0.0/upload"
mac_file="/ABSOLUTE/PATH/TO/PRIVATE/BACKUP/mac.txt"
ports=( /dev/cu.usbserial-*(N) )
if [[ ${#ports} -ne 1 || "$ports[1]" != /dev/cu.usbserial-0001 ]]; then echo "STOP: expected exactly one USB-UART, /dev/cu.usbserial-0001"; exit 1; fi
echo "port ok: /dev/cu.usbserial-0001"
expected_mac="$(grep -Eio '([0-9a-f]{2}:){5}[0-9a-f]{2}' "$mac_file" | head -n 1 | tr '[:upper:]' '[:lower:]')"
device_macs="$(esptool --chip esp32s3 -p /dev/cu.usbserial-0001 -b 230400 --after hard-reset read-mac 2>&1 | grep -Eio '([0-9a-f]{2}:){5}[0-9a-f]{2}' | tr '[:upper:]' '[:lower:]' | sort -u)"
if [[ -z "$expected_mac" ]] || ! grep -Fqx "$expected_mac" <<< "$device_macs"; then echo "STOP: board MAC does not match the backup record"; exit 1; fi
echo "MAC matches the backup record"
printf '%s  %s\n' \
  1e854abeb0d88ba8a5a26a13444a4b9bb3d2bdec478cd3401aec878bef4c19bc "$HOME/code/esp32-lab/build/core-4.0.0/upload/update_label_repro.ino.bootloader.bin" \
  746955f95404d2dbf927a7d5c8ba7e2ce3980402c6d7e7dc27a625f780499e53 "$HOME/code/esp32-lab/build/core-4.0.0/upload/update_label_repro.ino.partitions.bin" \
  f94c5d786a7a8fab06ac5d10e33bf37711a6697636dc037559ea19cc410a17f0 "$HOME/.cache/esp32-lab/arduino/core-4.0.0/data/packages/esp32/hardware/esp32/4.0.0/tools/partitions/boot_app0.bin" \
  10293494e88083f69367e3f0619ea0fbc4a2ebf731ea88b3c2d9c219f1f0b202 "$HOME/code/esp32-lab/build/core-4.0.0/upload/update_label_repro.ino.bin" \
  | shasum -a 256 -c || { echo "STOP: upload artifact checksum mismatch"; exit 1; }
mkdir -p "$evidence" || { echo "STOP: cannot create the evidence folder"; exit 1; }
rm -f "$evidence/UPLOAD-OK" || { echo "STOP: cannot remove the stale UPLOAD-OK marker"; exit 1; }
[[ ! -e "$evidence/UPLOAD-OK" ]] || { echo "STOP: a stale UPLOAD-OK marker is still present"; exit 1; }
find "$upload_dir" -name '*_flashed.bin' -delete || { echo "STOP: cannot remove the fast-reflash reference files"; exit 1; }
[[ -z "$(find "$upload_dir" -name '*_flashed.bin' -print)" ]] || { echo "STOP: fast-reflash reference files remain"; exit 1; }
( set -o pipefail; arduino-cli --config-file "$HOME/.cache/esp32-lab/arduino/core-4.0.0/arduino-cli.yaml" \
  upload "$HOME/code/esp32-lab/experiments/update-partition-label/update_label_repro" \
  --input-dir "$upload_dir" \
  -b "esp32:esp32:heltec_wifi_lora_32_V3:DebugLevel=debug,EraseFlash=none,UploadSpeed=230400" \
  -p /dev/cu.usbserial-0001 -v 2>&1 \
  | tee "$evidence/upload-$(date -u +%Y%m%dT%H%M%SZ).txt" ) || { echo "STOP: the upload failed; do not continue"; exit 1; }
date -u +%Y-%m-%dT%H:%M:%SZ > "$evidence/UPLOAD-OK" || { echo "STOP: cannot write the UPLOAD-OK marker"; exit 1; }
echo UPLOAD-OK
)
```

**B-core-4.0.0: boot check** (owner, read-only for flash). Runs only after `UPLOAD-OK`. Start it, then press RST once within 5 seconds:

```sh
test -f "$HOME/code/esp32-lab/private/evidence/update-partition-label/core-4.0.0/UPLOAD-OK" && "$HOME/code/esp32-lab/scripts/capture-serial.sh" --config "$HOME/.cache/esp32-lab/arduino/core-4.0.0/arduino-cli.yaml" --port /dev/cu.usbserial-0001 --out "$HOME/code/esp32-lab/private/evidence/update-partition-label/core-4.0.0/boot.txt" --seconds 20
LC_ALL=C grep -a -E 'INFO sketch=|^PART |^READY |SETUP_FAIL' "$HOME/code/esp32-lab/private/evidence/update-partition-label/core-4.0.0/boot.txt"
```

Proceed only if all of these hold:
- `INFO ... core=4.0.0`;
- four `PART` lines: `first`, `second`, `fat`, `littlefs` at 0x190000/0x1A0000/0x1B0000/0x1C0000;
- `READY token=ERASE-TEST-PARTITIONS core=4.0.0`;
- no `SETUP_FAIL`.

**R-core-4.0.0: run.** Owner approval required:

```sh
"$HOME/code/esp32-lab/scripts/capture-serial.sh" --config "$HOME/.cache/esp32-lab/arduino/core-4.0.0/arduino-cli.yaml" --port /dev/cu.usbserial-0001 --out "$HOME/code/esp32-lab/private/evidence/update-partition-label/core-4.0.0/run.txt" --seconds 120 --send-run-token
LC_ALL=C grep -a -E 'RUN_START |^RESULT |^STATE |^DONE |SETUP_FAIL' "$HOME/code/esp32-lab/private/evidence/update-partition-label/core-4.0.0/run.txt"
```

**V-core-4.0.0: read-back and verification** (owner, read-only):

```sh
esptool --chip esp32s3 -p /dev/cu.usbserial-0001 -b 230400 read-flash 0x190000 0x40000 "$HOME/code/esp32-lab/private/evidence/update-partition-label/core-4.0.0/region.bin"
esptool --chip esp32s3 -p /dev/cu.usbserial-0001 -b 230400 read-flash 0x8000 0x1000 "$HOME/code/esp32-lab/private/evidence/update-partition-label/core-4.0.0/table.bin"
esptool --chip esp32s3 -p /dev/cu.usbserial-0001 -b 230400 verify-flash 0x0 "$HOME/code/esp32-lab/build/core-4.0.0/upload/update_label_repro.ino.bootloader.bin" 0x8000 "$HOME/code/esp32-lab/build/core-4.0.0/upload/update_label_repro.ino.partitions.bin" 0xe000 "$HOME/.cache/esp32-lab/arduino/core-4.0.0/data/packages/esp32/hardware/esp32/4.0.0/tools/partitions/boot_app0.bin" 0x10000 "$HOME/code/esp32-lab/build/core-4.0.0/upload/update_label_repro.ino.bin"
python3 "$HOME/code/esp32-lab/scripts/verify_readback.py" --table "$HOME/code/esp32-lab/build/core-4.0.0/upload/update_label_repro.ino.partitions.bin" --dump "$HOME/code/esp32-lab/private/evidence/update-partition-label/core-4.0.0/region.bin" --dump-offset 0x190000 --log "$HOME/code/esp32-lab/private/evidence/update-partition-label/core-4.0.0/run.txt" --device-table "$HOME/code/esp32-lab/private/evidence/update-partition-label/core-4.0.0/table.bin" --expect-core 4.0.0
python3 "$HOME/code/esp32-lab/scripts/parse_serial_log.py" "$HOME/code/esp32-lab/private/evidence/update-partition-label/core-4.0.0/run.txt" > "$HOME/code/esp32-lab/private/evidence/update-partition-label/core-4.0.0/summary.json"
```

## Failure indicators and responses

| Where | Indicator | Meaning | Response |
|---|---|---|---|
| U | `STOP: ...` before the upload line | Port, MAC or artifact check failed; nothing was written | Report which check stopped it. For a checksum stop, rebuild with `scripts/build-matrix.sh` and compare with PROVENANCE.md before asking again. |
| U | No `UPLOAD-OK` (esptool "No more data to read", "Failed to connect", fewer than four "Hash of data verified") | The uploader failed, possibly after a partial write | Stop: the B, R and V steps don't run. The board stays recoverable through ROM download mode (hold PRG, tap RST, release PRG). A retry or a restore is a new approval. |
| B | `SETUP_FAIL reason=...` | Running table is not the test layout | Do not send the token. Report the reason; the sketch erases nothing in this state. |
| B | `core=` differs from the variant | Wrong build uploaded | Stop and report. |
| B | Nothing printed | Port, baud or no reset | Check that only one port exists, press RST during the capture; console is 115200 baud on UART0. |
| R | No `RUN_START` | Token not received; nothing erased | Report; re-sending needs a new approval. |
| R | `aborted=1`, or a `RESULT` with `verdict=SETUP_FAIL` | Erase, erased-check or read failure | Stop; keep evidence; report. |
| R | `UNEXPECTED_CONTENT`, `MULTIPLE_WRITES`, `NO_WRITE`, `UPDATE_FAIL_WITH_WRITE` | Anomaly beyond the label bug | Stop; keep evidence; report. Do not retry. |
| R | `DONE` differs from the expected line | That is a finding, not a failure | Record it; do not re-run to "fix" it. |
| V | `verify_readback.py` exit 1 | Read-back disagrees with the sketch's report, the table, or the expected core | Keep evidence; report the `mismatches` list. |
| any | Board unresponsive or boot-looping | | Enter download mode (hold PRG, tap RST, release PRG) and restore (`X-restore`, approval). |

Optional read-only cross-checks with cardputer-lab's cardlab: `cardlab table show` on `table.bin`. See [portability-cardputer-tools.md](portability-cardputer-tools.md). Run them only on private read-backs.

## 5. Restoration (X-restore)

Proportionate to a disposable board: one full write of the private backup, then a read-only verify.

**Preconditions (owner):**
- Same board: the MAC from `flash-id` matches the backup's private record.
- The backup file's SHA-256 matches its private record.
- Only one board connected.

**X-restore approval text:**

> I approve X-restore: write the private verified full-flash backup (8 MiB) to the Heltec WiFi LoRa 32 V3 on `/dev/cu.usbserial-0001` at 0x0 with esptool at 230400 baud, keeping flash mode, frequency and size. This erases and rewrites the whole 8 MiB flash, replacing the experiment firmware and test partitions, and returns Meshtastic with its configuration. Afterwards a read-only verify-flash against the same file, then a reset.

Replace `/ABSOLUTE/PATH/TO/PRIVATE/flash.bin` with the path from the private backup note before pasting:

```sh
shasum -a 256 "/ABSOLUTE/PATH/TO/PRIVATE/flash.bin"
esptool --chip esp32s3 -p /dev/cu.usbserial-0001 -b 230400 write-flash --flash-mode keep --flash-freq keep --flash-size keep 0x0 "/ABSOLUTE/PATH/TO/PRIVATE/flash.bin"
esptool --chip esp32s3 -p /dev/cu.usbserial-0001 -b 230400 verify-flash 0x0 "/ABSOLUTE/PATH/TO/PRIVATE/flash.bin"
```

Then press RST (or power-cycle).

Expected:
- esptool reports "Hash of data verified" for the write and "Verification successful (digest matched)" for the verify;
- Meshtastic boots as before.

If the verify fails, stop and report; a second write is a new approval.

## 6. After the session

1. Keep raw captures and read-backs in `private/`.
2. Promote only `summary.json` contents (sanitized `RESULT`/`DONE`/`STATE` lines) and the verify verdicts into tracked findings in `docs/`.
3. Update the experiment README's states: hardware-validated only for variants whose run and read-back agreed.
4. Update the private upstream issue draft with the observed output and versions. Posting upstream needs separate approval.
