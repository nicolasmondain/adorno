#!/usr/bin/env bash
# Only local fixtures. The existing readers test matching and sync separately.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
S="$ROOT/src/skills/adorno-memory/scripts"
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
export HOME="$TMP/home"
mkdir -p "$HOME/.adorno" "$TMP/repos/app/rules"
jq -n --arg root "$TMP" '{defaults:{owner:{memory:$root}},repos:{"example/app":{}}}' >"$HOME/.adorno/registry.json"

for severity in blocker major minor question unsupported; do
  printf '%s\n' '---' 'rule: Check totals.' 'tags: [billing]' 'promoted: adorno' "severity: $severity" '---' \
    >"$TMP/repos/app/rules/$severity.md"
done
"$S/repo-recall" example/app --paths src/billing/x.ts --for review | jq -e '
  [.applied[].severity] == ["blocker","major","minor","question",null] and .bad_notes == 0'
echo "ok valid severity overrides survive recall and unsupported overrides leave the rule in place"
for invalid in '{' '["path",42]' '{"path":"x"}'; do
  rc=0
  "$S/repo-recall" example/app --paths-json <<<"$invalid" >"$TMP/out" 2>"$TMP/err" || rc=$?
  [ "$rc" = 2 ] && [ ! -s "$TMP/out" ] && grep -q 'paths-json expects' "$TMP/err" || exit 1
done
echo "ok malformed path arrays fail before recall"

export PATH="$TMP/bin:$PATH"
mkdir -p "$TMP/bin" "$TMP/a" "$TMP/b"
ln -s "$ROOT/tests/fake-gh" "$TMP/bin/gh"
G="$ROOT/src/skills/adorno-github/scripts"
jq --arg root "$TMP" '.defaults.owner.memory = $root | .repos["acme/docs"].memory_dir = "app"' \
  "$ROOT/tests/fixtures/repos.json" >"$HOME/.adorno/registry.json"
for name in a b; do
  "$G/run-begin" --dir "$TMP/$name" --workflow workflow:feature:build --mode auto --level L1 --repo acme/docs >"$TMP/$name.json"
done
id="$(jq -r .id "$TMP/a.json")"
other="$(jq -r .id "$TMP/b.json")"
if "$G/run-mark" memory agent:feat:back '["docs/rules#amount"]' 2>"$TMP/err"; then exit 1; fi
"$G/run-mark" memory agent:feat:back '["docs/rules#amount","docs/rules#amount"]' --run "$id" >/dev/null
jq -se '[.[] | select(.kind=="memory") | .rules] == [["docs/rules#amount"]]' "$(jq -r .journal "$TMP/a.json")/events.jsonl"
jq -se 'all(.[]; .kind != "memory")' "$(jq -r .journal "$TMP/b.json")/events.jsonl"

git -C "$TMP/a" init -q
git -C "$TMP/a" -c user.email=t@t -c user.name=t commit -qm base --allow-empty
mkdir "$TMP/a/reviews"
echo '[{"agent":"agent:review:code","file":"reviews/code.json","model":null}]' >"$TMP/a/panel.json"
echo '{"agent":"agent:review:code","verdict":"pass","findings":[{"title":"Test totals","severity":"minor",
  "file":"billing/x.ts","line":2,"rules":["docs/rules#minor","docs/rules#minor"]}]}' >"$TMP/a/reviews/code.json"
"$S/repo-recall" acme/docs --for review --paths billing/x.ts >"$TMP/a/memory-adorno.json"
cp "$TMP/a/memory-adorno.json" "$TMP/a/memory-review-code.json"
scope=(--run "$id" --memory "$TMP/a/memory-adorno.json" --memory-slice agent:review:code "$TMP/a/memory-review-code.json")
"$G/run-mark" memory agent:review:code '["docs/rules#minor"]' --run "$id" >/dev/null
"$G/review-merge" --expect "$TMP/a/panel.json" "${scope[@]}" "$TMP/a/reviews" >"$TMP/a/review.json"
echo '{"summary":{"language":"en","context":"Billing","goal":"Test totals"},
  "decisions":[{"ref":0,"severity":"minor","status":"kept","rules":["docs/rules#minor"]}]}' >"$TMP/a/review-decisions.json"
echo '{"body":"","comments":[]}' >"$TMP/a/review-final.json"
"$G/review-analysis" build acme/docs#123 "$TMP/a" --workspace "$TMP/a" "${scope[@]}" | jq -e '.findings == 1'
jq -se '[.[] | select(.type=="finding")] as $f | [$f[].stage] == ["produced","merged","decided"]
  and all($f[]; .rules == ["docs/rules#minor"])' "$(jq -r .journal "$TMP/a.json")/events.jsonl"
jq -se 'all(.[]; .type != "finding" and .kind != "memory")' "$(jq -r .journal "$TMP/b.json")/events.jsonl"
"$G/run-end" "$id" "done" >/dev/null
"$G/run-end" "$other" "done" >/dev/null
"$ROOT/src/skills/adorno-learn/scripts/learn-usage" --runs "$HOME/.adorno/runs" | jq -e --arg id "$id" '
  .window.runs == 2 and any(.rules[]; .id == "docs/rules#minor" and .loaded.count == 2 and .cited.count == 2
    and [.cited.by[].agent] == ["agent:adorno","agent:review:code"] and all(.cited.by[]; .run | endswith($id)))'
echo "ok only the selected run records handoffs and findings, counted once per citing agent"
