#!/usr/bin/env bats
# Tests for scripts/capture-serial.sh with a stubbed arduino-cli monitor (no device).

setup() {
  REPO="$(cd "$BATS_TEST_DIRNAME/.." && pwd -P)"
  SCRIPT="$REPO/scripts/capture-serial.sh"
  export ESP32LAB_ARDUINO_CLI="$REPO/tests/stubs/arduino-cli"
  export STUB_LOG="$BATS_TEST_TMPDIR/stub.log"
  CFG="$BATS_TEST_TMPDIR/arduino-cli.yaml"
  : >"$CFG"
}

@test "help exits 0" {
  run "$SCRIPT" --help
  [ "$status" -eq 0 ]
  [[ "$output" == *"DESTRUCTIVE"* ]]
}

@test "required arguments are enforced" {
  run "$SCRIPT" --port /dev/null --out "$BATS_TEST_TMPDIR/x.txt"
  [ "$status" -eq 2 ]
}

@test "listen-only capture sends nothing" {
  run "$SCRIPT" --config "$CFG" --port /dev/cu.fake --out "$BATS_TEST_TMPDIR/listen.txt" --seconds 2
  [ "$status" -eq 0 ]
  grep -q "READY token=ERASE-TEST-PARTITIONS" "$BATS_TEST_TMPDIR/listen.txt"
  ! grep -q "GOT" "$BATS_TEST_TMPDIR/listen.txt"
  grep -q -- "monitor -p /dev/cu.fake -l serial -c baudrate=115200 --quiet" "$STUB_LOG"
}

@test "--send-run-token sends the token exactly once" {
  run "$SCRIPT" --config "$CFG" --port /dev/cu.fake --out "$BATS_TEST_TMPDIR/run.txt" --seconds 3 --send-run-token --token-delay 1
  [ "$status" -eq 0 ]
  [ "$(grep -c "GOT ERASE-TEST-PARTITIONS" "$BATS_TEST_TMPDIR/run.txt")" -eq 1 ]
  grep -q "send_run_token=1" "$BATS_TEST_TMPDIR/run.txt"
}

@test "refuses to overwrite an existing capture" {
  echo old >"$BATS_TEST_TMPDIR/exists.txt"
  run "$SCRIPT" --config "$CFG" --port /dev/cu.fake --out "$BATS_TEST_TMPDIR/exists.txt" --seconds 1
  [ "$status" -eq 2 ]
  [ "$(cat "$BATS_TEST_TMPDIR/exists.txt")" = "old" ]
}

@test "refuses captures in tracked parts of the working tree" {
  run "$SCRIPT" --config "$CFG" --port /dev/cu.fake --out "$REPO/docs/capture.txt" --seconds 1
  [ "$status" -eq 2 ]
  [[ "$output" == *"under $REPO/private/"* ]]
  [ ! -e "$REPO/docs/capture.txt" ]
}

@test "dry run opens nothing and writes nothing" {
  run "$SCRIPT" --config "$CFG" --port /dev/cu.fake --out "$BATS_TEST_TMPDIR/dry.txt" --send-run-token --dry-run
  [ "$status" -eq 0 ]
  [[ "$output" == *"would send after 6s: ERASE-TEST-PARTITIONS"* ]]
  [ ! -e "$BATS_TEST_TMPDIR/dry.txt" ]
  [ ! -s "$STUB_LOG" ]
}

@test "token delay must be shorter than the capture" {
  run "$SCRIPT" --config "$CFG" --port /dev/cu.fake --out "$BATS_TEST_TMPDIR/t.txt" --seconds 5 --send-run-token --token-delay 5
  [ "$status" -eq 2 ]
}
