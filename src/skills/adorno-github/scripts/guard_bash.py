#!/usr/bin/env python3
"""Claude Code PreToolUse hook for Bash, AskUserQuestion and the Slack and Notion connectors: stops the writes that must
go through adorno's scripts.

Usage (bin/kit install writes it into the settings of Claude Code, Codex and Gemini CLI):
    guard_bash.py deny|ask [--format=claude|codex|gemini]
Reads the hook event on stdin. A command that pushes, publishes on GitHub, edits adorno's registry or a run's grant (runs/active), or moves
HOME for an adorno script gets `deny` (in a repo install) or `ask` (in a global install, which applies to every
project). Permission rules only compare the start of a command; this reads it the way a shell does: chained
commands (; && || |), subshells, $( … ) and backticks, $(( … )) arithmetic, `bash -c '…'`, `eval`,
`env`/`sudo`/`command` wrappers, `git -C dir`, git aliases, quotes, heredocs; it reads the code given to python -c /
node -e and the local scripts a command runs (./x.sh, bash x.sh, python3 x.py). A command it cannot read (a variable as
program, unbalanced quotes) asks, and so does a bug in the guard. Where nobody answers a prompt (permission_mode
`bypassPermissions` or `dontAsk`: a schedule, a headless run), every `ask` becomes a `deny` carrying the reason, so the
agent rewrites its command instead of hanging. There, a question to the owner (AskUserQuestion) is denied too, with the
--unattended rule, so a scheduled run that forgot the flag goes on instead of waiting for an answer. Anything else
passes untouched (no output, exit 0).

Inside a run (Claude Code only), the end of a workflow goes through without a prompt: a command made only of
`git add` / `git commit` with listed flags (never --no-verify, -f, a message read from outside the repo),
`git push origin BRANCH|HEAD` (never forced, never the base), `gh pr create` for the current branch, `gh pr
edit|ready N` on your own open PR (listed flags, a body file inside the repo), a closed list of adorno-github scripts
(never run-begin: opening a run stays the owner's call), `cd` and read-only commands gets `allow` when the session's
open run covers the repo at the level each needs (run-check, git-push --check: max_level, permissions.deny, denied
actions, no dry run). That is how a repo's own commit_skill and pr_skill push and open a PR (workflow:pr:ship). Any
other flag or shape: the decision above, unchanged.

Slack and Notion connector tools (Claude Code only): while a watch run of the session is open (run-begin --watch:
workflow:slack:*, workflow:notion:assigned), they read only, and send or draft to your own DM and to the Slack user
ids the run was opened with and the registry's slack.dm_allow still allows (run-begin --dm; channel_id ==
slack.user_id of the registry or one of those user ids, never a channel or a D… id, no draft_id; without
slack.user_id, only the listed ids): anything else is denied, the workflows the watch launches included. Ending a watch run asks (run-end on its id; in a watching session, any run-end
but an ordinary run's alone by its literal id), and so does opening another one in a watching session (run-begin with
--watch or --dm: it would widen the recipients; a plain run-begin passes, and a session that is not watching may open
the first watch run, as the owner or the scheduler does; the command is read as check() reads it, through shell -c,
eval, env, xargs, $( … ), a shell heredoc and a backslash-newline), so a planted instruction neither lifts the watch
nor widens it; where nobody answers, the run ends on its TTL. A deliberate shell evasion (a glob for the name, a
computed flag, a path in a variable, a script file, deleting the run file, code that builds a path) is not stopped:
the guard is not a sandbox. Outside one, a Slack
message sent to someone else asks (denied where nobody answers): drafts over sends; except slack_send_message to a
channel of the registry's slack.post_channels,
without draft_id (a send would delete that draft, possibly another channel's), which passes. Drafts and Notion pass. Only tools named slack_* and notion-* are read: another
Slack or Notion server (e.g. a local Notion API server) is not covered.
"""
import glob
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import time

WRAPPERS = {"command", "exec", "builtin", "nohup", "time", "sudo", "doas", "nice", "xargs", "stdbuf", "setsid"}
WRAPPER_ARGS = {"timeout": 1}
WRAPPER_OPTS_WITH_VALUE = {"-u", "--user", "-g", "--group", "-n", "--adjustment", "-s", "--signal", "-k", "--kill-after",
                           "-C", "--chdir", "-h", "--host", "-p", "--prompt", "-I", "-L", "-P", "-i", "-o", "-e"}
KEYWORDS = {"do", "then", "else", "elif", "if", "while", "until", "!", "{", "}", "done", "fi"}
SHELLS = {"sh", "bash", "zsh", "dash", "ksh", "fish"}
READ_ONLY = {"cat", "jq", "ls", "head", "tail", "less", "more", "grep", "rg", "wc", "stat", "file", "test", "[", "echo",
             "printf", "diff", "cmp", "realpath", "dirname", "basename", "find", "cd", "pushd"}
