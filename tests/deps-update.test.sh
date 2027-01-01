#!/usr/bin/env bash
# Tests for bin/deps_update.py: fake gh and kit, PyPI read from files, a local bare repo as origin. No network.
# Usage: tests/deps-update.test.sh
# shellcheck disable=SC2034  # variables read by check's eval
set -uo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
export HOME="$TMP/home" GIT_CONFIG_NOSYSTEM=1
mkdir -p "$HOME" "$TMP/bin" "$TMP/api" "$TMP/pypi/playwright"
git config --global user.name o; git config --global user.email o@example.com

pass=0 fail=0
ok() { pass=$((pass + 1)); printf '  ok   %s\n' "$1"; }
ko() { fail=$((fail + 1)); printf '  FAIL %s\n' "$1"; [ -z "${2:-}" ] || printf '       %s\n' "$2"; }
check() { if eval "$2"; then ok "$1"; else ko "$1" "$2"; fi; }
expect_exit() {
  local code="$1" name="$2"; shift 3
  out="$("$@" 2>"$TMP/err" </dev/null)"; got=$?
  if [ "$got" = "$code" ]; then ok "$name"; else ko "$name" "exit $got, want $code: $(tail -c 400 "$TMP/err")"; fi
}

OLD=1111111111111111111111111111111111111111 NEW=2222222222222222222222222222222222222222
# gh api: the answer is the file named after the path; each write is logged, its body kept
cat >"$TMP/bin/gh" <<'SH'
#!/usr/bin/env bash
[ "$1" = api ] || exit 9
shift; method=GET
if [ "$1" = -X ]; then method="$2"; shift 2; fi
printf '%s %s\n' "$method" "$*" >>"$TMP/gh.log"
if [ "$method" != GET ]; then
  [ ! -e "$TMP/pr-fails" ] || { echo "HTTP 403" >&2; exit 1; }
  for a in "$@"; do case "$a" in body=@*) cp "${a#body=@}" "$TMP/pr-body.md" ;; esac; done
  echo '{"html_url": "https://github.com/acme/kit/pull/7"}'; exit 0
fi
f="$TMP/api/$(printf '%s' "$1" | tr '/?&=:' '_____')"
[ -e "$f" ] || { echo "HTTP 404: $1" >&2; exit 1; }
cat "$f"
SH
chmod +x "$TMP/bin/gh"
export TMP PATH="$TMP/bin:$PATH" ADORNO_PYPI="file://$TMP/pypi" GITHUB_REPOSITORY=acme/kit GH_TOKEN=t
printf '{"tag_name": "v7.0.1"}' >"$TMP/api/repos_actions_checkout_releases_latest"
printf '{"sha": "%s"}' "$NEW" >"$TMP/api/repos_actions_checkout_commits_v7.0.1"
printf '{"tag_name": "v2.0.0"}' >"$TMP/api/repos_acme_tool_releases_latest"
printf '{"sha": "%s"}' "$NEW" >"$TMP/api/repos_acme_tool_commits_v2.0.0"
pulls() { for b in build_update-imports build_update-python ci_update-actions; do
  printf '%s' "$1" >"$TMP/api/repos_acme_kit_pulls_state_open_base_master_head_acme_$b"; done; }
pulls '[]'
printf '{"releases": {"1.9.0": [{"yanked": false}], "1.64.0": [{"yanked": false}], "1.66.1": [{"yanked": false}],
  "1.67.0": [{"yanked": true}], "1.68.0": [], "2.0.0rc1": [{"yanked": false}]}}' >"$TMP/pypi/playwright/json"

# a small repo with the three groups, and its origin
git init -q -b master "$TMP/seed"; cd "$TMP/seed" || exit 1
mkdir -p bin tests .github/workflows vendor
cp "$ROOT/bin/deps_update.py" bin/
cat >bin/kit <<'SH'
#!/usr/bin/env bash
echo "$*" >>"$TMP/kit.log"
case "$*" in
  "import --check") cat "$TMP/kit-report"; exit "$(cat "$TMP/kit-code")" ;;
  "import --update") echo new >vendor/item; printf 'up:\n  fetched: %s\n' "$RANDOM$RANDOM" >kit.lock ;;
  build) mkdir -p dist; echo built >dist/item ;;
