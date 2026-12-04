# Portability of cardputer-lab's flash tools to a Heltec WiFi LoRa 32 V3

> **Date:** 2026-12-04.
> **Tools:** cardputer-lab `tools/cardlab` and `tools/recovery` at `main` `aab62e7`.
> **How it was run:** read-only, on a private full-flash backup of a Heltec WiFi LoRa 32 V3 (ESP32-S3, 8 MB) running Meshtastic. Neither the tools nor the image were modified.
> **Status:** findings and a proposal only. Nothing in cardputer-lab changes for this experiment.

## Findings [V, observed]

| Tool | Result on the Heltec image | Portable? |
|---|---|---|
| `cardlab table show` | Valid table, decoded correctly | Yes |
| `cardlab image verify` | All generic checks pass: image size, bootloader valid and ESP32-S3, partition table valid, boot-app valid and ESP32-S3, otadata selection. Only `meshcore_identity_present` fails, which is MeshCore-specific and not applicable | Generic checks yes; identity check no |
| `cardlab image verify --resident spiffs` | Not applicable: Meshtastic's data partition is not a MeshCore SPIFFS volume | No (Cardputer/MeshCore-specific) |
| `cardlab fw inspect` (full image) | Recognised, app image valid, ESP32-S3, partition table valid | Yes |
| `recovery.sh` `esp()` | Hard-codes `--chip esp32s3` and esptool's default baud. Works on this S3, but this board's USB-UART link fails esptool reads at 460800 and 921600 baud and needs 230400 or lower | Needs a configurable baud and chip |
| `macrec`, `security_ok` | Work on ESP32-S3 | Yes |
| `rgate`, `fgate`, `pgate`, `egate`, `rbind`, session model | Encode the Cardputer layout, MeshCore identity and recovery model | No; don't reuse |

The image-size check passes only because both boards have 8 MiB of flash.

## Use in this experiment

- **Post-run read-backs:** `cardlab table show` can read the 0x8000–0x8FFF table read-back and `cardlab fw inspect` an app read-back, read-only, alongside `scripts/verify_readback.py`. They are optional cross-checks; the experiment doesn't depend on them.
- **Not reused:** the Cardputer gates, layout assumptions and identity checks.

## Proposal (not started; needs owner approval)

A later generic extraction, usable by both labs, covering:
- an esptool wrapper with configurable chip, port and baud;
- MAC and security-state capture into private notes;
- partition-table and ESP application-image parsing;
- full-flash backup with verify-flash plus SHA-256, and a matching restore with verify.

Where it would live (`~/code/scripts`, a shared package, or one lab importing from the other) is an open owner decision.
