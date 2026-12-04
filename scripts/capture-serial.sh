#!/usr/bin/env bash
# capture-serial.sh — capture update_label_repro's serial output with a timeout.
#
# For the owner to run during an approved hardware session. Listening is
# read-only for flash; --send-run-token makes the sketch erase and rewrite its
# test partitions, so it is off by default and needs its own approval.

set -uo pipefail

readonly RUN_TOKEN="ERASE-TEST-PARTITIONS"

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

usage() {
  cat <<'EOF'
Usage: capture-serial.sh --config <arduino-cli.yaml> --port <port> --out <file>
                         [--seconds <n>] [--send-run-token [--token-delay <n>]]
                         [--dry-run]

Captures the serial console (115200 baud) through arduino-cli monitor for a
fixed time and writes it to --out. --out must not exist, and if it is inside
the esp32-lab working tree it must be under private/.

Options:
  --config <file>     The isolated arduino-cli.yaml (see scripts/toolchain.sh).
  --port <port>       Serial port, e.g. /dev/cu.usbserial-0001. Re-verify it first.
  --out <file>        Capture file to create.
  --seconds <n>       Capture duration (default 90).
  --send-run-token    DESTRUCTIVE: after --token-delay seconds, send the line
                      ERASE-TEST-PARTITIONS once. The sketch then erases and
                      rewrites its four test partitions. Off by default.
  --token-delay <n>   Seconds to wait before sending the token (default 6), so
                      that a reset caused by opening the port has finished.
  --dry-run           Print what would run and exit without opening the port.
  -h, --help          Show this help.

Without --send-run-token the sketch only prints READY (or SETUP_FAIL) lines and
erases nothing. Exit codes: 0 captured (or dry run), 1 capture failed,
2 usage, 3 missing dependency.
EOF
}

is_uint() { [[ "$1" =~ ^[0-9]+$ ]]; }

# Absolute, symlink-free form of a path whose parent directory exists.
resolve_path() {
  local dir base
  dir="$(cd "$(dirname "$1")" 2>/dev/null && pwd -P)" || return 1
  base="$(basename "$1")"
  printf '%s/%s\n' "$dir" "$base"
}

main() {
  local config="" port="" out="" seconds=90 send=0 delay=6 dry=0
  while [[ $# -gt 0 ]]; do
    case "$1" in
      -h | --help)
        usage
        exit 0
        ;;
      --config | --port | --out | --seconds | --token-delay)
        [[ $# -ge 2 ]] || die_usage "$1 needs a value"
        case "$1" in
          --config) config="$2" ;;
          --port) port="$2" ;;
          --out) out="$2" ;;
          --seconds) seconds="$2" ;;
          --token-delay) delay="$2" ;;
        esac
        shift 2
        ;;
      --send-run-token)
        send=1
        shift
        ;;
      --dry-run)
        dry=1
        shift
        ;;
      *) die_usage "unknown argument '$1' (see --help)" ;;
    esac
  done
  [[ -n "$config" && -n "$port" && -n "$out" ]] || die_usage "--config, --port and --out are required"
  is_uint "$seconds" && [[ "$seconds" -gt 0 ]] || die_usage "--seconds must be a positive integer"
  is_uint "$delay" || die_usage "--token-delay must be a non-negative integer"
  if [[ "$send" -eq 1 && "$delay" -ge "$seconds" ]]; then
    die_usage "--token-delay must be shorter than --seconds"
  fi
  [[ -f "$config" ]] || die_usage "no such config: $config"
  [[ ! -e "$out" ]] || die_usage "refusing to overwrite $out"

  local out_abs repo_root
  out_abs="$(resolve_path "$out")" || die_usage "the directory of $out does not exist"
  repo_root="$(cd "$(dirname "$0")/.." && pwd -P)"
  case "$out_abs" in
    "$repo_root"/private/*) ;;
    "$repo_root"/*) die_usage "captures inside the working tree must go under $repo_root/private/" ;;
  esac

  local timeout_cmd acli="${ESP32LAB_ARDUINO_CLI:-arduino-cli}"
  timeout_cmd="$(command -v timeout || command -v gtimeout || true)"
  [[ -n "$timeout_cmd" ]] || die_missing_dep timeout "brew install coreutils"
  command -v "$acli" >/dev/null 2>&1 || die_missing_dep "$acli" "brew install arduino-cli"

  local monitor=("$acli" --config-file "$config" monitor -p "$port" -l serial -c baudrate=115200 --quiet)
  if [[ "$dry" -eq 1 ]]; then
    printf 'would run for %ss: %s\n' "$seconds" "${monitor[*]}"
    if [[ "$send" -eq 1 ]]; then
      printf 'would send after %ss: %s\n' "$delay" "$RUN_TOKEN"
    else
      printf 'would send nothing (listen only)\n'
    fi
    printf 'would write: %s\n' "$out_abs"
    exit 0
  fi

  printf '# capture start %s port=%s seconds=%s send_run_token=%s\n' \
    "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$port" "$seconds" "$send" >"$out_abs" || die "cannot write $out_abs"

  # The feeder keeps stdin open for the whole capture; arduino-cli monitor
  # forwards it to the port. The token goes out once, after the delay.
  feed() {
    if [[ "$send" -eq 1 ]]; then
      sleep "$delay"
      printf '%s\n' "$RUN_TOKEN"
      sleep $((seconds - delay))
    else
      sleep "$seconds"
    fi
  }
  feed | "$timeout_cmd" "$seconds" "${monitor[@]}" >>"$out_abs" 2>&1
  local rc=$?
  printf '\n# capture end %s exit=%s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$rc" >>"$out_abs"
  # 124 is timeout's normal "time is up" status.
  if [[ $rc -ne 0 && $rc -ne 124 ]]; then
    die "arduino-cli monitor exited with $rc; see $out_abs"
  fi
  printf 'captured %s\n' "$out_abs" >&2
}

main "$@"