esac
SH
chmod +x bin/kit; echo old >vendor/item
for f in a b; do printf '# /// script\n# requires-python = ">=3.11"\n# dependencies = ["playwright==1.64.0", "pyyaml>=6"]\n# ///\nX = "playwright==1.64.0"\n' >"tests/$f.py"; done
printf 'steps:\n  - uses: ./local\n  - uses: actions/checkout@%s  # v4.3.1\n    with: {}\n  - uses: acme/tool/sub@%s  # v2.0.0\n' "$OLD" "$OLD" >.github/workflows/a.yml
printf 'steps:\n  - name: x\n    uses: actions/checkout@%s  # v4.3.1\n' "$OLD" >.github/workflows/b.yml
git add -A; git commit -q -m init; git clone -q --bare "$TMP/seed" "$TMP/origin.git"

fresh() { cd "$TMP" || exit 1; rm -rf work out; git clone -q origin.git work; cd work || exit 1; : >"$TMP/gh.log"; : >"$TMP/kit.log"; }
up() { python3 bin/deps_update.py update "$1" "$TMP/out"; }
# publish runs on another machine: a clean checkout, and only OUT
pub() { git reset -q --hard; git clean -fdq; python3 bin/deps_update.py publish "$1" "$TMP/out"; }
tip() { git -C "$TMP/origin.git" rev-parse -q --verify "refs/heads/$1"; }
MASTER="$(tip master)"

echo "actions"
fresh; expect_exit 0 "an outdated action" -- up actions
check "every use moves, pinned by commit with its version" '[ "$(grep -h "actions/checkout@$NEW  # v7.0.1" .github/workflows/*.yml | wc -l)" -eq 2 ]'
check "a current action and a local one stay" 'grep -q "acme/tool/sub@$OLD  # v2.0.0" .github/workflows/a.yml && grep -q "uses: ./local" .github/workflows/a.yml'
check "the body gives both versions" 'grep -q "^    actions/checkout: v4.3.1 -> v7.0.1$" "$TMP/out/body.md"'
fresh; printf '  - uses: acme/tool@v2\n' >>.github/workflows/b.yml
expect_exit 1 "an action not pinned by commit is an error, not up to date" -- up actions
fresh; printf '{"tag_name": "v7;id"}' >"$TMP/api/repos_acme_tool_releases_latest"
expect_exit 1 "a tag that is not a version is refused" -- up actions
rm "$TMP/api/repos_acme_tool_releases_latest"
expect_exit 1 "a failed lookup fails" -- up actions
check "it writes no body" '[ ! -e "$TMP/out/body.md" ]'
printf '{"tag_name": "v1.9.0"}' >"$TMP/api/repos_acme_tool_releases_latest"; printf '{"sha": "%s"}' "$NEW" >"$TMP/api/repos_acme_tool_commits_v1.9.0"
fresh; expect_exit 0 "an older latest release" -- up actions
check "never downgrades" 'grep -q "acme/tool/sub@$OLD  # v2.0.0" .github/workflows/a.yml'

echo "python"
fresh; expect_exit 0 "an outdated package" -- up python
check "every header moves to the latest stable, not yanked, by number" '[ "$(grep -h "^# dependencies = \[\"playwright==1.66.1\", \"pyyaml>=6\"\]" tests/*.py | wc -l)" -eq 2 ]'
check "text outside the header stays" 'grep -q "^X = \"playwright==1.64.0\"" tests/a.py'
git commit -q -am moved; rm -rf "$TMP/out"
expect_exit 0 "up to date" -- up python
check "nothing changed, no body" '[ -z "$(git status --porcelain)" ] && [ ! -e "$TMP/out/body.md" ]'
expect_exit 0 "publish with nothing to do" -- pub python
check "no commit, no call" '[ ! -s "$TMP/gh.log" ] && ! tip build/update-python'
mv "$TMP/pypi/playwright/json" "$TMP/pypi/kept"
fresh; expect_exit 1 "PyPI unreachable fails" -- up python
mv "$TMP/pypi/kept" "$TMP/pypi/playwright/json"
fresh; printf '# /// script\n# dependencies = ["playwright==1.*"]\n# ///\n' >tests/a.py
expect_exit 1 "a pin it cannot read is an error" -- up python

