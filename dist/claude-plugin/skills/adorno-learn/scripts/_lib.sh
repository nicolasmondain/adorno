# shellcheck shell=bash
# Shared helpers for adorno-learn scripts. Sourced, never executed. macOS bash 3.2 compatible.

die() { printf '%s: %s\n' "$(basename "$0")" "$1" >&2; exit "${2:-1}"; }

# learn_lock FILE — serialise read-modify-write of FILE: parallel runs must not lose each other's notes.
# Held until the script exits; the EXIT trap removes FILE.lock and the private temp file FILE.$$.tmp.
learn_lock() {
  local lock="$1.lock" tries=0
  until ( set -C; : >"$lock" ) 2>/dev/null; do  # O_EXCL, not mkdir: uutils' mkdir lets several in
    if [ -n "$(find "$lock" -maxdepth 0 -mmin +5 2>/dev/null)" ]; then rm -rf "$lock"; continue; fi
    tries=$((tries + 1)); [ "$tries" -lt 300 ] || die "timed out waiting for $lock"
    sleep 0.1
  done
  # shellcheck disable=SC2064  # expand the paths now: the trap runs after this function returns
  trap "rm -rf $(printf '%q' "$lock") $(printf '%q' "$1.$$.tmp")" EXIT
}
