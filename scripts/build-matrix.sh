#!/usr/bin/env bash
# build-matrix.sh — compile update_label_repro in every isolated environment.
#
# Host only: compiles, records sizes and SHA-256s, checks the generated
# partition table. Never uploads or opens a serial port.

set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
readonly SCRIPT_DIR REPO_ROOT

readonly BOARD="heltec_wifi_lora_32_V3"
# Debug level makes the Updater log the partition it selected; EraseFlash=none
# keeps uploads from erasing the whole chip; 230400 baud is the fastest rate
# that this board's USB-UART link reads reliably with esptool.
readonly BOARD_OPTIONS="DebugLevel=debug,EraseFlash=none,UploadSpeed=230400"
readonly DEFAULT_ENVS="core-3.3.1 core-3.3.2 core-3.3.13 core-4.0.0 patched-3.3.13"
readonly DEFAULT_SOURCE_DATE_EPOCH=1796342400 # 2026-12-04T00:00:00Z

die() {
  printf 'error: %s\n' "$*" >&2
  exit 1
}
die_usage() {
  printf 'usage: %s\n' "$*" >&2
  exit 2
}
die_missing_dep() {
  printf 'missing dependency: %s (%s)\n' "$1" "$2" >&2
  exit 3
}
info() { printf '%s\n' "$*" >&2; }

usage() {
  cat <<'EOF'
Usage: build-matrix.sh [--env <env>]... [--sketch <dir>] [--out <dir>]

Compiles the update-label reproduction sketch in each isolated environment
(see scripts/toolchain.sh) for the Heltec WiFi LoRa 32 V3 and prints a JSON
summary: FQBN, sizes, SHA-256 of each upload artifact, partition-table check.

Options:
  --env <env>     Environment to build (repeatable). Default: core-3.3.1
                  core-3.3.2 core-3.3.13 core-4.0.0 patched-3.3.13.
  --sketch <dir>  Sketch folder (default: the experiment's update_label_repro).
  --out <dir>     Output root (default: <repo>/build). Per environment:
                  <out>/<env>/work (build path, compile.log) and
                  <out>/<env>/upload (the files an upload uses).
  -h, --help      Show this help.

Never uploads, erases or opens a serial port.
Exit codes: 0 all builds passed, 1 a build or check failed, 2 usage,
3 missing dependency.
EOF
}

fqbn_for() {
  case "$1" in
    core-*) printf 'esp32:esp32:%s:%s\n' "$BOARD" "$BOARD_OPTIONS" ;;
    patched-*) printf 'espressif:esp32:%s:%s\n' "$BOARD" "$BOARD_OPTIONS" ;;
  esac
}

sha256_of() { shasum -a 256 "$1" | cut -d' ' -f1; }
size_of() { wc -c <"$1" | tr -d ' '; }