echo "imports"
printf 'up: 2 commit(s) behind\r## Injected\n' >"$TMP/kit-report"
echo 0 >"$TMP/kit-code"; fresh; expect_exit 0 "imports up to date" -- up imports
check "only the check ran" '[ "$(cat "$TMP/kit.log")" = "import --check" ] && [ ! -e "$TMP/out/body.md" ]'
echo 3 >"$TMP/kit-code"; fresh; expect_exit 1 "a failed check fails" -- up imports
check "nothing is updated after it" '[ "$(cat "$TMP/kit.log")" = "import --check" ]'
echo 1 >"$TMP/kit-code"; fresh; expect_exit 0 "imports behind" -- up imports
cp "$TMP/kit-report" "$TMP/report-kept"
check "updated, then dist/ rebuilt" '[ "$(tail -2 "$TMP/kit.log" | tr "\n" ,)" = "import --update,build," ]'
check "upstream text stays inside the block" 'grep -q "^    ## Injected" "$TMP/out/body.md" && ! grep -q "^## Injected" "$TMP/out/body.md"'

: >"$TMP/kit-report"; fresh; expect_exit 1 "a check that crashed is not up to date" -- up imports
yes x | head -40000 >"$TMP/kit-report"; fresh; up imports >/dev/null
check "a long report is cut under GitHub's limit" '[ "$(wc -c <"$TMP/out/body.md")" -lt 65536 ]'
cp "$TMP/report-kept" "$TMP/kit-report"; fresh; up imports >/dev/null

echo "publish"
GH_TOKEN="" expect_exit 1 "no token" -- pub imports
check "it names the secret" 'grep -q DEPS_UPDATE_TOKEN "$TMP/err"'
expect_exit 0 "a first PR" -- pub imports
check "opened from its branch onto master" 'grep -q "^POST repos/acme/kit/pulls -f head=build/update-imports -f base=master" "$TMP/gh.log"'
check "the branch holds vendor/ and dist/" 'git -C "$TMP/origin.git" show build/update-imports:vendor/item | grep -q new && git -C "$TMP/origin.git" show build/update-imports:dist/item | grep -q built'
check "with the body" 'grep -q "^    up: 2 commit" "$TMP/pr-body.md"'
first="$(tip build/update-imports)"
pulls '[{"number": 7}]'
fresh; up imports >/dev/null; expect_exit 0 "the same update again" -- pub imports
check "no new push, the PR refreshed, no second one" '[ "$(tip build/update-imports)" = "$first" ] && grep -q "^PATCH repos/acme/kit/pulls/7" "$TMP/gh.log" && ! grep -q ^POST "$TMP/gh.log"'
sed -i.bak 's/echo new/echo newer/' "$TMP/seed/bin/kit"; rm "$TMP/seed/bin/kit.bak"
git -C "$TMP/seed" commit -q -am next; git -C "$TMP/seed" push -q "$TMP/origin.git" master; MASTER="$(tip master)"
fresh; up imports >/dev/null; expect_exit 0 "a newer update" -- pub imports
check "one commit on the new master" '[ "$(git -C "$TMP/origin.git" rev-parse build/update-imports^)" = "$MASTER" ] && git -C "$TMP/origin.git" show build/update-imports:vendor/item | grep -q newer'
fresh; git checkout -q build/update-imports; echo mine >mine; git add mine; git commit -q -m mine; git push -q origin build/update-imports
theirs="$(tip build/update-imports)"
fresh; up imports >/dev/null; expect_exit 0 "a branch with someone's commit" -- pub imports
check "left as it is, and said" '[ "$(tip build/update-imports)" = "$theirs" ] && grep -q "::warning::build/update-imports" <<<"$out" && [ ! -s "$TMP/gh.log" ]'
git -C "$TMP/origin.git" update-ref refs/heads/build/update-imports "$first"
cat >"$TMP/bin/git" <<'SH'
#!/usr/bin/env bash
# someone pushes between the read of the branch and our push
case " $* " in *" push "*) [ ! -e "$TMP/race" ] || "$REAL_GIT" -C "$TMP/origin.git" update-ref refs/heads/build/update-imports "$(cat "$TMP/race")" ;; esac
exec "$REAL_GIT" "$@"
SH
REAL_GIT="$(command -v git)"; export REAL_GIT; chmod +x "$TMP/bin/git"; hash -r
fresh; up imports >/dev/null; echo "$theirs" >"$TMP/race"
expect_exit 1 "a commit pushed meanwhile" -- pub imports
check "is not overwritten" '[ "$(tip build/update-imports)" = "$theirs" ]'
rm "$TMP/race" "$TMP/bin/git"; hash -r
while IFS='|' read -r what change; do
  fresh; up imports >/dev/null; eval "$change"; git add -A; git diff --cached --binary >"$TMP/out/change.patch"
  expect_exit 1 "a forged change is refused: $what" -- pub imports
  check "as such" 'grep -q "its change may not touch" "$TMP/err"'
