#!/usr/bin/env bash
# run-tests.sh — every host-side check: C++ logic tests, Python tests, bats,
# lint and format checks. Host only; never touches a device.

set -uo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
readonly REPO_ROOT

case "${1:-}" in
  -h | --help)
    cat <<'EOF'
Usage: run-tests.sh

Runs the host checks: repro_core.h C++ tests (c++), Python unittest suites,
bats suites, shellcheck and shfmt (-i 2 -ci) on scripts/*.sh.
Exit codes: 0 all passed, 1 a check failed, 3 missing dependency.
EOF
    exit 0
    ;;
  "") ;;
  *)
    printf 'usage: run-tests.sh [-h]\n' >&2
    exit 2
    ;;
esac

for dep in c++ python3 bats shellcheck shfmt jq; do
  command -v "$dep" >/dev/null 2>&1 || {
    printf 'missing dependency: %s\n' "$dep" >&2
    exit 3
  }
done

failed=0
step() {
  printf '== %s\n' "$1" >&2
  shift
  if ! "$@"; then
    printf 'FAILED: %s\n' "$*" >&2
    failed=1
  fi
}

cd "$REPO_ROOT" || exit 1
mkdir -p tests/host/out
step "host C++ build" c++ -std=c++17 -Wall -Wextra -Werror \
  -I experiments/update-partition-label/update_label_repro \
  tests/host/test_repro_core.cpp -o tests/host/out/test_repro_core
step "host C++ tests" tests/host/out/test_repro_core
step "python tests" python3 -m unittest discover -s tests -p 'test_*.py'
step "bats" bats tests
step "shellcheck" shellcheck scripts/*.sh tests/stubs/arduino-cli
step "shfmt" shfmt -i 2 -ci -d scripts/*.sh tests/stubs/arduino-cli

exit "$failed"