FILTERS = {"sort", "uniq", "cut", "tr", "true", "sleep", "for"}  # write stdout only (a nested `do for` included)
GIT_OPTS_WITH_VALUE = {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--exec-path", "--config-env"}
GH_OPTS_WITH_VALUE = {"-R", "--repo", "--hostname"}
GH_WRITES = {
    "pr": {"create", "comment", "review", "merge", "close", "edit", "ready", "reopen", "lock", "unlock"},
    "issue": {"create", "comment", "edit", "close", "reopen", "delete", "transfer", "lock", "pin"},
    "release": None, "repo": {"create", "delete", "edit", "rename", "archive", "fork", "sync"},
    "workflow": {"run", "enable", "disable"}, "run": {"rerun", "cancel", "delete"},
    "label": None, "secret": None, "variable": None, "gist": None, "ruleset": None,
}
# the registry and the runs' grants; a run's own folder (~/.adorno/runs/<workflow>-<id>/) is its work space
ADORNO_STATE = re.compile(r"\.adorno/(registry\.json|runs/active(/|$)|runs/?$)")
OPS = {";", "&&", "||", "|", "&", "(", ")", "|&", ";;", "\n"}

MESSAGES = {
    "pull": "update the memory vault with adorno-memory/scripts/memory-sync pull on the configured branch",
    "push": "push with adorno-github/scripts/git-push (a branch without PR) or pr-push (a PR's branch): they check the "
            "run's level and the repo's rights",
    "gh": "publish on GitHub with the adorno-github scripts (pr-comment, pr-reply, pr-review-submit, pr-open, "
          "ci-rerun…): they check the run's level and the repo's rights",
    "api": "`gh api` that writes (-f, -F, --input, -X POST…): use the adorno-github scripts",
    "curl": "a write to api.github.com: use the adorno-github scripts",
    "state": "adorno's registry and run grants (runs/active) are written by bin/kit install and run-begin / run-end only",
    "session": "a run belongs to the session that opened it: CLAUDE_CODE_SESSION_ID is set by Claude Code, not by "
               "a command",
    "force-model": "the forced model is chosen when the session starts: ADORNO_FORCE_MODEL is set by run-model, not "
                   "by a command",
    "home": "an adorno script reads its registry and runs from your real ~/.adorno: do not move HOME for it",
}


def arithmetic_end(command, i):
    """Where the $(( at i ends if it is arithmetic, else None. Bash reads it as arithmetic only when it closes on `))`;
    `$((cmd); cmd)` or `$((cmd) )` is a command substitution holding a subshell. A body with ; quotes ` \\ or a newline
    is not left to masking either: the lexer reads it as before."""
    depth, j, n = 2, i + 3, len(command)
    while j < n:
        c = command[j]
        if c in ";'\"`\\\n":
            return None
        if c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
            if depth == 1:
                return j + 2 if command.startswith(")", j + 1) else None
        j += 1
    return None


def mask_arithmetic(command):
    """Unquoted $(( … )) replaced by a plain word: the shell computes it and runs nothing, and its parentheses would
    otherwise be read as subshells (a $( … ) inside it is still found by substitutions, which scans the raw command).
    A quoted `$((` is text, and anything that is not plain arithmetic stays as it is."""
    out, i, n, dquote = [], 0, len(command), False
    while i < n:
        c = command[i]
        if c == "\\":
            out.append(command[i:i + 2]); i += 2
        elif c == "'" and not dquote:
            j = command.find("'", i + 1)
            j = n if j < 0 else j + 1
            out.append(command[i:j]); i = j
        elif c == '"':
            dquote = not dquote; out.append(c); i += 1
        else:
            end = arithmetic_end(command, i) if command.startswith("$((", i) else None
            out.append("_arith_" if end else c); i = end or i + 1
    return "".join(out)


def words(command):
    command = mask_arithmetic(command)
    lex = shlex.shlex(command.replace("\r", " ").replace("\n", " ; "), posix=True, punctuation_chars=";&|()<>")
    lex.whitespace_split = True
    lex.commenters = ""
    return list(lex)


def simple_commands(tokens, operators=False):
    cur = []
    for t in tokens:
        if t in OPS or set(t) <= set(";&|()"):
            if cur:
                yield cur
            cur = []
            if operators:  # shlex can group adjacent operators, e.g. )&&(
                yield from re.findall(r"&&|\|\||\|&|.", t)
        else:
            cur.append(t)
    if cur:
        yield cur


def strip(cmd):
    """Leading assignments and wrappers off -> (assignments, the real command words)."""
    env, i = [], 0
    while i < len(cmd):
        w = cmd[i]
        if re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", w):
            env.append(w); i += 1
        elif w == "env":
            i += 1
            while i < len(cmd) and (cmd[i].startswith("-") or "=" in cmd[i]):
                if cmd[i] in ("-u", "--unset", "-C", "--chdir", "-S", "--split-string"):
                    i += 1
                elif "=" in cmd[i] and not cmd[i].startswith("-"):
                    env.append(cmd[i])
                i += 1
        elif re.fullmatch(r"[<>&]+", w):  # a leading redirection (> f, <<< w, 2>&1) and its target: not the program
            i += 2
        elif w.isdigit() and i + 1 < len(cmd) and re.fullmatch(r"[<>&]+", cmd[i + 1]):
            i += 3
        elif w in KEYWORDS:
            i += 1
        elif w in WRAPPERS or w in WRAPPER_ARGS:
            i += 1
            while i < len(cmd) and cmd[i].startswith("-"):
                i += 2 if cmd[i] in WRAPPER_OPTS_WITH_VALUE else 1
            i += WRAPPER_ARGS.get(w, 0)
        else:
            break
    return env, cmd[i:]


def program(word):
    return word.rsplit("/", 1)[-1]


def shell_dir(cwd, path):
    return os.path.join(cwd, os.path.expanduser(os.path.expandvars(path)))


def git_sub(args, cwd):
    """The subcommand and its directory after Git's successive -C options."""
    i = 0
    while i < len(args):
        a = args[i]
        if a == "-C" and i + 1 < len(args):
            cwd = shell_dir(cwd, args[i + 1])
            i += 2
        elif a.startswith("-C"):
            cwd = shell_dir(cwd, a[2:])
            i += 1
        elif a in GIT_OPTS_WITH_VALUE:
            i += 2
        elif a.startswith("-"):
            i += 1
        else:
            return a, cwd
    return None, cwd


def registry_value(*keys):
    try:
        with open(os.path.expanduser("~/.adorno/registry.json")) as f:
            value = json.load(f)
        for key in keys:
            value = value.get(key)
        return value
    except (OSError, ValueError, AttributeError):
        return None


def known_git_dir(cwd):
    return os.path.isabs(cwd) and not EXPANDS.search(cwd) and os.path.isdir(cwd)


def in_memory_vault(cwd):
    vault = registry_value("defaults", "owner", "memory")
    if not isinstance(vault, str) or not os.path.isabs(vault):
        return False
    if not known_git_dir(cwd):
        raise ValueError("the directory for Git is uncertain")
    root = os.path.realpath(vault)
    return os.path.realpath(cwd) == root or toplevel(cwd) == root


def gh_verdict(args):
    rest, i = [], 0
    while i < len(args):
        if args[i] in GH_OPTS_WITH_VALUE:
            i += 2
            continue
        rest.append(args[i]); i += 1
    if not rest:
        return None
    group = rest[0]
    if group == "api":
        flags = rest[1:]
        if "graphql" in flags:
            # GraphQL always POSTs: only a mutation (or a body read from a file) writes
            body = " ".join(flags)
            return "api" if re.search(r"\bmutation\b", body, re.I) or "--input" in flags else None
        for j, f in enumerate(flags):
            if f in ("-f", "-F", "--field", "--raw-field", "--input") or re.match(r"^(-[fF].|--(raw-)?field=|--input=)", f):
                return "api"
            method = None
            if f in ("-X", "--method") and j + 1 < len(flags):
                method = flags[j + 1]
            elif re.match(r"^(-X|--method=)", f):
                method = re.sub(r"^(-X|--method=)", "", f)
            if method and method.upper() not in ("GET", "HEAD"):
                return "api"
        return None
    if group in GH_WRITES:
        subs = GH_WRITES[group]
        verb = next((w for w in rest[1:] if not w.startswith("-")), None)
        if subs is None:
            return "gh" if verb not in (None, "list", "view", "download") else None
        return "gh" if verb in subs else None
    return None


INTERPRETERS = {"python", "python3", "python2", "node", "nodejs", "deno", "bun", "perl", "ruby", "php", "osascript"}
INLINE_FLAGS = {"-c", "-e", "-E", "--eval", "-p", "--print", "-r"}
SCRIPT_LIMIT = 256 * 1024
# what a file or inline code must not contain (it is read as text, not run)
CODE_WRITES = [
    (re.compile(r"\bgit\b[^\n;|&]*\bpush\b"), "push"),
    (re.compile(r"\bgh\b[^\n;|&]*\b(pr|issue)\b[^\n;|&]*\b(create|comment|review|merge|close|edit|reopen)\b"), "gh"),
    (re.compile(r"\bgh\b[^\n;|&]*\brelease\b[^\n;|&]*\b(create|upload|edit|delete)\b"), "gh"),
    (re.compile(r"\bgh\b[^\n;|&]*\bapi\b[^\n;|&]*(\s-[fFX]|\s--(field|raw-field|input|method)\b)"), "api"),
    (re.compile(r"api\.github\.com"), "curl"),
    (re.compile(r"\.adorno/(registry\.json|runs/)"), "state"),
]
MESSAGES.update({
    "script": "this script would push or publish on GitHub itself: use the adorno-github scripts",
    "alias": "this git alias pushes: push with adorno-github/scripts/git-push or pr-push",
})


HEREDOC = re.compile(r"(?<!<)<<(-?)[ \t]*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\2")


def heredocs(command):
    """-> (the command without its heredoc bodies, [(program fed by the heredoc, body, quoted)]). A body is the stdin of
    one command: data for `cat > f`, code for a shell or an interpreter (python3 - <<EOF), so the caller checks it
    accordingly. An unquoted body is still expanded by the shell ($( … ) inside it runs).
    Read the way the shell reads it: a `<<` inside quotes is text, not an operator (`-m "a;git <<'EOF'"` must not hide
    the next lines), one inside $( … ) or backticks is code. The operators are removed from the command: the body is
    checked apart, and the operator alone would read as unterminated."""
    lines, out, bodies, stack, i = command.split("\n"), [], [], [], 0
    while i < len(lines):
        line = lines[i]; i += 1
        ops, j, n, seg = [], 0, len(line), 0  # seg: where the current simple command starts on this line
        while j < n:
            c, top = line[j], (stack[-1] if stack else None)
            if top == "'":
                if c == "'":
                    stack.pop()
                j += 1; continue
            if c == "\\":
                j += 2; continue
            if top == '"':
                if c == '"':
                    stack.pop()
                elif line.startswith("$(", j):
                    stack.append("$("); j += 2; seg = j; continue
                elif c == "`":
                    stack.append("`"); seg = j + 1
                j += 1; continue
            # code: top level, $( … ), ( … ) or backticks
            if c in "'\"":
                stack.append(c); j += 1; continue
            if c == "`":
                stack.pop() if top == "`" else stack.append("`")
                j += 1; seg = j; continue
            if line.startswith("$(", j):
                stack.append("$("); j += 2; seg = j; continue
            if c == "(":
                stack.append("("); j += 1; seg = j; continue
            if c == ")" and top in ("$(", "("):
                stack.pop(); j += 1; seg = j; continue
            if c in ";&|":
                j += 1; seg = j; continue
            if c == "#" and (j == 0 or line[j - 1] in " \t;&|("):
                break  # a comment: nothing after it is an operator
            if line.startswith("<<<", j):  # a here-string: its word is read like any other
                j += 3; continue
            if line.startswith("<<", j):
                m = HEREDOC.match(line, j)
                if not m:
                    raise ValueError("unreadable heredoc")
                # only where bash surely reads an operator: top level, or right inside $( … ) (even within "…")
                if stack and (stack[-1] != "$(" or any(x not in ("$(", '"') for x in stack)):
                    raise ValueError("a heredoc inside an expansion")
                ops.append((m.start(), m.end(), m.group(1) == "-", bool(m.group(2)), m.group(3), seg))
                j = m.end(); continue
            j += 1
        if ops and stack and stack[-1] in ("'", '"'):
            raise ValueError("a heredoc on a line that ends inside quotes")
        kept, prev = [], 0
        for start, end, *_ in ops:
            kept += [line[prev:start], " "]; prev = end
        out.append("".join(kept) + line[prev:])
        for start, end, tabs, quoted, delim, seg_start in ops:
            body = []
            while i < len(lines) and (lines[i].lstrip("\t") if tabs else lines[i]) != delim:
                body.append(lines[i]); i += 1
            if i >= len(lines):
                raise ValueError("unterminated heredoc")
            i += 1
            try:
                env, ws = strip(words(line[seg_start:start]))
            except ValueError:
                ws = []
            bodies.append((program(ws[0]) if ws else "", "\n".join(body), quoted))
    rest = "\n".join(out)
    # forms this lexer does not model (parameter expansion, arithmetic, process substitution, ANSI-C quotes, line
    # continuations): on a line read as code, they could move where a body starts or ends, so it asks. Inside a body
    # they cannot: bash reads a body only for its delimiter line, and a quoted body (<<'EOF') is plain data. An
    # unquoted body joins a line ending in \ to the next, which can hide the delimiter.
    if bodies and (any(t in rest for t in ("${", "((", "<(", ">(", "[[", "$'", '$"', "\\\n"))
                   or any(not quoted and re.search(r"\\$", body, re.M) for _, body, quoted in bodies)):
        raise ValueError("a heredoc next to an expansion this guard does not read")
    return rest, bodies


def substitutions(command, quotes=True):
    """The commands inside $( … ) and ` … ` (nested ones included), which the shell runs before the rest. A
    single-quoted span is text (`awk '/^```/'`), and so is an escaped \\` or \\$; quotes=False for a heredoc body,
    where bash expands $( … ) even between single quotes."""
    out, i, n, dquote = [], 0, len(command), False
    while i < n:
        if quotes and command[i] == "\\":
            i += 2
        elif quotes and command[i] == "'" and not dquote:
            j = command.find("'", i + 1)
            if j < 0:
                raise ValueError("unbalanced quote")
            i = j + 1
        elif quotes and command[i] == '"':
            dquote = not dquote; i += 1
        elif command.startswith("$(", i) and not command.startswith("$((", i):
            # a $( … ) is a new quoting context: its quoted words and its ( … ) do not close it (jq 'select(.a)')
            depth, j = 1, i + 2
            while j < n and depth:
                c = command[j]
                if c == "\\":
                    j += 2; continue
                if c in "'\"":
                    k = command.find(c, j + 1)
                    while c == '"' and k > 0 and command[k - 1] == "\\":
                        k = command.find(c, k + 1)
                    if k < 0:
                        raise ValueError("unbalanced quote in $(")
                    j = k + 1; continue
                depth += (c == "(") - (c == ")")
                j += 1
            if depth:
                raise ValueError("unbalanced $(")
            out.append(command[i + 2:j - 1]); i = j
        elif command[i] == "`":
            j = command.find("`", i + 1)
            if j < 0:
                raise ValueError("unbalanced backtick")
            out.append(command[i + 1:j]); i = j + 1
        else:
            i += 1
    return out


def scan_code(text):
    for pattern, key in CODE_WRITES:
        if pattern.search(text):
            return key
    return None


def git_alias(args, sub, cwd):
    """-> what a git alias expands to ('push -f', '!sh …'), or None when the subcommand is not an alias."""
    if not sub:
        return None
    for j, a in enumerate(args):  # git -c alias.p=push p
        if a == "-c" and j + 1 < len(args) and args[j + 1].startswith(f"alias.{sub}="):
            return args[j + 1].split("=", 1)[1]
    if not known_git_dir(cwd):
        if sub in GIT_READS or sub == "pull":  # pull already went through the vault check
            return None
        raise ValueError("cannot resolve a git alias in an uncertain directory")
    try:
        r = subprocess.run(["git", "config", "--get", f"alias.{sub}"], cwd=cwd, capture_output=True,
                           text=True, timeout=3)
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout.strip() or None


def script_file(prog_word, args, prog, cwd):
    """-> the path of a local file this command runs (./x.sh, bash x.sh, python3 x.py), or None."""
    candidates = []
    if "/" in prog_word:
        candidates.append(prog_word)
    if prog in SHELLS | INTERPRETERS:
        rest = [a for a in args if not a.startswith("-")]
        if rest:
            candidates.append(rest[0])
    for c in candidates:
        path = os.path.join(cwd or ".", os.path.expanduser(c))
        if os.path.isfile(path):
            return path
    return None


def adorno_source(path):
    """adorno's own bin/kit and tests (they name these commands on purpose), inside an adorno source tree."""
    real = os.path.realpath(path)
    parts = real.split(os.sep)
    for k in range(len(parts) - 1, 0, -1):
        root = os.sep.join(parts[:k]) or os.sep
        rel = os.sep.join(parts[k:])
        if not (rel == os.path.join("bin", "kit") or re.match(r"^tests/[A-Za-z0-9_.-]+$", rel)):
            continue
        try:
            with open(os.path.join(root, "kit.yaml"), encoding="utf-8") as f:
                return re.search(r"(?m)^name:\s*adorno\s*$", f.read()) is not None
        except OSError:
            return False
    return False


def check(command, depth=0, cwd=None):
    """-> a MESSAGES key, or None. Raises ValueError on a command it cannot read."""
    if depth > 4:
        raise ValueError("nested too deep")
    command, bodies = heredocs(command)
    for prog, body, quoted in bodies:
        if prog in SHELLS:
            found = check(body, depth + 1, cwd)
        elif prog in INTERPRETERS:
            found = scan_code(body)
        else:
            found = None if quoted else next(filter(None, (check(x, depth + 1, cwd) for x in substitutions(body, quotes=False))), None)
        if found:
            return found
    for inner in substitutions(command):
        found = check(inner, depth + 1, cwd)
        if found:
            return found
    tokens = words(command)
    if cwd is None:
        cwd = os.getcwd()
    whole_mentions_adorno = any(w in command for w in ("adorno", "memory-sync", "profile-save"))
    loops = {}  # for VAR in WORDS: what $VAR can be, globs expanded
    in_adorno = False
    subshells, dirs = [], ()
    before = branch = None
    previous = skipped = success = None
    if_depth = 0
    for cmd in simple_commands(tokens, operators=True):
        if isinstance(cmd, str):
            success = None
            if cmd == "(":
                subshells.append((cwd, dirs, branch, skipped))
                branch = skipped = None
            elif cmd == ")":
                cwd, dirs, branch, skipped = subshells.pop() if subshells else ("", (), None, None)
            else:
                # At a join the directory change may have failed or been skipped entirely.
                if ((skipped and cmd != skipped) or (branch == "||" and cmd != "||")
                        or (branch == "&&" and cmd == "||")):
                    cwd, dirs = "", ()
                elif before and cmd in ("||", "|", "|&", "&"):
                    if cmd == "||":
                        success = cwd, dirs
                    cwd, dirs = before
                if cmd not in ("&&", "||"):
                    branch = skipped = None
                elif before:
                    branch = cmd
            previous = cmd
            before = None
            continue
        if success and cmd[0] == "exit" and (len(cmd) == 1 or (len(cmd) == 2 and cmd[1].isdigit())):
            cwd, dirs = success  # only a successful 'cd x || exit 1' reaches the next command
            branch = None
        if cmd[0] == "if":
            if_depth += 1
        elif cmd[0] == "fi" and if_depth:
            if_depth -= 1
        if len(cmd) >= 3 and cmd[0] == "for" and cmd[2] == "in":
            names = []
            for w in cmd[3:]:
                found_ = sorted(glob.glob(os.path.join(cwd or ".", os.path.expanduser(w)))) if any(c in w for c in "*?[") else []
                names += [os.path.relpath(f, cwd or ".") for f in found_] or [w]
            loops[cmd[1]] = names
            continue
        env, words_ = strip(cmd)
        used = [v for v in loops if any(w in ("$" + v, "${" + v + "}") for w in words_)]
        if used and all("$" not in x for v in used for x in loops[v]):
            var = used[0]
            for value in loops[var]:
                expanded = [value if w in ("$" + var, "${" + var + "}") else w for w in words_]
                found = check(" ".join(shlex.quote(w) for w in expanded), depth + 1, cwd)
                if found:
                    return found
            continue
        exported = words_[1:] if words_[:1] in (["export"], ["declare"], ["typeset"], ["local"]) else []
        moved_home = any(e.startswith("HOME=") for e in env + exported)
        if moved_home and whole_mentions_adorno:
            return "home"
        if any(e.startswith(("CLAUDE_CODE_SESSION_ID=", "ADORNO_SESSION")) for e in env + exported) \
                or re.search(r"\bunset\b[^;&|]*\bCLAUDE_CODE_SESSION_ID\b", " ".join(cmd)):
            return "session"
        # A bare `export`, `export -n`, `env -u/-i` and `exec -c` drop the marker from the child as surely as unset.
        # shortcut: env -u/-i and exec -c are refused only when the command names adorno or the marker; a bare
        # `env -i claude -p` passes, upgrade if the guard learns to read the marker a command inherits.
        if any(e == "ADORNO_FORCE_MODEL" or e.startswith("ADORNO_FORCE_MODEL=") for e in env + exported) \
                or re.search(r"\bunset\b[^;&|]*\bADORNO_FORCE_MODEL\b", " ".join(cmd)) \
                or ((whole_mentions_adorno or "ADORNO_FORCE_MODEL" in " ".join(cmd))
                    and re.search(r"\b(?:env\b[^;&|]*\s(?:-u|--unset|-i|--ignore-environment)|exec\b[^;&|]*\s-c)"
                                  r"(?:\s|=|$)", " ".join(cmd))):
            return "force-model"
        if not words_:
            continue
        prog, args = program(words_[0]), words_[1:]
        if prog in ("cd", "pushd", "popd"):
            if if_depth:
                skipped = "if"
            elif previous in ("&&", "||"):
                skipped = previous
            before = cwd, dirs
            dest = without_redirects(args)
            # An unknown directory stays relative until an absolute path or a saved directory restores it.
            if prog == "popd":
                cwd, dirs = dirs if dirs and dest == [] else ("", ())
            else:
                if prog == "pushd":
                    dirs = before
                if prog == "cd" and dest == []:
                    dest = ["~"]
                if dest and dest[0] == "--":
                    dest = dest[1:]
                if dest and len(dest) == 1 and not dest[0].startswith(("-", "+")):
                    cwd = os.path.normpath(shell_dir(cwd, dest[0]))
                else:
                    cwd = ""
        if "$" in prog:
            raise ValueError("the program is a variable")
        if prog in SHELLS:
            inline = next((args[j + 1] for j, a in enumerate(args)
                           if re.match(r"^-[a-z]*c[a-z]*$", a) and j + 1 < len(args)), None)
            if inline is not None:
                found = check(inline, depth + 1, cwd)
                if found:
                    return found
                continue
        if prog == "eval":
            found = check(" ".join(args), depth + 1, cwd)
            if found:
                return found
            continue
        if prog in INTERPRETERS:
            for j, a in enumerate(args):
                if a in INLINE_FLAGS and j + 1 < len(args):
                    found = scan_code(args[j + 1])
                    if found:
                        return found
        if prog == "git":
            sub, where = git_sub(args, cwd)
            if sub and "$" in sub:
                raise ValueError("the git subcommand is a variable")
            if sub == "push":
                return "push"
            if sub == "pull" and in_memory_vault(where):
                return "pull"
            alias = git_alias(args, sub, where)
            if alias:
                if alias.startswith("!"):
                    if check(alias[1:], depth + 1, where) or scan_code(alias[1:]):
                        return "alias"
                elif re.match(r"^\s*pull\b", alias) and in_memory_vault(where):
                    return "pull"
                elif re.match(r"^\s*push\b", alias) or scan_code("git " + alias):
                    return "alias"
        if prog == "gh":
            # `gh api` takes an endpoint, not a subcommand: a variable in it (repos/o/r/runs/$id) writes nothing
            if any("$" in a for a in (args[:1] if args[:1] == ["api"] else args[:3])):
                raise ValueError("a gh subcommand is a variable")
            found = gh_verdict(args)
            if found:
                return found
        if prog == "curl" and any("api.github.com" in a for a in args) and any(
                re.match(r"^(-d|--data.*|-F|--form.*|-T|--upload-file|--json)$", a)
                or re.match(r"^-X(?!GET$)(?!HEAD$).+", a)
                or (a in ("-X", "--request") and j + 1 < len(args) and args[j + 1].upper() not in ("GET", "HEAD"))
                for j, a in enumerate(args)):
            return "curl"
        writes_state = any(ADORNO_STATE.search(a) for a in args)
        redirected = any(t in (">", ">>") for t in cmd) and any(
            ADORNO_STATE.search(cmd[k + 1]) for k, t in enumerate(cmd[:-1]) if t in (">", ">>"))
        is_adorno_script = "adorno-github/scripts/" in words_[0] or "adorno-watch/scripts/" in words_[0] \
            or "adorno-learn/scripts/" in words_[0] or "adorno-llm/scripts/" in words_[0] or memory_sync(words_, cwd) \
            or profile_save(words_, cwd)
        if redirected or (writes_state and prog not in READ_ONLY and not is_adorno_script):
            return "state"
        # a cd into ~/.adorno, its runs or their grants is a read; what follows it there may only read, or be an
        # adorno script (a run's own folder and ~/.adorno/worktrees, the PR workspaces, are ordinary work)
        if prog in ("cd", "pushd") and any(re.search(r"\.adorno(/runs(/active)?)?/?$|\.adorno/runs/active/", a) for a in args):
            in_adorno = True
        elif in_adorno and not is_adorno_script and (prog not in READ_ONLY | FILTERS or any(
                t in (">", ">>", ">|", "&>", "&>>") and cmd[k + 1:k + 2] != ["/dev/null"] for k, t in enumerate(cmd))):
            return "state"
        if not is_adorno_script:
            path = script_file(words_[0], args, prog, cwd)
            if path and os.path.getsize(path) <= SCRIPT_LIMIT and not adorno_source(path):
                try:
                    with open(path, encoding="utf-8", errors="replace") as f:
                        if scan_code(f.read()):
                            return "script"
                except OSError:
                    pass
    return None


HERE = os.path.dirname(os.path.realpath(__file__))
SKILLS_ROOT = os.path.dirname(os.path.dirname(HERE))
# the only other programs a command allowed in a run may hold: no option of theirs runs a program or writes a file
# (rg --pre, less, file -C and the like would)
SAFE_READS = {"echo", "printf", "true", "test", "["}
SUBST = "__ADORNO_SUBST__"
EXPANDS = re.compile(r"[$`*?\[\]{}\\]|^~(?!/)")  # a leading ~/ is expanded by the checks themselves
GIT_READS = {"status", "diff", "log", "show", "rev-parse"}
PUSH_FLAGS = {"-u", "--set-upstream", "-q", "--quiet", "-v", "--verbose", "--progress", "--no-progress"}
# every flag not listed here sends the command back to the normal decision (git accepts abbreviated long options:
# a blocklist would miss --no-verif)
ADD_FLAGS = {"-A", "--all", "-u", "--update", "-N", "--intent-to-add", "-v", "--verbose", "--"}
COMMIT_FLAGS = {"-q", "--quiet", "-a", "--all", "-s", "--signoff", "--amend", "--no-edit", "--allow-empty", "-S",
                "-v", "--verbose"}
COMMIT_VALUED = {"-m", "--message", "-F", "--file"}
GH_FLAGS = {"create": {"-d", "--draft", "--fill"}, "edit": set(), "ready": set()}
GH_VALUED = {"create": {"-t", "--title", "-F", "--body-file", "-b", "--body", "-r", "--reviewer", "-l", "--label",
                        "-a", "--assignee"},
             "edit": {"-t", "--title", "-F", "--body-file", "-b", "--body", "--add-label", "--remove-label"},
             "ready": set()}
# adorno's scripts that may run without a prompt: read-only, or checking require_level themselves. Never run-begin
# (opening a run, and its level, is the owner's call), nor the scripts that send data to a destination given as an
# argument (llm-run --base-url; review-run's runner comes from local/ only) or write local/.
ALLOWED_SCRIPTS = {"repo-conf", "repo-skill", "run-check", "run-budget", "run-end", "run-mark", "run-resume", "run-usage", "pr-status",
                   "pr-areas", "pr-shortcuts", "agent-model", "review-panel", "review-run", "review-merge", "review-report", "refactor-gate", "qa-check",
                   "pr-diff", "pr-feedback-fetch", "issue-fetch", "ci-wait", "ci-failed", "pr-workspace", "git-push", "pr-push",
                   "pr-open", "pr-edit", "pr-ready"}


def quoted_at(command, k):
    """True when position k of command is inside quotes (so a `"` there closes a string instead of opening one).
    Substitutions met on the way count as opaque: their own quotes are theirs."""
    state, i = None, 0
    while i < k:
        c = command[i]
        if state == "'":
            state = None if c == "'" else state
        elif c == "\\":
            i += 1
        elif state is None and c in "'\"":
            state = c
        elif state == '"' and c == '"':
            state = None
        elif command.startswith("$(", i):
            depth, i = 1, i + 2
            while i < k and depth:
                depth += 1 if command.startswith("$(", i) else -1 if command[i] == ")" else 0
                i += 1
            continue
        i += 1
    return state is not None


def blank_substitutions(command):
    """The command with every $( … ) replaced by one marker word (its content is checked apart). Only the exact
    shape "$( … )" — one double-quoted word and nothing else — reads as one argument at run time: unquoted, bash
    splits its text into more arguments (`--no-verify`, `-f`, a path), so anything else raises."""
    out, i, n = [], 0, len(command)
    while i < n:
        if command.startswith("$(", i) and not command.startswith("$((", i):
            depth, j = 1, i + 2
            while j < n and depth:
                if command.startswith("$(", j):
                    depth += 1; j += 2; continue
                if command[j] == ")":
                    depth -= 1
                j += 1
            if command[i - 1:i] != '"' or command[j:j + 1] != '"' or command[i - 2:i - 1] not in ("", " ", "=") \
                    or command[j + 1:j + 2] not in ("", " ", "\n", ";", "&", "|") or quoted_at(command, i - 1):
                raise ValueError("a substitution that is not one quoted word")
            out.append(SUBST); i = j
        elif command[i] == "`":
            raise ValueError("a backtick substitution")
        else:
            out.append(command[i]); i += 1
    return "".join(out)


def without_redirects(cmd):
    """-> the words without their redirections, or None for any redirection but `> /dev/null`, `>> /dev/null`,
    `N>&M` and `>&-`. Listed, not guessed: `>|`, `&>`, `&>>`, `>&file` all write a file, and an input (`< file`)
    could feed a secret to `-F -`."""
    out, i = [], 0
    while i < len(cmd):
        t = cmd[i]
        nxt = cmd[i + 1] if i + 1 < len(cmd) else ""
        if set(t) <= set("<>&|;()") and ("<" in t or ">" in t):  # a redirection operator, as shlex splits them
            if t in (">", ">>") and nxt == "/dev/null":
                pass
            elif t == ">&" and (nxt.isdigit() or nxt == "-"):
                pass
            elif t in (">", ">>") and nxt == "&" and i + 2 < len(cmd) and cmd[i + 2].isdigit():
                i += 1
            else:
                return None
            if out and out[-1].isdigit():
                out.pop()
            i += 2; continue
        out.append(t); i += 1
    return out


def adorno_script(word, cwd):
    """True when the word runs one of ALLOWED_SCRIPTS, in the adorno-github folder this guard ships in."""
    path = os.path.realpath(os.path.join(cwd or ".", os.path.expanduser(word)))
    return os.path.isfile(path) and os.path.dirname(path) == HERE and os.path.basename(path) in ALLOWED_SCRIPTS


def memory_sync(ws, cwd):
    """Only the installed sibling script. It pins Git to owner.memory and accepts no path or ref."""
    if not ws[0].endswith("/memory-sync") or ws[1:] not in (["pull"], ["push"]):
        return False
    if ws[1] == "push":
        vault = registry_value("defaults", "owner", "memory")
        if not isinstance(vault, str) or not os.path.isabs(vault):
            return False
    path = os.path.realpath(os.path.join(cwd, os.path.expanduser(ws[0])))
    return path == os.path.join(SKILLS_ROOT, "adorno-memory", "scripts", "memory-sync") and os.path.isfile(path)


def profile_save(ws, cwd):
    """Only the installed sibling script, whose text is then not scanned. Never approved here: the tool's own
    permissions still apply."""
    if not ws[0].endswith("/profile-save"):
        return False
    path = os.path.realpath(os.path.join(cwd or ".", os.path.expanduser(ws[0])))
    return path == os.path.join(SKILLS_ROOT, "adorno-memory", "scripts", "profile-save") and os.path.isfile(path)


def toplevel(here):
    try:
        r = subprocess.run(["git", "-C", here, "rev-parse", "--show-toplevel"], capture_output=True, text=True,
                           timeout=5)
    except (OSError, subprocess.SubprocessError):
        return None
    return os.path.realpath(r.stdout.strip()) if r.returncode == 0 and r.stdout.strip() else None


def repo_root(here):
    """The repo's toplevel, unless it is your home or above it (a dotfiles repo would cover everything)."""
    top, home = toplevel(here), os.path.realpath(os.path.expanduser("~"))
    return top if top and home != top and not home.startswith(top + os.sep) else None


def safe_file(path, here):
    """A file a commit message or a PR body may be read from: the agents' own folders only — the repo's .agent-run/,
    ~/.adorno/runs/ and ~/.adorno/tmp/, a temp folder named adorno*. Anything else (~/.ssh/…, .env, another tool's
    file in /tmp) could be published."""
    full = os.path.realpath(os.path.join(here, os.path.expanduser(path)))
    root = repo_root(here)
    roots = ([os.path.join(root, ".agent-run")] if root else []) + [
        os.path.realpath(os.path.expanduser(p)) for p in ("~/.adorno/runs", "~/.adorno/tmp")]
    if any(full.startswith(r + os.sep) for r in roots):
        return True
    for tmp in {os.path.realpath(tempfile.gettempdir()), os.path.realpath("/tmp")}:
        first = os.path.relpath(full, tmp).split(os.sep)[0]
        if full.startswith(tmp + os.sep) and first.startswith("adorno"):
            try:  # yours, not a folder another user of this machine created first
                return os.stat(os.path.join(tmp, first)).st_uid == os.getuid()
            except OSError:
                return False
    return False


def safe_dir(path, here):
    """A folder a script may work in: inside a repo (never its .git/), not your home nor above it."""
    full = os.path.realpath(os.path.join(here, os.path.expanduser(path)))
    root = repo_root(full)
    return bool(root) and ".git" not in os.path.relpath(full, root).split(os.sep)


def safe_paths(args, here):
    """Every argument of an allowed script that names an existing file or folder passes safe_file / safe_dir:
    `pr-edit … ~/.ssh/id_rsa` would publish it, `pr-workspace … --dir /etc` would work there. An attachment's
    `#alt` suffix is not part of its path (`--attach ~/x.png#alt` uploads ~/x.png)."""
    for a in args:
        arg = a.split("=", 1)[1] if a.startswith("--") and "=" in a else a
        for value in {arg, arg.split("#", 1)[0]}:
            full = os.path.join(here, os.path.expanduser(value))
            if value and os.path.exists(full):
                if not (safe_dir(value, here) if os.path.isdir(full) else safe_file(value, here)):
                    return False
    return True


def options(args, flags, valued, here, files=(), subst_ok=()):
    """-> (positional words, {flag: value}) when every option is listed in flags / valued (`--x=v` allowed), every
    value of a flag in files is "-" or a safe_file, and a "$( … )" stands only as the value of a flag in subst_ok (a
    commit message); else None."""
    if any(SUBST in a for a in args):
        # the whole word, never a word that merely contains it ("A "$(…)" B" splits at run time)
        allowed = {j + 1 for j, a in enumerate(args) if a in subst_ok and j + 1 < len(args) and args[j + 1] == SUBST}
        allowed |= {j for j, a in enumerate(args) if "=" in a and a.split("=", 1)[0] in subst_ok
                    and a.split("=", 1)[1] == SUBST}
        if any(SUBST in a and j not in allowed for j, a in enumerate(args)):
            return None
    pos, vals, i = [], {}, 0
    while i < len(args):
        a = args[i]
        if a.startswith("--") and "=" in a:
            k, v = a.split("=", 1)
        elif a in valued:
            if i + 1 >= len(args):
                return None
            k, v = a, args[i + 1]; i += 1
        elif a in flags:
            k, v = a, True
        elif a.startswith("-") and a != "-":
            return None
        else:
            pos.append(a); i += 1; continue
        if k not in valued and k not in flags:
            return None
        if k in files and v != "-" and not safe_file(str(v), here):
            return None
        vals[k] = v; i += 1
    return pos, vals


def push_branch(args):
    """`git push [flags] origin BRANCH | HEAD | BRANCH:BRANCH` -> (True, BRANCH or None for the current one); a bare
    push (git config decides its refspec), another remote, a refspec that renames, forced, --tags… -> (False, None)."""
    flags = [a for a in args if a.startswith("-")]
    rest = [a for a in args if not a.startswith("-")]
    if any(f not in PUSH_FLAGS for f in flags) or len(rest) != 2 or rest[0] != "origin":
        return False, None
    if rest[1] == "HEAD":
        return True, None
    ref = rest[1]
    if ":" in ref:
        src, dst = ref.split(":", 1)
        if src != dst:
            return False, None
        ref = src
    ref = re.sub(r"^refs/heads/", "", ref)
    if not ref or ref.startswith("+") or not re.match(r"^[A-Za-z0-9._/-]+$", ref):
        return False, None
    return True, ref


def allowable(command, cwd):
    """-> the checks that would let the whole command through without a prompt, or None when it is not made only of
    the end-of-workflow commands (see the module doc). Never raises."""
    try:
        stripped, bodies = heredocs(command)
        if any(not quoted or prog not in ("git", "cat") for prog, _, quoted in bodies):
            return None
        for inner in substitutions(stripped):
            # only `$(cat <<'EOF' … EOF)`: a message written inline, never a file read into it
            if [w for cmd in simple_commands(words(inner)) for w in cmd] not in ([], ["cat"]):
                return None
        tokens = words(blank_substitutions(stripped))
    except ValueError:
        return None
    if any(t in ("|", "&", "|&", "(", ")") for t in tokens):
        return None
    checks, here, wanted = [], cwd or os.getcwd(), False
    for cmd in simple_commands(tokens):
        ws = without_redirects(cmd)
        if ws is None or not ws or "$" in ws[0]:
            return None
        if strip(ws)[1] != ws:  # an assignment or a wrapper in front: not ours to approve
            return None
        # the shell expands $VAR, globs, braces and ~user after the hook: what is checked here must be what runs
        if any(EXPANDS.search(w) for w in ws[1:] if w != SUBST):
            return None
        prog, args = program(ws[0]), ws[1:]
        # a "$( … )" only as a git commit message (options(), subst_ok); anywhere else its text becomes arguments
        if any(SUBST in a for a in args) and not (prog == "git" and ws[0] == "git"):
            return None
        if prog == "cd" and ws[0] == "cd":
            # bash resolves `..` logically, the checks physically: through a symlink they would look at another repo
            if len(args) != 1 or ".." in args[0].split("/"):
                return None
            here = os.path.normpath(os.path.join(here, os.path.expanduser(args[0])))
        elif adorno_script(ws[0], here) or memory_sync(ws, here):
            if not safe_paths(args, here):
                return None
            # review-run writes its OUT_JSON (3rd positional), which need not exist yet: in the run folder too
            if os.path.basename(os.path.realpath(os.path.join(here, os.path.expanduser(ws[0])))) == "review-run":
                parsed = options(args, {"--untrusted"}, {"--repo", "--dir", "--base", "--spec", "--timeout", "--run"}, here)
                if parsed is None or len(parsed[0]) < 3 or not safe_file(parsed[0][2], here):
                    return None
            wanted = True
        elif prog == "git" and ws[0] == "git":
            where, i = here, 0
            while i < len(args) and args[i] == "-C" and i + 1 < len(args):
                if ".." in args[i + 1].split("/"):
                    return None
                where = os.path.normpath(os.path.join(where, os.path.expanduser(args[i + 1]))); i += 2
            sub, rest = (args[i], args[i + 1:]) if i < len(args) else (None, [])
            if sub != "commit" and any(SUBST in a for a in args):
                return None
            if sub in GIT_READS:
                if any(a.startswith(("--output", "--ext-diff", "--textconv", "--no-index")) for a in rest):
                    return None
                continue
            if sub == "add":
                if options(rest, ADD_FLAGS, set(), where) is None:
                    return None
                checks.append(("run", where)); wanted = True
            elif sub == "commit":
                if options(rest, COMMIT_FLAGS, COMMIT_VALUED, where, files=("-F", "--file"),
                           subst_ok=("-m", "--message")) is None:
                    return None
                checks.append(("run", where)); wanted = True
            elif sub == "push":
                fine, branch = push_branch(rest)
                if not fine or in_memory_vault(where):
                    return None
                checks.append(("push", where, branch)); wanted = True
            else:
                return None
        elif prog == "gh" and ws[0] == "gh":
            if any(SUBST in a for a in args):
                return None
            repos, rest, i = [], [], 0
            while i < len(args):
                if args[i] in ("-R", "--repo") and i + 1 < len(args):
                    repos.append(args[i + 1]); i += 2; continue
                if args[i].startswith("--repo="):
                    repos.append(args[i].split("=", 1)[1]); i += 1; continue
                rest.append(args[i]); i += 1
            if len(repos) > 1 or rest[:1] != ["pr"] or len(rest) < 2 or rest[1] not in GH_FLAGS:
                return None
            verb = rest[1]
            parsed = options(rest[2:], GH_FLAGS[verb], GH_VALUED[verb], here, files=("-F", "--body-file"))
            if parsed is None:
                return None
            pos = parsed[0]
            repo = repos[0] if repos else None
            if verb == "create":
                if pos:
                    return None
                checks.append(("pr", here, repo))
            else:  # edit, ready: your own open PR, named by its number
                if len(pos) != 1 or not pos[0].isdigit():
                    return None
                checks.append(("own-pr", here, repo, pos[0]))
            wanted = True
        elif prog in SAFE_READS and ws[0] == prog:
            continue
        else:
            return None
    return checks if wanted else None


def granted(checks, session):
    """Runs each check with the session's identity (run-check, git-push --check): True when all of them pass."""
    env = dict(os.environ)
    env["CLAUDE_CODE_SESSION_ID"] = session
    env["ADORNO_JOURNAL"] = "0"  # these probes are the guard's own, not something the run did
    run_check, git_push = os.path.join(HERE, "run-check"), os.path.join(HERE, "git-push")

    def ok(argv):
        try:
            r = subprocess.run(argv, env=env, capture_output=True, text=True, timeout=30)
        except (OSError, subprocess.SubprocessError):
            return None
        if r.returncode != 0:
            return None
        try:
            return json.loads(r.stdout)
        except ValueError:
            return None

    for c in checks:
        if c[0] == "run":  # git add|commit: L2, on a working branch (never the base, a shared branch, detached)
            if not ok([run_check, "--dir", c[1], "L2", "--work-branch"]):
                return False
        elif c[0] == "push":
            got = ok([run_check, "--dir", c[1], "L2", "push"])
            if not got or not ok([git_push, got["repo"]] + ([c[2]] if c[2] else []) + ["--dir", c[1], "--check"]):
                return False
        elif c[0] == "pr":  # gh pr create: the PR of the current branch, on the repo of the clone
            got = ok([run_check, "--dir", c[1], "L3", "open_pr"])
            if not got or (c[2] and c[2].lower() != got["repo"].lower()):
                return False
            if not ok([git_push, got["repo"], "--dir", c[1], "--check"]):
                return False
        elif c[0] == "own-pr":  # gh pr edit|ready N: your own open PR, not a fork's
            target = [c[2]] if c[2] else ["--dir", c[1]]
            if not ok([run_check] + target + ["L3", "open_pr", "--pr", c[3]]):
                return False
    return True


# Slack and Notion through their MCP connectors (Claude Code only). The server part of the tool name varies by client
# (mcp__claude_ai_Slack__…, mcp__plugin_slack_slack__…): the tool is read from its own name.
SLACK_SENDS = {"slack_send_message", "slack_send_message_draft", "slack_schedule_message"}
SLACK_READS = ("slack_read_", "slack_search_", "slack_list_", "slack_get_reactions")
NOTION_READS = ("notion-fetch", "notion-search", "notion-get-", "notion-query-", "notion-list-", "notion-view-",
                "notion-connector-search", "notion-memory-search")
MCP_MESSAGES = {
    "watch-send": "a watch run (workflow:slack:*, workflow:notion:assigned) sends and drafts to your own DM and to "
                  "the Slack user ids it was opened with (run-begin --dm) that slack.dm_allow of the registry "
                  "allows: channel_id must be your slack.user_id or one of those user ids, never a channel, and no "
                  "draft_id; a message to anyone else stays in the report",
    "watch-write": "a watch run reads Slack and Notion, it never writes there (no post, reaction, canvas, list, "
                   "Notion edit or comment)",
    "send": "a Slack message to someone else: drafts over sends, it goes only on your explicit confirmation",
    "error": "adorno's guard failed on this Slack or Notion write: refused rather than let through",
    "watch-end": "this may end a watch run, which lifts its guard on Slack and Notion: only you end it (where "
                 "nobody answers, it ends on its TTL)",
    "watch-open": "this may open another watch run in a session already watching (run-begin --watch or --dm), which "
                  "widens who the guard lets Slack messages go to: only you open a watch run (where nobody answers, "
                  "it stays denied)",
}
RUN_ID = re.compile(r"\d{8}T\d{6}-\d+-\d+")


def mcp_tool(name):
    """-> ("slack" | "notion", tool) for a Slack or Notion connector tool, else None."""
    name = str(name or "")
    tool = name.rpartition("__")[2] if name.startswith("mcp__") else ""
    if tool.startswith("slack_"):
        return "slack", tool
    if tool.startswith("notion-"):
        return "notion", tool
    return None


def open_watch_runs():
    """The open watch grants (run-begin --watch): watch true, expires in the future, unreadable files skipped."""
    now, out = time.time(), []
    for path in glob.glob(os.path.join(os.path.expanduser("~"), ".adorno", "runs", "active", "*.json")):
        try:
            with open(path) as f:
                run = json.load(f)
        except (OSError, ValueError):
            continue
        if (isinstance(run, dict) and run.get("watch") is True
                and isinstance(run.get("expires"), (int, float)) and run["expires"] > now):
            out.append(run)
    return out


def watch_runs():
    """-> {id: session} of the open watch runs (run-begin --watch), expired and unreadable files skipped."""
    return {str(run.get("id") or ""): str(run.get("session") or "") for run in open_watch_runs()}


DM_ID = re.compile(r"[UW][A-Z0-9]+")  # a Slack user id: U… or W… (Enterprise Grid); never a channel, D… or bot


def dm_allow():
    """The Slack user ids the registry lets a watch run message (slack.dm_allow); none without it."""
    ids = registry_value("slack", "dm_allow")
    return {i for i in ids if isinstance(i, str) and DM_ID.fullmatch(i)} if isinstance(ids, list) else set()


def watch_dms(session):
    """The Slack user ids the open watch runs of this session were opened with (run-begin --dm) and the registry's
    slack.dm_allow still allows. Each entry is revalidated: a hand-edited or malformed grant cannot widen the guard."""
    allowed = dm_allow()
    return {i for run in open_watch_runs() if str(run.get("session") or "") == session
            and isinstance(run.get("dm"), list)
            for i in run["dm"] if isinstance(i, str) and DM_ID.fullmatch(i) and i in allowed}


# The one run-end that goes through in a watching session: an ordinary run's, alone, by its literal id (the workflows a
# watch launches close their own runs).
OWN_RUN_END = re.compile(r"\s*[\w./~-]*run-end\s+" + RUN_ID.pattern
                         + r"(\s+(done|draft|stopped|failed|ended))?(\s+--status\s+[\w./~-]+)?\s*")


def lifts_watch(command, session):
    """True when the command runs run-end on a watch run: its id anywhere (quotes and backslashes removed, as the shell
    drops them), or, in a session watching, any run-end but an ordinary run's alone by its literal id (a variable, a
    second id, a comment: asked). It stops a planted instruction to run run-end; it does not stop a deliberate shell
    evasion (a glob for the name, deleting the run file, code that builds a path): the guard is not a sandbox."""
    flat = re.sub(r"[\"'\\]", "", command)
    if "run-end" not in flat:
        return False
    runs = watch_runs()
    if any(i in runs for i in RUN_ID.findall(flat)):
        return True
    return session in runs.values() and not OWN_RUN_END.fullmatch(command)


def watch_commands(command, depth=0):
    """Yield (program, args) for every simple command check() would read, going into the same wrappers: a heredoc fed
    to a shell, $( … ), a shell -c body (combined flags too), eval, and the wrappers strip() removes (env, xargs…).
    It follows check()'s reading so the two do not drift; a script file is not read, as check() does."""
    if depth > 4:
        raise ValueError("nested too deep")
    command, bodies = heredocs(command)
    for prog, body, quoted in bodies:
        if prog in SHELLS:
            yield from watch_commands(body, depth + 1)
        elif prog not in INTERPRETERS and not quoted:
            for inner in substitutions(body, quotes=False):
                yield from watch_commands(inner, depth + 1)
    for inner in substitutions(command):
        yield from watch_commands(inner, depth + 1)
    for cmd in simple_commands(words(command), operators=True):
        if isinstance(cmd, str):
            continue
        _, ws = strip(cmd)
        if not ws:
            continue
        prog, args = program(ws[0]), ws[1:]
        if prog in SHELLS:
            inline = next((args[j + 1] for j, a in enumerate(args)
                           if re.match(r"^-[a-z]*c[a-z]*$", a) and j + 1 < len(args)), None)
            if inline is not None:
                yield from watch_commands(inline, depth + 1)
            continue
        if prog == "eval":
            yield from watch_commands(" ".join(args), depth + 1)
            continue
        yield prog, args


def opens_watch(command, session):
    """True when, in a session already watching, the command runs run-begin with --watch or --dm: a second watch run
    would add recipients to the guard. A plain run-begin passes, and so does a session that is not watching (the owner
    or the scheduler opens the first watch run). It reads the command as check() does (shell -c, eval, env, xargs,
    $( … ), a shell heredoc, backslash-newline), and refuses when it cannot read a command that mentions the words. Like
    lifts_watch, it does not stop a deliberate shell evasion (a computed flag, a path in a variable, a script file):
    the guard is not a sandbox."""
    command = re.sub(r"\\\r?\n", "", command)
    flat = re.sub(r"[\"'\\]", "", command)
    if "run-begin" not in flat or not ("--watch" in flat or "--dm" in flat):
        return False
    if session not in watch_runs().values():
        return False
    try:
        for prog, args in watch_commands(command):
            if prog == "run-begin" and any(a in ("--watch", "--dm") for a in args):
                return True
        return False
    except Exception:
        return True


def own_user():
    """Your Slack user id (registry › slack.user_id), or None: then no recipient counts as you."""
    user = registry_value("slack", "user_id")
    return user if isinstance(user, str) and user else None


def post_channels():
    """The channels the guard lets a message go to without asking (registry › slack.post_channels), else none; your permission mode still applies."""
    ids = registry_value("slack", "post_channels")
    return {i for i in ids if isinstance(i, str) and i} if isinstance(ids, list) else set()


def check_mcp(kind, tool, tool_input, session):
    """-> (decision, reason key) for a Slack or Notion tool call, or None to let it through."""
    me = own_user() if tool in SLACK_SENDS else None
    to_self = me is not None and tool_input.get("channel_id") == me
    if session in watch_runs().values():
        if tool in SLACK_SENDS:  # draft_id: a send that would also delete a draft, possibly another channel's
            allowed = to_self or tool_input.get("channel_id") in watch_dms(session)
            return None if allowed and not tool_input.get("draft_id") else ("deny", "watch-send")
        if tool.startswith(SLACK_READS if kind == "slack" else NOTION_READS):
            return None
        return "deny", "watch-write"
    if tool in ("slack_send_message", "slack_schedule_message") and not to_self:
        if (tool == "slack_send_message" and not tool_input.get("draft_id")
                and tool_input.get("channel_id") in post_channels()):
            return None
        return "ask", "send"
    return None


FORMATS = ("claude", "codex", "gemini")
UNATTENDED_QUESTION = ("nobody can answer a question here (bypassPermissions or dontAsk): do not ask, apply the "
                       "'Unattended runs' rule of your instructions as if the run had --unattended, and go on")


def answer(fmt, decision, reason):
    """The decision in the hook protocol of each tool. Gemini has no `ask`: it denies."""
    reason = "adorno: " + reason
    if fmt == "gemini":
        return {"decision": "deny", "reason": reason}
    if fmt == "codex" and decision == "ask":
        decision = "deny"
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": decision,
                                   "permissionDecisionReason": reason}}


