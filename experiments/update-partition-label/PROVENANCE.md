# Provenance: update-partition-label builds

> **Recorded:** 2026-12-04, macOS (arm64) host.
> **States:** all builds below are **automatically validated** (they compile and pass the host checks). All five were also **run on hardware** on 2026-12-04 with exactly the artifacts listed here: the upload gate checked their SHA-256, and `verify-flash` matched them before and after each run. See [the results](../../docs/update-partition-label-results.md).

## Host tools

| Tool | Version |
|---|---|
| Arduino CLI | 1.6.0 (Homebrew, built 2026-11-10) |
| Python | 3.15.2 (scripts use the standard library only) |
| Host C++ (tests) | Apple clang 21.0.0 |
| esptool for owner-run read-only commands | 5.7.0 (Homebrew) |

## Package index

- `https://espressif.github.io/arduino-esp32/package_esp32_index.json`, fetched 2026-12-04 13:53 UTC.
  - SHA-256 `545f2821e1bd1a84067c0ccb1de964478446f324b88d7e87eff0405aeab471b5`, 737,406 bytes.
  - It lists esp32:esp32 3.0.4 through 3.3.13 and 4.0.0 [V].
- Each environment re-downloads the index at install time; `scripts/toolchain.sh install` checks the version is listed before installing.

## Cores and toolchains

