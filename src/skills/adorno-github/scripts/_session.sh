# shellcheck shell=bash
# The session a run belongs to. Claude Code sets CLAUDE_CODE_SESSION_ID in every shell command it runs. n8n Werk sets
# nothing, but gives each card its own worktree: that worktree is the session. In a session, only that session's runs
# count (another session's run can neither lower nor raise yours); without one (Codex, Gemini, a terminal), only the
# runs opened outside any session do. Same rule in Python: session_id() of adorno-journal/scripts/journal.py.
session_id() {
  local path workspace
  if [ -n "${CLAUDE_CODE_SESSION_ID:-}" ]; then printf '%s' "$CLAUDE_CODE_SESSION_ID"; return; fi
  path="$(pwd -P)/"
  case "$path" in */"n8n Werk"/worktrees/*/*/*) ;; *) return 0 ;; esac
  path="${path#*/n8n Werk/worktrees/}"; workspace="${path%%/*}"; path="${path#*/}"
  printf 'werk:%s/%s' "$workspace" "${path%%/*}"
}
