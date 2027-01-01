# shellcheck shell=bash
# shellcheck disable=SC2034,SC2154  # usage and recalled are shared with the calling scripts
# Shared by review-merge (no registry or gh) and review-analysis build.
. "$(dirname "${BASH_SOURCE[0]}")/_session.sh"  # session_id
review_run="" recalled='{}' review_sources=()

# A failed parse still records script.call in every open journal. Drop the arguments before any validation.
for option in "$@"; do
  case "${option%%=*}" in --memory|--memory-slice) JOURNAL_ARGS=(); break ;; esac
done

review_option() {
  local agent=agent:adorno file
  consumed=2
  case "$1" in
    --run)
      [ -z "$review_run" ] && [[ "${2:-}" =~ ^[0-9T]+-[0-9]+-[0-9]+$ ]] || die "$usage" 2
      review_run="$2"; return ;;
    --memory-slice)
      [[ "${2:-}" =~ ^agent:review:[a-z0-9-]+$ ]] || die "$usage" 2
      agent="$2"; consumed=3 ;;
  esac
  [ "$#" -ge "$consumed" ] || die "$usage" 2
  file="${!consumed}"
  [ -f "$file" ] && [ ! -L "$file" ] || die "$usage" 2
  case "$file" in /*) ;; *) file="$PWD/$file" ;; esac  # jq_lib runs from another folder
  review_sources+=(--slurpfile "$agent" "$file")
}

review_grants() {
  local repo="$1" active="${HOME:-/nonexistent}/.adorno/runs/active" f
  # A standalone, unrecorded merge (bench/run) has no workflow. A panel or an explicit selector still does.
  [ -n "$repo$review_run${expect_file:-}" ] || [ "${ADORNO_JOURNAL:-1}" != 0 ] || return 0
  for f in "$active"/*.json; do
    [ -f "$f" ] && [ ! -L "$f" ] || continue
    [ -z "$review_run" ] || [ "$f" = "$active/$review_run.json" ] || continue
    jq -c --arg session "$(session_id)" --arg repo "$repo" --arg file "${f##*/}" '
      select(.id + ".json" == $file and (.session // "") == $session and (.expires | numbers) > now)
      | (.repos | map(ascii_downcase)) as $repos
      | select(($repos | length) > 0 and ($repo == "" or ($repos | index($repo | ascii_downcase))))
      | {id, repos: ($repos | map(split("/")[1]))}' "$f" 2>/dev/null || true
  done
}

review_context() {  # [owner/repo] on analysis. Merge has only the repository names in the supplied IDs.
  local repo="${1:-}" runs repos='[]'
  [ -n "$review_run" ] || [ "${#review_sources[@]}" -gt 0 ] || return 0
  # The journal's explicit selector skips session and expiry checks. Select a current grant first.
  runs="$(review_grants "$repo" | jq -sc .)"
  case "$(jq length <<<"$runs")" in
    0) [ -z "$review_run" ] || die "no active run $review_run for this review in this session" 2 ;;
    1) review_run="$(jq -r '.[0].id' <<<"$runs")"; repos="$(jq -c '.[0].repos' <<<"$runs")" ;;
    *) die "several runs in this session, select one with --run ID" 2 ;;
  esac
  [ "${#review_sources[@]}" -gt 0 ] || return 0
  recalled="$(jq_lib -cne --arg repo "${repo#*/}" --argjson repos "$repos" \
    --argjson count "$((${#review_sources[@]} / 3))" "${review_sources[@]}" '
      include "_memory";
      $ARGS.named | del(.repo, .repos, .count) | select(length == $count)
      | recalled($repo; $repos)' 2>/dev/null)" || die "--memory: expected one repo-recall JSON per role for this repository" 2
}

review_event() {
  if [ -n "$review_run" ]; then journal_event "$@" --run "$review_run"
  elif [ "${#review_sources[@]}" -eq 0 ]; then journal_event "$@"
  fi
}
