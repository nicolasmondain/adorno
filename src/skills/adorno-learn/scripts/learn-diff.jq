# Input: existing candidates, then the comparison. Never copy a PR body into the profile proposal.
def principle:
  if .before != null then
    if (.after | endswith("?")) and (.before | endswith("?") | not) then
      ["voice","review-ask","Phrase review feedback as a question."]
    elif (.after | length) < (.before | length) then
      ["voice","short-replies","Keep review comments and replies concise."]
    elif (.after | length) > (.before | length) then
      ["voice","expand-replies","Give more context in review comments and replies."]
    else ["voice","review-wording","Check the wording of a review comment before sending it."] end
  else
    (if .body | test("\\b(tests?|coverage|specs?)\\b";"i") then ["code","tests","test coverage"]
     elif .body | test("\\b(batch|index|query|performance|scale|latency)\\b";"i") then ["tech","scale","performance and scalability"]
     elif .body | test("\\b(nitpick|typo|formatting)\\b";"i") then ["process","nits","minor style issues"]
     elif .body | test("\\b(type|types|naming|rename)\\b";"i") then ["code","clarity","types and naming"]
     else ["process","findings","additional inline findings"] end) as [$kind,$topic,$label]
    | if .ordinal != null then [$kind, "review-skip-"+$topic, "Leave "+$label+" out of the inline review."]
      else [$kind, "review-flag-"+$topic, "Flag "+$label+" in the inline review."] end
  end;

.[0] as $known
| [ $known[].occurrences[]? ] as $seen
| .[1] | [.dropped[],.reworded[],.added[]] | map(
    (if .ordinal != null then [.url,.path,.line,.ordinal] | map(@uri) | join("/") else .url end) as $id
    | select(($seen | index($id)) == null)
    | principle as [$kind,$key,$proposal]
    | (first($known[] | select(.kind == $kind and (.key == $key or .proposal == $proposal))) // {}) as $prior
    | {key:($prior.key // $key),kind:$kind,origin:"learn-diff",strength:"inferred",occurrence:$id,evidence:[.url],
       target:($prior.target // {voice:"voice.md",tech:"engineering-scale.md",code:"engineering-types.md",process:"process.md"}[$kind]),
       proposal:$proposal,observation:(
         if .ordinal != null then "Removed an inline comment at \(.path):\(.line) (draft \(.ordinal + 1))."
         elif .before != null then "Reworded a draft before sending it."
         else "Added a comment before submitting." end)})