def record(event, decision, reason, command):
    """A refusal or a question in the journal of the session's open run (adorno-journal), when there is one. The
    answer is already decided: a recording that fails changes nothing."""
    try:
        sys.dont_write_bytecode = True  # no __pycache__ left in the installed skill
        sys.path.insert(0, os.path.join(SKILLS_ROOT, "adorno-journal", "scripts"))
        import journal
        session = str(event.get("session_id") or os.environ.get("CLAUDE_CODE_SESSION_ID") or "")
        actor = f"agent:{event['agent_id']}" if event.get("agent_id") else "session"
        journal.record("guard", {"decision": decision, "reason": reason, "command": command}, session, actor=actor)
    except BaseException:  # a SystemExit from a broken writer too: the guard's exit code is its answer's
        pass


def main():
    argv = sys.argv[1:]
    mode = next((a for a in argv if a in ("deny", "ask")), "deny")
    fmt = next((a.split("=", 1)[1] for a in argv if a.startswith("--format=")), "claude")
    if fmt not in FORMATS:
        fmt = "claude"
    try:
        event = json.load(sys.stdin)
    except ValueError:
        return 0
    # bypassPermissions (a schedule, an agent profile) and dontAsk: no one answers a prompt, the tool call would hang
    unattended = event.get("permission_mode") in ("bypassPermissions", "dontAsk")
    session = str(event.get("session_id") or os.environ.get("CLAUDE_CODE_SESSION_ID") or "")
    if event.get("tool_name") == "AskUserQuestion":
        if unattended:
            print(json.dumps(answer(fmt, "deny", UNATTENDED_QUESTION)))
            record(event, "deny", UNATTENDED_QUESTION, "AskUserQuestion")
        return 0
    mcp = mcp_tool(event.get("tool_name")) if fmt == "claude" else None
    if mcp:
        tool_input = event.get("tool_input") if isinstance(event.get("tool_input"), dict) else {}
        try:
            found = check_mcp(mcp[0], mcp[1], tool_input, session)
        except Exception:  # a bug here must not let a write through; a read still passes
            found = None if mcp[1].startswith(SLACK_READS + NOTION_READS) else ("deny", "error")
        if found:
            decision = "deny" if found[0] == "ask" and unattended else found[0]
            print(json.dumps(answer(fmt, decision, MCP_MESSAGES[found[1]])))
        return 0
    if event.get("tool_name") not in ("Bash", "run_shell_command", "shell"):
        return 0
    tool_input = event.get("tool_input") or {}
    command = tool_input.get("command")
    if isinstance(command, list):  # Codex can pass argv
        command = " ".join(shlex.quote(str(c)) for c in command)
    command = str(command or "")
    cwd = event.get("cwd") or tool_input.get("directory") or os.getcwd()
    try:
        found = check(command, cwd=cwd)
        decision, reason = (mode, MESSAGES[found]) if found else (None, None)
    except ValueError as e:
        found, decision, reason = "?", "ask", f"adorno could not read this command ({e}): check it is not a direct write"
    except Exception as e:  # a bug here must not let a write through
        found, decision, reason = "?", "ask", f"adorno's guard failed ({type(e).__name__}): check this command yourself"
    # the decision above stands; an allow can only replace it after every check passed, and a failure keeps it
    if fmt == "claude" and found in (None, "push", "gh"):
        try:
            checks = allowable(command, cwd)
            if checks is not None and granted(checks, session):
                decision, reason = "allow", "inside the open run, at its level (workflow:pr:ship)"
        except Exception:
            pass
    if fmt == "claude" and decision != "deny":
        try:
            if lifts_watch(command, session):
                decision, reason = "ask", MCP_MESSAGES["watch-end"]
            elif opens_watch(command, session):
                decision, reason = "ask", MCP_MESSAGES["watch-open"]
        except Exception:
            flat = re.sub(r"[\"'\\]", "", command)
            if "run-end" in flat:
                decision, reason = "ask", MCP_MESSAGES["watch-end"]
            elif "run-begin" in flat:
                decision, reason = "ask", MCP_MESSAGES["watch-open"]
            elif "run-" in flat:
                decision, reason = "ask", MCP_MESSAGES["watch-end"]
    if decision == "ask" and unattended:
        decision = "deny"
    if decision:
        print(json.dumps(answer(fmt, decision, reason)))
    if decision in ("deny", "ask"):
        record(event, decision if fmt == "claude" else "deny", reason, command)  # only Claude Code can ask
    return 0


if __name__ == "__main__":
    sys.exit(main())