| Environment | Core | Tag commit | Platform archive SHA-256 (from index) | Xtensa GCC | ESP-IDF | esptool |
|---|---|---|---|---|---|---|
| core-3.3.1 | 3.3.1 | `54154c7806b9922cba24bdcd5b4086482f22209d` | `c4d46eb0ec73d3b24f43f69a2ae6d2097baae3a8b5c04989a6c81043845ffb67` | esp-14.2.0_20241119 (esp-x32 2411) | 5.5.1 (`idf-release_v5.5-129cd0d2-v4`) | 5.1.0 |
| core-3.3.2 | 3.3.2 | `ee98cf3ca1bccebcfb9e74ed906b51983e416202` | `8195ad45a35e0ebabe0985503f97bcfa4fe923b4aec4944ec0f2f84e4eb4acab` | esp-14.2.0_20250730 (esp-x32 2507) | 5.5.1 (`idf-release_v5.5-07e9bf49-v1`) | 5.1.0 |
| core-3.3.13 | 3.3.13 | `d5dda5840f16908e937f74377931f1f04e7cc346` | `291aad293e0b3e94a02de0df17f0fbd8c37e79d6c1312c8b33873155f279ba5c` | esp-14.4.0_20261030 (esp-x32 2610) | 5.5.6 (`esp32s3-libs` 3.3.13) | 5.3.1 |
| core-4.0.0 | 4.0.0 | `bc8ab15634eb0402d39e1e259a5a4a29be3e6e1c` | `94529fbcec06457dc84f04ce7e5b374e8a82b51b2bdb23ca9a2a719874350d25` | esp-15.2.0_20251204 (esp-x32 2512) | 6.1.1 (`esp32s3-libs` 4.0.0) | 5.3.1 |
| patched-3.3.13 | branch `lab/update-label-fix-3.3.13` at `93209168a4bcbaafc4cef19f55834b5100d3a0f0` (tag 3.3.13 + the patch) | — | (borrows core-3.3.13's tools read-only) | esp-14.4.0_20261030 | 5.5.6 | 5.3.1 |

Installed-tree digests (`scripts/toolchain.sh manifest <env>`: SHA-256 over the sorted per-file SHA-256 list) were unchanged before and after the patched builds:

| Environment | Files | Digest |
|---|---|---|
| core-3.3.1 | 1728 | `212d03330475dcad1115f085cb72aebd17f80cd1a802e433552473c6ba8ce37d` |
| core-3.3.2 | 1731 | `1819e3a2a789037336d3831885271aabb85be7634d344f3a61ee1e68703f5440` |
| core-3.3.13 | 2211 | `a1f271935405f2d376c3c8cd17bbb4a2b1855da80e2cb63f409a1db0832ac20b` |
| core-4.0.0 | 2431 | `da6034f175e73b00fbe19bc3ce48df19d4ce6dc34d85403ccfe4a7cf4abd058a` |
| patched-3.3.13 (worktree incl. `platform.local.txt`) | 2800 | `dcfc5a4653a5f48d1bdd375a7b8b07756406329cbfbb63cd5c3e39458a59133a` |

The global `~/Library/Arduino15` digest was identical before the installs and after all builds.

**Release versus tag [V, `diff -rq`, 2026-12-04].** The installed 3.3.13 package equals `git archive 3.3.13` except for:
- repository metadata, docs, tests and `tools/get.py` that the package omits;
- an added `installed.json` and `cores/esp32/core_version.h`. No compiled source includes it; it records `3.3.12-121-g327f4d417`, the parent of the tag's version-bump commit;
- `platform.txt`, whose 10 tool-path properties point at `{runtime.tools.*}`.

`patched_env.py` writes exactly those 10 properties into the worktree's `platform.local.txt`, resolved to core-3.3.13's tool directories.

**Patched versus control [V].**
- After path normalisation, the compile commands of patched-3.3.13 and core-3.3.13 are identical for all 66 translation units, apart from the `-DARDUINO_FQBN` vendor string (`espressif:` versus `esp32:`).
- `Updater.cpp` comes from the worktree, with 6 label lookups, instead of from the installed release, with 0 lookups and `(void)label`.
- The proposed `patch/update-honour-partition-label.diff` applies cleanly to the tag's `Updater.cpp`. The result is byte-identical to the branch's file (SHA-256 `4e295fbc6f7e7a6df6af4841c6e3d40ca0296195d7f319e0dee3c2cb92b52931`).
- `Updater.cpp` is byte-identical at 3.3.13, 4.0.0 and `master` `6793dff027`.
- The changed lines equal the earlier private issue draft's patch.

## Board configuration

- **Board:** Heltec WiFi LoRa 32(V3), `heltec_wifi_lora_32_V3`, at every core. ESP32-S3, `build.flash_size=8MB`, `build.partitions=default_8MB`.
- **No menus** for partition scheme, flash size or USB mode.
- **Serial console:** `build.usb_mode=1`, `build.cdc_on_boot=0`, so `Serial` is UART0, wired to the board's CP2102 USB-UART [V boards.txt at 3.3.1, 3.3.2, 3.3.13, 4.0.0].
- **Options set explicitly:** `DebugLevel=debug,EraseFlash=none,UploadSpeed=230400`.
  - `UploadSpeed=230400` because this board's USB-UART link fails esptool reads at 460800 and 921600 baud [V, owner observation, 2026-12-04]. The core's default is 921600.
- **Defaults, identical at every core:** `CPUFreq=240, LoopCore=1, EventsCore=1, LORAWAN_REGION=0, LoRaWanDebugLevel=0, LORAWAN_DEVEUI=0, LORAWAN_PREAMBLE_LENGTH=0, SLOW_CLK_TPYE=0`. The LoRaWAN options only add `-D` defines; the sketch never touches the radio.
- **Custom partitions:** `platform.txt` prebuild hook 3 copies the sketch folder's `partitions.csv` over the board default. Every build's `partitions.bin` decodes to exactly the CSV, with a valid MD5 [V].

## Artifacts

Sketch sources SHA-256 (`cat *.ino *.h partitions.csv`): `b33cc2e22df952a62962fdd0ef1e7d87456486623dd3da98f752bae8051ce41a`. `SOURCE_DATE_EPOCH=1796342400` (2026-12-04T00:00:00Z). Two consecutive full matrix builds produced byte-identical artifacts [V]. Without a pinned epoch only the embedded compile time, and the hashes derived from it, differ.

| Environment | File | Size (B) | SHA-256 |
|---|---|---|---|
| core-3.3.1 | bootloader | 20,224 | `f0733191bf618ec796115ecc378b5311264723f3d0a3650fd098e386ffd6531b` |
| core-3.3.1 | app (`.ino.bin`) | 326,480 | `7a637adf06f2a389d5b1e7d76eb23cac3df5091208e5e4b839416eec1db40173` |
| core-3.3.2 | bootloader | 20,224 | `643a37f935e12aefc7b265c2de821444b1b92310cb84d3e523b13871d3ed88d6` |
| core-3.3.2 | app | 308,400 | `b645f32578a25dd519d5f1bf2727be97f404204e445b72faf29f8ef6723f0b63` |
| core-3.3.13 | bootloader | 20,000 | `ac49562618058b86de5cb847ad0820731140d10ebb28753d3387a6849c90121b` |
| core-3.3.13 | app | 306,400 | `cb5bfe2b99c52133bc17d9e777bcabd69f3657c9bbdc509674c5e2c3204b95df` |
| core-4.0.0 | bootloader | 20,096 | `1e854abeb0d88ba8a5a26a13444a4b9bb3d2bdec478cd3401aec878bef4c19bc` |
| core-4.0.0 | app | 383,008 | `10293494e88083f69367e3f0619ea0fbc4a2ebf731ea88b3c2d9c219f1f0b202` |
| patched-3.3.13 | bootloader | 20,000 | `ac49562618058b86de5cb847ad0820731140d10ebb28753d3387a6849c90121b` |
| patched-3.3.13 | app | 306,336 | `34c88adb0c19d9d94463e4288515a83784c9808092e04ea8c71d28de3a7cd215` |
| all | partition table | 3,072 | `746955f95404d2dbf927a7d5c8ba7e2ce3980402c6d7e7dc27a625f780499e53` |
| all | installed core's `tools/partitions/boot_app0.bin` (each platform's own copy; all five identical) | 8,192 | `f94c5d786a7a8fab06ac5d10e33bf37711a6697636dc037559ea19cc410a17f0` |

Section sizes (text / data, bytes):

| Environment | text / data |
|---|---|
| 3.3.1 | 326,339 / 29,208 |
| 3.3.2 | 308,255 / 29,208 |
| 3.3.13 | 306,255 / 30,992 |
| 4.0.0 | 382,861 / 31,632 |
| patched | 306,195 / 30,992 |

