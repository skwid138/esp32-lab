#!/usr/bin/env python3
"""check_partitions.py — validate an ESP32 partition table against a flash size.

Reads a partitions CSV (gen_esp32part format) or a binary partition table
(partitions.bin, or a 0xC00-byte read-back from flash offset 0x8000), checks
offsets, sizes, alignment, overlaps and the flash size, and optionally that it
is the update-label test layout. Prints JSON (top-level "version": 1).

Exit codes: 0 valid, 1 invalid (or tables differ), 2 usage.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import struct
import sys
from pathlib import Path

TABLE_OFFSET = 0x8000
TABLE_MAX_LEN = 0xC00
FIRST_FREE = 0x9000  # partitions may start right after the 4 KiB table sector
APP_ALIGN = 0x10000
DATA_ALIGN = 0x1000
ENTRY = struct.Struct("<2sBBII16sI")
ENTRY_MAGIC = b"\xaa\x50"
MD5_MAGIC = b"\xeb\xeb"

TYPES = {"app": 0x00, "data": 0x01}
APP_SUBTYPES = {"factory": 0x00, "test": 0x20, **{f"ota_{i}": 0x10 + i for i in range(16)}}
DATA_SUBTYPES = {
    "ota": 0x00,
    "phy": 0x01,
    "nvs": 0x02,
    "coredump": 0x03,
    "nvs_keys": 0x04,
    "efuse": 0x05,
    "undefined": 0x06,
    "esphttpd": 0x80,
    "fat": 0x81,
    "spiffs": 0x82,
    "littlefs": 0x83,
}
FS_SUBTYPES = {0x81, 0x82, 0x83}
FLAGS = {"encrypted": 0x1, "readonly": 0x2}

# The update-label test layout: exactly these file system partitions.
TEST_LAYOUT = {"first": 0x82, "second": 0x82, "fat": 0x81, "littlefs": 0x83}
FLASH_SIZES = [1 << 20, 2 << 20, 4 << 20, 8 << 20, 16 << 20, 32 << 20]


class TableError(ValueError):
    pass


def parse_int(text: str) -> int:
    t = text.strip()
    m = re.fullmatch(r"(?i)(0x[0-9a-f]+|\d+)\s*([km]?)", t)
    if not m:
        raise TableError(f"not a number: {text!r}")
    value = int(m.group(1), 0)
    return value * {"": 1, "k": 1024, "m": 1024 * 1024}[m.group(2).lower()]


def parse_csv(text: str) -> list[dict]:
    entries = []
    for lineno, raw in enumerate(text.splitlines(), 1):
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        fields = [f.strip() for f in line.split(",")]
        fields += [""] * (6 - len(fields))
        name, ptype, subtype, offset, size, flags = fields[:6]
        if not offset:
            raise TableError(f"line {lineno}: offset must be explicit for {name!r}")
        if ptype not in TYPES:
            raise TableError(f"line {lineno}: unknown type {ptype!r}")
        subtypes = APP_SUBTYPES if ptype == "app" else DATA_SUBTYPES
        if subtype in subtypes:
            sub = subtypes[subtype]
        else:
            try:
                sub = parse_int(subtype)
            except TableError:
                raise TableError(f"line {lineno}: unknown subtype {subtype!r}") from None
        flag_value = 0
        for flag in filter(None, (f.strip() for f in flags.split(":"))):
            if flag not in FLAGS:
                raise TableError(f"line {lineno}: unknown flag {flag!r}")
            flag_value |= FLAGS[flag]
        entries.append(
            {
                "name": name,
                "type": TYPES[ptype],
                "subtype": sub,
                "offset": parse_int(offset),
                "size": parse_int(size),
                "flags": flag_value,
            }
        )
    return entries


def parse_bin(data: bytes) -> tuple[list[dict], dict]:
    """Decode a binary table. Returns (entries, {"md5_present", "md5_ok"})."""
    entries = []
    md5 = {"md5_present": False, "md5_ok": None}
    for pos in range(0, min(len(data), TABLE_MAX_LEN), ENTRY.size):
        chunk = data[pos : pos + ENTRY.size]
        if len(chunk) < ENTRY.size or chunk == b"\xff" * ENTRY.size:
            break
        if chunk[:2] == MD5_MAGIC:
            md5["md5_present"] = True
            md5["md5_ok"] = hashlib.md5(data[:pos]).digest() == chunk[16:32]
            break
        magic, ptype, sub, offset, size, label, flags = ENTRY.unpack(chunk)
        if magic != ENTRY_MAGIC:
            raise TableError(f"bad entry magic at table offset 0x{pos:x}")
        entries.append(
            {
                "name": label.split(b"\0", 1)[0].decode("ascii", "replace"),
                "type": ptype,
                "subtype": sub,
                "offset": offset,
                "size": size,
                "flags": flags,
            }
        )
    return entries, md5


def load_table(path: Path) -> tuple[list[dict], dict]:
    raw = path.read_bytes()
    if path.suffix.lower() == ".csv":
        return parse_csv(raw.decode("utf-8")), {"md5_present": None, "md5_ok": None}
    return parse_bin(raw)


def check(entries: list[dict], flash_size: int, test_layout: bool) -> list[str]:
    errors = []
    names = set()
    previous_end = FIRST_FREE
    for e in entries:
        name = e["name"]
        if not name or len(name.encode()) > 16:
            errors.append(f"{name!r}: name must be 1..16 bytes")
        if name in names:
            errors.append(f"{name}: duplicate name")
        names.add(name)
        align = APP_ALIGN if e["type"] == TYPES["app"] else DATA_ALIGN
        if e["offset"] % align:
            errors.append(f"{name}: offset 0x{e['offset']:x} not aligned to 0x{align:x}")
        if e["size"] <= 0 or e["size"] % DATA_ALIGN:
            errors.append(f"{name}: size 0x{e['size']:x} not a positive multiple of 0x{DATA_ALIGN:x}")
        if e["offset"] < previous_end:
            errors.append(f"{name}: offset 0x{e['offset']:x} overlaps or precedes 0x{previous_end:x}")
        end = e["offset"] + e["size"]
        if end > flash_size:
            errors.append(f"{name}: ends at 0x{end:x}, beyond flash size 0x{flash_size:x}")
        previous_end = max(previous_end, end)
    if not any(e["type"] == TYPES["app"] for e in entries):
        errors.append("no app partition")
    if test_layout:
        fs = {e["name"]: e for e in entries if e["type"] == TYPES["data"] and e["subtype"] in FS_SUBTYPES}
        for name, sub in TEST_LAYOUT.items():
            if name not in fs:
                errors.append(f"test layout: missing {name}")
            elif fs[name]["subtype"] != sub:
                errors.append(f"test layout: {name} has subtype 0x{fs[name]['subtype']:02x}, expected 0x{sub:02x}")
            elif fs[name]["size"] < 0x2000:
                errors.append(f"test layout: {name} smaller than two sectors")
        for name in sorted(set(fs) - set(TEST_LAYOUT)):
            errors.append(f"test layout: unexpected file system partition {name}")
    return errors


def comparable(entries: list[dict]) -> list[tuple]:
    return [(e["name"], e["type"], e["subtype"], e["offset"], e["size"], e["flags"]) for e in entries]


def describe(entries: list[dict]) -> list[dict]:
    return [
        {
            "name": e["name"],
            "type": e["type"],
            "subtype": f"0x{e['subtype']:02x}",
            "offset": f"0x{e['offset']:x}",
            "size": f"0x{e['size']:x}",
            "end": f"0x{e['offset'] + e['size']:x}",
            "flags": e["flags"],
        }
        for e in entries
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Validate an ESP32 partition table (CSV or binary) against a flash size.",
        epilog="Exit codes: 0 valid, 1 invalid or tables differ, 2 usage.",
    )
    parser.add_argument("table", type=Path, help="partitions.csv, partitions.bin, or a read-back of 0x8000")
    parser.add_argument("--flash-size", default="8M", help="flash size, e.g. 8M, 4M, 0x800000 (default 8M)")
    parser.add_argument("--test-layout", action="store_true", help="also require the update-label test layout")
    parser.add_argument("--compare", type=Path, help="another table (CSV or binary) that must have identical entries")
    args = parser.parse_args(argv)

    try:
        flash_size = parse_int(args.flash_size)
        entries, md5 = load_table(args.table)
        errors = check(entries, flash_size, args.test_layout)
        if md5["md5_present"] and not md5["md5_ok"]:
            errors.append("binary table MD5 does not match its entries")
        compare = None
        if args.compare:
            other, other_md5 = load_table(args.compare)
            same = comparable(entries) == comparable(other)
            compare = {"table": str(args.compare), "identical_entries": same, "md5_ok": other_md5["md5_ok"]}
            if not same:
                errors.append(f"entries differ from {args.compare}")
            if other_md5["md5_present"] and not other_md5["md5_ok"]:
                errors.append(f"{args.compare}: MD5 does not match its entries")
    except (OSError, TableError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2 if isinstance(exc, OSError) else 1

    end = max((e["offset"] + e["size"] for e in entries), default=0)
    min_flash = next((s for s in FLASH_SIZES if s >= end), None)
    result = {
        "version": 1,
        "table": str(args.table),
        "flash_size": f"0x{flash_size:x}",
        "entries": describe(entries),
        "end": f"0x{end:x}",
        "min_flash_size_mb": (min_flash >> 20) if min_flash else None,
        "md5_ok": md5["md5_ok"],
        "compare": compare,
        "errors": errors,
        "ok": not errors,
    }
    json.dump(result, sys.stdout, indent=2)
    sys.stdout.write("\n")
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
