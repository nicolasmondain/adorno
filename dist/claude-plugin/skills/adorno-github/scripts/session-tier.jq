def tier_order: ["fast", "balanced", "deep", "frontier"];

# Both the workflow override and the observed model can be native IDs or aliases.
def model_tier($aliases):
  if type != "string" or . == "inherit" then null
  else . as $model
    | [tier_order[] as $t | $aliases[$t] as $alias | select($alias != null)
       | select($model == $alias or ($model | startswith("claude-\($alias)-"))) | $t] as $matches
    | if ($matches | length) == 1 then $matches[0] else null end
  end;

def above_tier($tier; $aliases):
  if type != "string" or (tier_order | index($tier)) == null then null
  else sub("@fast$"; "") | model_tier($aliases) as $actual
    | if test("^[A-Za-z0-9._-]{1,128}\\z") and (tier_order | index($actual) > index($tier))
      then . else null end
  end;
