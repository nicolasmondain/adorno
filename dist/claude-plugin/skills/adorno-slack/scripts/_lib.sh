# shellcheck shell=bash
# shellcheck disable=SC2034  # SLACK_DIR, CONF and the exit codes are read by the scripts that source this file
# Shared helpers for adorno-slack scripts. Sourced, never executed. macOS bash 3.2 compatible.
set -euo pipefail

SLACK_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SELF="$(basename "$0")"
# Exit codes, as adorno-github/SKILL.md: 2 usage, 3 not configured, 4 refused, 6 outcome unknown.
E_USAGE=2 E_UNCONFIGURED=3 E_REFUSED=4 E_UNKNOWN=6

# Your settings: the registry `bin/kit install` writes outside every repo (tests run with a throwaway HOME). The reads
# work without one: a missing setting is empty, never an error.
CONF="$HOME/.adorno/registry.json"
conf_value() { jq -r "$1 // empty" "$CONF" 2>/dev/null || true; }   # conf_value .slack.workspace
# The runs run-begin opens and the guard reads: a watch run open in this session narrows what a send may write to.
# Read here, never in the scripts: guard_bash.py scans the script a command names for the registry's path.
RUNS_DIR="$HOME/.adorno/runs/active"

die() { printf '%s: %s\n' "$SELF" "$1" >&2; exit "${2:-1}"; }
command -v jq >/dev/null 2>&1 || die "missing dependency: jq"
command -v python3 >/dev/null 2>&1 || die "missing dependency: python3"

# since_epoch 24h|90m|7d|2026-11-01[T..Z] -> epoch seconds (relative to now, or absolute); exit 2 on a bad value
since_epoch() {
  local out
  out="$(jq -nr --arg s "$1" '
    if ($s | test("^[0-9]+[mhd]$")) then
      now - (($s[:-1] | tonumber) * ({"m": 60, "h": 3600, "d": 86400}[$s[-1:]]))
    elif ($s | test("^[0-9]{4}-[0-9]{2}-[0-9]{2}$")) then ($s + "T00:00:00Z" | fromdateiso8601)
    elif ($s | test("^[0-9]{4}-[0-9]{2}-[0-9]{2}T")) then ($s | sub("(\\.[0-9]+)?Z?$"; "Z") | fromdateiso8601)
    else error("since: expected 90m, 24h, 7d or a date, got \($s)") end | floor')" \
    || die "since: expected 90m, 24h, 7d or a date, got '$1'" "$E_USAGE"
  printf '%s' "$out"
}

# channel_id ID -> the id; a name is refused (the connector takes ids only)
channel_id() {
  [[ "$1" =~ ^[CG][A-Z0-9]+$ ]] || die "channel: expected a channel id (C… or G…), got '$1'" "$E_USAGE"
  printf '%s' "$1"
}

# message_ts TS -> the ts, as Slack writes it (digits.digits)
message_ts() {
  [[ "$1" =~ ^[0-9]+\.[0-9]+$ ]] || die "ts: expected a Slack timestamp (digits.digits), got '$1'" "$E_USAGE"
  printf '%s' "$1"
}

# workspace_url URL -> the permalink's base: --workspace, else your registry's slack.workspace; neither: empty, said
# once on stderr. Anything but https://<host> is a usage error (the connector's answer carries no host).
workspace_url() {
  local url="$1"
  [ -n "$url" ] || url="$(conf_value .slack.workspace)"
  if [ -z "$url" ]; then
    printf '%s: no slack.workspace in %s and no --workspace: permalink is null\n' "$SELF" "$CONF" >&2
  elif [[ ! "$url" =~ ^https://[^/[:space:]]+$ ]]; then
    die "workspace: expected https://<host> without a path, got '$url'" "$E_USAGE"
  fi
  printf '%s' "$url"
}