done <<'CASES'
the updater|echo evil >>bin/deps_update.py
a workflow|echo evil >.github/workflows/evil.yml
a name that starts like an allowed file|echo evil >kit.lockevil
a folder that starts with a space|mkdir " vendor"; echo evil >" vendor/x"
a link|ln -s /etc/hosts vendor/link
a .gitattributes|echo "* -diff" >vendor/.GITATTRIBUTES
CASES
check "nothing is pushed" '[ "$(tip build/update-imports)" = "$theirs" ] && [ ! -s "$TMP/gh.log" ]'
pulls '[]'; touch "$TMP/pr-fails"
fresh; up python >/dev/null; expect_exit 1 "the PR call fails after the push" -- pub python
rm "$TMP/pr-fails"
fresh; up python >/dev/null; expect_exit 0 "the next run" -- pub python
check "opens the missing PR" 'grep -q "^POST .*head=build/update-python" "$TMP/gh.log"'
check "master never moved" '[ "$(tip master)" = "$MASTER" ]'

echo "branches and titles"
# shellcheck disable=SC1091
. "$ROOT/dist/claude-plugin/skills/adorno-github/scripts/_lib.sh"; set +e  # as pr.yml does
pattern="$(sed -n "s/^  branch_pattern: '\(.*\)'$/\1/p" "$ROOT/repos.yaml")"
while IFS="$(printf '\t')" read -r branch title; do
  check "$branch passes the pr-title check" '[ -n "$pattern" ] && [[ "$branch" =~ $pattern ]] && [[ "$title" =~ $CC_TITLE_RE ]]'
done < <(python3 -B -c 'import sys; sys.path.insert(0, sys.argv[1]); import deps_update as d; [print(b, t, sep="\t") for b, t, _ in d.GROUPS.values()]' "$ROOT/bin")

echo "bot PRs"
# the pr.yml step as the runner runs it: a bot's own branch (dependabot/…) skips the branch check, not the title
pr_script="$(python3 -B - "$ROOT/.github/workflows/pr.yml" <<'PY'
import sys
lines = open(sys.argv[1]).read().splitlines()
i = next(n for n, l in enumerate(lines) if l.strip() == "run: |")
indent = len(lines[i]) - len(lines[i].lstrip()) + 2
body = []
for l in lines[i + 1:]:
    if l.strip() and len(l) - len(l.lstrip()) < indent:
        break
    body.append(l[indent:])
print("\n".join(body))
PY
)"
pr_title() { TITLE="$1" BRANCH="$2" AUTHOR_TYPE="$3" bash -c "$pr_script"; }
check "the step reads the author type from the PR" 'grep -q "AUTHOR_TYPE: \${{ github.event.pull_request.user.type }}" "$ROOT/.github/workflows/pr.yml"'
cd "$ROOT" || exit 1
expect_exit 0 "a bot PR on its own branch passes" -- pr_title "build(deps): bump the npm_and_yarn group" "dependabot/npm_and_yarn/x" Bot
expect_exit 1 "a bot PR still needs a Conventional Commit title" -- pr_title "Bump the npm_and_yarn group" "dependabot/npm_and_yarn/x" Bot
expect_exit 1 "a human PR on a bot branch fails" -- pr_title "build(deps): bump the npm_and_yarn group" "dependabot/npm_and_yarn/x" User
check "the error names branch_pattern" 'grep -q "does not match branch_pattern" "$TMP/err"'
expect_exit 0 "a human PR on a matching branch passes" -- pr_title "build(deps): bump the npm_and_yarn group" "build/update-imports" User

echo
echo "$pass passed, $fail failed"
[ "$fail" -eq 0 ]
