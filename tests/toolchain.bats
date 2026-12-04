#!/usr/bin/env bats
# Tests for scripts/toolchain.sh with a stubbed arduino-cli (no network, no device).

setup() {
  REPO="$(cd "$BATS_TEST_DIRNAME/.." && pwd)"
  SCRIPT="$REPO/scripts/toolchain.sh"
  export ESP32LAB_CACHE="$BATS_TEST_TMPDIR/cache"
  export ESP32LAB_ARDUINO_CLI="$REPO/tests/stubs/arduino-cli"
  export STUB_LOG="$BATS_TEST_TMPDIR/stub.log"
}

@test "help prints usage to stdout and exits 0" {
  run "$SCRIPT" --help
  [ "$status" -eq 0 ]
  [[ "$output" == *"Usage: toolchain.sh"* ]]
}

@test "no arguments is a usage error" {
  run "$SCRIPT"
  [ "$status" -eq 2 ]
}

@test "unknown command is a usage error" {
  run "$SCRIPT" frobnicate core-3.3.1
  [ "$status" -eq 2 ]
}

@test "environment names are validated" {
  run "$SCRIPT" paths ../evil
  [ "$status" -eq 2 ]
  run "$SCRIPT" paths core-latest
  [ "$status" -eq 2 ]
  run "$SCRIPT" paths core-3.3.1/../x
  [ "$status" -eq 2 ]
}

@test "config writes an isolated yaml under the cache root" {
  run "$SCRIPT" config core-3.3.1
  [ "$status" -eq 0 ]
  cfg="$ESP32LAB_CACHE/arduino/core-3.3.1/arduino-cli.yaml"
  [ "$(echo "$output" | jq -r .config)" = "$cfg" ]
  grep -q "https://espressif.github.io/arduino-esp32/package_esp32_index.json" "$cfg"
  grep -q "data: $ESP32LAB_CACHE/arduino/core-3.3.1/data" "$cfg"
  grep -q "user: $ESP32LAB_CACHE/arduino/core-3.3.1/user" "$cfg"
  grep -q "downloads: $ESP32LAB_CACHE/arduino/downloads" "$cfg"
  ! grep -q "Arduino15" "$cfg"
}

@test "config does not overwrite an existing file" {
  "$SCRIPT" config core-3.3.1 >/dev/null
  cfg="$ESP32LAB_CACHE/arduino/core-3.3.1/arduino-cli.yaml"
  echo "# owner edit" >>"$cfg"
  run "$SCRIPT" config core-3.3.1
  [ "$status" -eq 0 ]
  grep -q "# owner edit" "$cfg"
}

@test "paths emits version 1 JSON" {
  run "$SCRIPT" paths patched-3.3.13
  [ "$status" -eq 0 ]
  [ "$(echo "$output" | jq -r .version)" = "1" ]
  [ "$(echo "$output" | jq -r .env)" = "patched-3.3.13" ]
}

@test "cli refuses device subcommands without --allow-device" {
  "$SCRIPT" config core-3.3.1 >/dev/null
  for sub in upload burn-bootloader monitor debug; do
    run "$SCRIPT" cli core-3.3.1 -- "$sub" -p /dev/null
    [ "$status" -eq 2 ]
    [[ "$output" == *"touches a device"* ]]
  done
  [ ! -s "$STUB_LOG" ]
}

@test "cli passes the isolated config first" {
  "$SCRIPT" config core-3.3.1 >/dev/null
  run "$SCRIPT" cli core-3.3.1 -- core list
  [ "$status" -eq 0 ]
  [[ "$(cat "$STUB_LOG")" == "--config-file $ESP32LAB_CACHE/arduino/core-3.3.1/arduino-cli.yaml --no-color core list" ]]
}

@test "cli with --allow-device reaches arduino-cli" {
  "$SCRIPT" config core-3.3.1 >/dev/null
  run "$SCRIPT" cli core-3.3.1 --allow-device -- upload -p /dev/null
  [ "$status" -eq 0 ]
  grep -q "upload -p /dev/null" "$STUB_LOG"
}

@test "cli requires -- before arduino-cli arguments" {
  "$SCRIPT" config core-3.3.1 >/dev/null
  run "$SCRIPT" cli core-3.3.1 core list
  [ "$status" -eq 2 ]
}

@test "ARDUINO_* environment overrides are refused" {
  "$SCRIPT" config core-3.3.1 >/dev/null
  ARDUINO_DIRECTORIES_DATA=/tmp/x run "$SCRIPT" cli core-3.3.1 -- core list
  [ "$status" -eq 1 ]
  [[ "$output" == *"ARDUINO_DIRECTORIES_DATA"* ]]
}

@test "install refuses a version missing from the index" {
  run "$SCRIPT" install 9.9.9
  [ "$status" -eq 1 ]
  [[ "$output" == *"not in https://espressif.github.io"* ]]
  ! grep -q "core install" "$STUB_LOG"
}

@test "install installs a version present in the index" {
  run "$SCRIPT" install 3.3.1
  [ "$status" -eq 0 ]
  grep -q "core install esp32:esp32@3.3.1" "$STUB_LOG"
}

@test "install rejects malformed versions" {
  run "$SCRIPT" install '3.3.1;rm'
  [ "$status" -eq 2 ]
}

@test "manifest digest changes when a platform file changes" {
  tree="$ESP32LAB_CACHE/arduino/core-3.3.1/data/packages/esp32/hardware/esp32/3.3.1"
  mkdir -p "$tree/libraries/Update/src"
  echo "a" >"$tree/libraries/Update/src/Updater.cpp"
  run "$SCRIPT" manifest core-3.3.1
  [ "$status" -eq 0 ]
  before="$(echo "$output" | jq -r .sha256_of_file_list)"
  echo "b" >"$tree/libraries/Update/src/Updater.cpp"
  run "$SCRIPT" manifest core-3.3.1
  [ "$(echo "$output" | jq -r .sha256_of_file_list)" != "$before" ]
}
