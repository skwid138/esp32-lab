#!/usr/bin/env bats
# Argument handling for scripts/build-matrix.sh (no compilation).

setup() {
  SCRIPT="$(cd "$BATS_TEST_DIRNAME/.." && pwd)/scripts/build-matrix.sh"
}

@test "help exits 0 and states it never uploads" {
  run "$SCRIPT" --help
  [ "$status" -eq 0 ]
  [[ "$output" == *"Never uploads"* ]]
}

@test "unknown arguments are usage errors" {
  run "$SCRIPT" --upload
  [ "$status" -eq 2 ]
}

@test "--env needs a value" {
  run "$SCRIPT" --env
  [ "$status" -eq 2 ]
}

@test "a sketch without partitions.csv is refused" {
  mkdir -p "$BATS_TEST_TMPDIR/sketch"
  run "$SCRIPT" --sketch "$BATS_TEST_TMPDIR/sketch" --env core-3.3.1 --out "$BATS_TEST_TMPDIR/out"
  [ "$status" -eq 1 ]
  [[ "$output" == *"no partitions.csv"* ]]
}