build_one() {
  local env="$1" sketch="$2" out="$3" fqbn work upload logs json rc name
  fqbn="$(fqbn_for "$env")"
  work="$out/$env/work"
  upload="$out/$env/upload"
  logs="$out/$env"
  name="$(basename "$sketch")"
  rm -rf "$work" "$upload"
  mkdir -p "$work" "$upload" || die "cannot create $work"
  info "building $env ($fqbn)"
  # Logs live beside the build path, because --clean empties the build path.
  json="$("$SCRIPT_DIR/toolchain.sh" cli "$env" -- compile --fqbn "$fqbn" \
    --build-path "$work" --output-dir "$upload" --warnings all --clean --json "$sketch" 2>"$logs/compile.stderr")"
  rc=$?
  printf '%s\n' "$json" >"$logs/compile.json"
  printf '%s' "$json" | jq -r '.compiler_out // empty, .compiler_err // empty' >"$logs/compile.log" 2>/dev/null
  if [[ $rc -ne 0 ]] || [[ "$(printf '%s' "$json" | jq -r '.success // false')" != "true" ]]; then
    jq -n --arg env "$env" --arg fqbn "$fqbn" --arg log "$logs/compile.log" \
      '{env: $env, fqbn: $fqbn, ok: false, log: $log}'
    return 1
  fi

  # The sketch-folder partitions.csv must be the table that was built.
  local table_check table_ok
  table_check="$(python3 "$SCRIPT_DIR/check_partitions.py" "$upload/$name.ino.partitions.bin" \
    --test-layout --compare "$sketch/partitions.csv")"
  table_ok=$?

  # Warnings that point at the sketch's own files (core warnings are upstream's).
  local sketch_warnings
  sketch_warnings="$(grep -cE "($name\\.ino|repro_core\\.h):[0-9]+:[0-9]+: warning" "$logs/compile.log" || true)"

  # Which Updater.cpp was compiled (installed release or override worktree),
  # and how many of its file system lookups pass the label.
  local dep obj updater_src="" updater_sha="" updater_obj_sha="" label_lookups=-1 void_label=false
  dep="$(find "$work" -name 'Updater.cpp.d' | head -1)"
  obj="$(find "$work" -name 'Updater.cpp.o' | head -1)"
  [[ -n "$obj" ]] && updater_obj_sha="$(sha256_of "$obj")"
  if [[ -n "$dep" ]]; then
    updater_src="$(grep -oE '[^ ]*/libraries/Update/src/Updater\.cpp' "$dep" | head -1)"
  fi
  if [[ -f "$updater_src" ]]; then
    updater_sha="$(sha256_of "$updater_src")"
    label_lookups="$(grep -cE 'esp_partition_find_first\(ESP_PARTITION_TYPE_DATA, ESP_PARTITION_SUBTYPE_DATA_[A-Z]+, label\)' "$updater_src" || true)"
    grep -q '(void)label;' "$updater_src" && void_label=true
  fi

  # The application must fit the test layout's factory partition.
  local app_size factory_size app_fits=false
  app_size="$(size_of "$upload/$name.ino.bin")"
  factory_size="$(printf '%s' "$table_check" | jq -r '[.entries[] | select(.name == "factory") | .size][0] // "0x0"')"
  [[ "$app_size" -le $((factory_size)) ]] && app_fits=true

  local artifacts="[]" f
  for f in "$upload/$name.ino.bootloader.bin" "$upload/$name.ino.partitions.bin" "$upload/$name.ino.bin" "$upload/$name.ino.merged.bin" "$upload/$name.ino.elf"; do
    [[ -f "$f" ]] || continue
    artifacts="$(printf '%s' "$artifacts" | jq --arg f "$(basename "$f")" --arg sha "$(sha256_of "$f")" \
      --argjson size "$(size_of "$f")" '. + [{file: $f, size: $size, sha256: $sha}]')"
  done

  # The effective upload recipe, resolved by arduino-cli from this core's
  # platform.txt and boards.txt with the same config, FQBN and build path that
  # `upload --input-dir "$upload"` uses. SHA256SUMS lists every image it
  # writes by absolute path, including the platform's boot_app0.bin.
  local recipe recipe_ok=1
  rm -f "$upload/SHA256SUMS"
  if "$SCRIPT_DIR/toolchain.sh" cli "$env" -- compile --fqbn "$fqbn" --show-properties=expanded \
    --build-path "$upload" "$sketch" >"$logs/upload-properties.txt" 2>"$logs/upload-properties.stderr"; then
    recipe="$(python3 "$SCRIPT_DIR/upload_recipe.py" "$logs/upload-properties.txt" --sums-out "$upload/SHA256SUMS")"
    recipe_ok=$?
  fi
  [[ -n "${recipe:-}" ]] || recipe='{"ok": false, "images": [], "problems": ["show-properties failed"]}'
  printf '%s\n' "$recipe" >"$logs/upload-recipe.json"
  # Exactly the four images, with the three build outputs taken from $upload.
  if [[ "$(printf '%s' "$recipe" | jq -r --arg up "$upload/$name.ino" '
    [.images[] | .offset] == ["0x0", "0x8000", "0xe000", "0x10000"]
    and .images[0].path == ($up + ".bootloader.bin")
    and .images[1].path == ($up + ".partitions.bin")
    and .images[3].path == ($up + ".bin")
    and (.images[2].path | endswith("/tools/partitions/boot_app0.bin"))')" != "true" ]]; then
    recipe_ok=1
  fi

  printf '%s' "$json" | jq --arg env "$env" --arg fqbn "$fqbn" --arg upload "$upload" \
    --argjson artifacts "$artifacts" --argjson table "$table_check" --argjson table_ok "$table_ok" \
    --argjson sketch_warnings "${sketch_warnings:-0}" --arg updater_src "$updater_src" \
    --arg updater_sha "$updater_sha" --arg updater_obj_sha "$updater_obj_sha" --argjson label_lookups "${label_lookups:--1}" \
    --argjson void_label "$void_label" --argjson app_size "$app_size" --arg factory_size "$factory_size" \
    --argjson app_fits "$app_fits" --argjson recipe "$recipe" --argjson recipe_ok "$recipe_ok" '
    {
      env: $env,
      fqbn: $fqbn,
      ok: ($table_ok == 0 and $app_fits and $recipe_ok == 0),
      upload_dir: $upload,
      board_platform: (.builder_result.board_platform // .board_platform),
      build_platform: (.builder_result.build_platform // .build_platform),
      sections: [(.builder_result.executable_sections_size // .executable_sections_size // [])[] | {name, size, max_size}],
      sketch_warnings: $sketch_warnings,
      updater: {source: $updater_src, sha256: $updater_sha, object_sha256: $updater_obj_sha, fs_lookups_passing_label: $label_lookups, void_label: $void_label},
      app: {size: $app_size, factory_partition_size: $factory_size, fits: $app_fits},
      upload_recipe: ($recipe | {ok, uses_flasher_wrapper, esptool, chip, baud, before, after, erase_all, compressed,
        flash_mode, flash_freq, flash_size, problems, images: [.images[] | {offset, path, size, sha256}]}),
      partition_table: {ok: $table.ok, identical_to_csv: $table.compare.identical_entries, md5_ok: $table.md5_ok, errors: $table.errors},
      artifacts: $artifacts
    }'
  [[ $table_ok -eq 0 && "$app_fits" == true && $recipe_ok -eq 0 ]]
}

main() {
  local envs=() sketch="$REPO_ROOT/experiments/update-partition-label/update_label_repro" out="$REPO_ROOT/build"
  while [[ $# -gt 0 ]]; do
    case "$1" in
      -h | --help)
        usage
        exit 0
        ;;
      --env)
        [[ $# -ge 2 ]] || die_usage "--env needs a value"
        envs+=("$2")
        shift 2
        ;;
      --sketch)
        [[ $# -ge 2 ]] || die_usage "--sketch needs a value"
        sketch="$2"
        shift 2
        ;;
      --out)
        [[ $# -ge 2 ]] || die_usage "--out needs a value"
        out="$2"
        shift 2
        ;;
      *) die_usage "unknown argument '$1' (see --help)" ;;
    esac
  done
  if [[ ${#envs[@]} -eq 0 ]]; then
    # shellcheck disable=SC2206 # fixed, space-separated list of env names
    envs=($DEFAULT_ENVS)
  fi
  command -v jq >/dev/null 2>&1 || die_missing_dep jq "brew install jq"
  command -v python3 >/dev/null 2>&1 || die_missing_dep python3 "brew install python"
  [[ -f "$sketch/partitions.csv" ]] || die "no partitions.csv in $sketch"

  # The core embeds __DATE__/__TIME__; GCC takes them from SOURCE_DATE_EPOCH,
  # which makes repeated builds from the same paths byte-identical. A fixed
  # default keeps recorded checksums stable across unrelated commits.
  export SOURCE_DATE_EPOCH="${SOURCE_DATE_EPOCH:-$DEFAULT_SOURCE_DATE_EPOCH}"

  local results="[]" r failed=0 env
  for env in "${envs[@]}"; do
    r="$(build_one "$env" "$sketch" "$out")" || failed=1
    [[ -n "$r" ]] || r="$(jq -n --arg env "$env" '{env: $env, ok: false}')"
    results="$(printf '%s' "$results" | jq --argjson r "$r" '. + [$r]')"
  done
  printf '%s' "$results" | jq --arg sketch "$(basename "$sketch")" \
    --arg sketch_sha "$(cat "$sketch"/*.ino "$sketch"/*.h "$sketch/partitions.csv" | shasum -a 256 | cut -d' ' -f1)" \
    --arg epoch "$SOURCE_DATE_EPOCH" \
    '{version: 1, sketch: $sketch, sketch_sources_sha256: $sketch_sha, source_date_epoch: $epoch, builds: ., ok: (all(.[]; .ok))}'
  [[ $failed -eq 0 ]] || exit 1
}

main "$@"
