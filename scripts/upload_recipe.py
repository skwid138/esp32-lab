#!/usr/bin/env python3
"""upload_recipe.py — resolve the effective serial upload recipe of a build.

Reads the output of `arduino-cli compile --show-properties=expanded` run with
the same isolated config, FQBN and --build-path as the later
`arduino-cli upload --input-dir <dir>` (both set build.path to that dir), and
reports exactly what the upload will run and write: the uploader command,
esptool options, and every (offset, file) image with its size and SHA-256,
including platform files such as boot_app0.bin. Never runs the uploader.

Exit codes: 0 resolved, every image present, no chip erase; 1 an image is
missing, the recipe erases the chip, or no write-flash images were found;
2 usage or unreadable input.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shlex
import sys
from pathlib import Path

HEX = re.compile(r"^0x[0-9a-fA-F]+$")
TOOL_PLACEHOLDERS = ("{path}", "{cmd}", "{upload.flash_prefix}", "{upload.pattern_args}")


def parse_properties(text: str) -> dict[str, str]:
    props = {}
    for line in text.splitlines():
        if "=" in line and not line.startswith("#"):
            key, value = line.split("=", 1)
            props[key.strip()] = value.strip()
    return props


def resolve(props: dict[str, str], port: str) -> dict:
    tool = props.get("upload.tool.default") or props.get("upload.tool")
    if not tool:
        raise ValueError("no upload.tool in properties")
    prefix = f"tools.{tool}."
    pattern = props.get(prefix + "upload.pattern")
    if not pattern:
        raise ValueError(f"no {prefix}upload.pattern in properties")
    values = {
        "{path}": props.get(prefix + "path", ""),
        "{cmd}": props.get(prefix + "cmd", ""),
        "{upload.flash_prefix}": props.get(prefix + "upload.flash_prefix", ""),
        "{upload.pattern_args}": props.get(prefix + "upload.pattern_args", ""),
    }
    command = pattern
    # pattern_args last: it is the only value that itself contains {serial.port}.
    for key in TOOL_PLACEHOLDERS:
        command = command.replace(key, values[key])
    command = command.replace("{serial.port}", port)
    leftover = re.findall(r"\{[a-z0-9_.-]+\}", command)
    tokens = shlex.split(command)

    images = []
    if "write-flash" in tokens or "write_flash" in tokens:
        start = tokens.index("write-flash" if "write-flash" in tokens else "write_flash") + 1
        rest = tokens[start:]
        i = 0
        while i < len(rest):
            if HEX.match(rest[i]) and i + 1 < len(rest):
                images.append({"offset": rest[i].lower(), "path": rest[i + 1]})
                i += 2
            else:
                i += 1
    else:
        start = len(tokens)

    def option(name: str) -> str | None:
        return tokens[tokens.index(name) + 1] if name in tokens[:-1] else None

    write_opts = tokens[start:]
    return {
        "tool": tool,
        "uses_flasher_wrapper": "flasher.py" in command,
        "esptool": next((t for t in tokens if t.endswith("/esptool") or t.endswith("/esptool.py")), None),
        "chip": option("--chip"),
        "baud": option("--baud"),
        "before": option("--before"),
        "after": option("--after"),
        "erase_all": any(t in ("-e", "--erase-all") for t in write_opts),
        "compressed": "-z" in write_opts or "--compress" in write_opts,
        "flash_mode": option("--flash-mode"),
        "flash_freq": option("--flash-freq"),
        "flash_size": option("--flash-size"),
        "upload_speed_property": props.get("upload.speed"),
        "erase_cmd_property": props.get("upload.erase_cmd", ""),
        "unresolved_placeholders": leftover,
        "images": images,
        "command": tokens,
    }


def describe_images(images: list[dict]) -> list[str]:
    problems = []
    for image in images:
        p = Path(image["path"])
        if p.is_file():
            data = p.read_bytes()
            image["size"] = len(data)
            image["sha256"] = hashlib.sha256(data).hexdigest()
        else:
            image["size"] = None
            image["sha256"] = None
            problems.append(f"missing image {image['path']} at {image['offset']}")
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Resolve the effective upload recipe from arduino-cli --show-properties output.",
        epilog="Exit codes: 0 resolved; 1 missing image, chip erase or no images; 2 usage.",
    )
    parser.add_argument("properties", type=Path, help="output of arduino-cli compile --show-properties=expanded")
    parser.add_argument("--port", default="SERIAL_PORT", help="port to substitute for {serial.port} (default: SERIAL_PORT)")
    parser.add_argument("--sums-out", type=Path, help="write a shasum -c file listing every image by absolute path")
    args = parser.parse_args(argv)

    try:
        props = parse_properties(args.properties.read_text(encoding="utf-8"))
        recipe = resolve(props, args.port)
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    problems = describe_images(recipe["images"])
    if not recipe["images"]:
        problems.append("no write-flash images in the upload recipe")
    if recipe["erase_all"] or recipe["erase_cmd_property"]:
        problems.append("the upload recipe erases the whole chip")
    if recipe["unresolved_placeholders"]:
        problems.append("unresolved placeholders: " + ", ".join(recipe["unresolved_placeholders"]))

    if args.sums_out and not problems:
        lines = [f"{i['sha256']}  {os.path.abspath(i['path'])}" for i in recipe["images"]]
        args.sums_out.write_text("\n".join(lines) + "\n")

    json.dump({"version": 1, **recipe, "problems": problems, "ok": not problems}, sys.stdout, indent=2)
    sys.stdout.write("\n")
    return 0 if not problems else 1


if __name__ == "__main__":
    sys.exit(main())