- Every app fits the test layout's 0x180000 `factory` partition.
- No compiler warnings point at the sketch's files (`-Wall -Wextra`). The 3.3.2 build shows `-Wmissing-field-initializers` warnings from upstream IDF headers.

Each upload directory holds a `SHA256SUMS` of all four images the upload writes, by absolute path. That includes the platform's `boot_app0.bin`, which the uploader reads in place, not from the upload directory. `build/<env>/upload-recipe.json` records the resolved recipe. The U blocks in the hardware procedure embed the same four SHA-256 values, and `tests/test_owner_upload_blocks.py` checks them against the build when `build/` exists.

## Upload recipe (resolved per core)

**How it was resolved** [V, 2026-12-04]:
- For each environment, `scripts/build-matrix.sh` runs `arduino-cli compile --show-properties=expanded`, with the same isolated config and FQBN and `--build-path` set to the upload directory. `arduino-cli upload --input-dir` sets `build.path` to that directory too. That was [I] when the recipe was resolved. It was exercised on 2026-12-04 by the owner's uploads, whose esptool output matches the resolved recipe (see Limitations).
- This resolves the recipe from that core's own `platform.txt` and `boards.txt`. `--show-properties` was checked not to modify the directory.
- `scripts/upload_recipe.py` expands the tool pattern and lists every write.

| Environment | Uploader chain | esptool | Images (offset ← file) |
|---|---|---|---|
| core-3.3.1 | `esptool` directly | 5.1.0 (bundled) | 0x0 ← build bootloader; 0x8000 ← build table; 0xE000 ← `3.3.1/tools/partitions/boot_app0.bin`; 0x10000 ← build app |
| core-3.3.2 | `esptool` directly | 5.1.0 | same four, with 3.3.2's `boot_app0.bin` |
| core-3.3.13 | `python3 tools/flasher.py --esptool … --build-dir <upload dir>` then esptool | 5.3.1 | same four, with 3.3.13's `boot_app0.bin` |
| core-4.0.0 | `flasher.py` then esptool | 5.3.1 | same four, with 4.0.0's `boot_app0.bin` |
| patched-3.3.13 | the worktree's `flasher.py` then core-3.3.13's esptool (via `platform.local.txt`) | 5.3.1 | same four, with the worktree's `boot_app0.bin` |

**Shared by every core:**
- `--chip esp32s3 --port <port> --baud 230400 --before default-reset --after hard-reset write-flash -z --flash-mode keep --flash-freq keep --flash-size keep`;
- `upload.erase_cmd` empty, so there is no chip erase;
- `upload.flags` and `upload.extra_flags` empty;
- no unresolved placeholders.

**Differences between cores:**
- the uploader chain: `flasher.py` from 3.3.13 on. It adds `--diff-with` fast reflash when `*_flashed.bin` references exist in the upload directory, which the U blocks delete first;
- the esptool version;
- the bootloader image.

`boot_app0.bin` is byte-identical across all five platforms.

## Reproduce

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

Notes:
- `--create-branch` creates `lab/update-label-fix-3.3.13` from tag 3.3.13 in the fork clone, by applying the diff. Without the flag the script requires the existing branch.
- **Time and disk** (2026-12-04): the four installs took 14 minutes in total. They use 21.4 GB of environments plus a 5.8 GB shared download cache under `~/.cache/esp32-lab`. The patched environment adds 185 MB; `build/` holds 306 MB.

## Limitations

- **Machine-specific checksums.** They are reproducible on this machine with these paths. A different checkout or cache path may change the binaries, since absolute source paths are embedded [I].
- **`arduino-cli upload` exercised on hardware (2026-12-04).** The owner ran it for all five environments. The recipe above was resolved from properties before that. Each upload's esptool output matched it [V hw]:
  - the bundled esptool version (5.1.0, or 5.3.1 behind `flasher.py` from 3.3.13);
  - `--baud 230400 --before default-reset --after hard-reset write-flash --flash-mode keep`;
  - exactly four writes at 0x0, 0x8000, 0xE000 and 0x10000, sized as in Artifacts.

  See [the results](../../docs/update-partition-label-results.md).
- **Earlier preview attempt.** An attempt to preview it with an `echo` recipe failed at port lookup: arduino-cli 1.6 resolves port metadata through serial discovery even with `-l serial`. It enumerated the system's serial ports but opened none. It was not repeated; the real uploads above superseded it.

## Package version vs runtime-reported version

| Core package (`platform.txt`) | Runtime macro (`esp_arduino_version.h`) | Note |
|---|---|---|
| 3.3.1 | 3.3.0 | Upstream tag `3.3.1` sets `ESP_ARDUINO_VERSION_PATCH 0` [V]; owner-accepted exception; the control is not rebuilt |
| 3.3.2 | 3.3.2 | |
| 3.3.13 | 3.3.13 | |
| 4.0.0 | 4.0.0 | |
