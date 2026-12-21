# A tier can point to a native ID or an alias. Shared aliases cannot identify a tier.
def above_tier($tier; $aliases):
  ["fast", "balanced", "deep", "frontier"] as $order
  | if type != "string" or ($order | index($tier)) == null then null
    else sub("@fast$"; "") as $model
    | [$order[] as $t | $aliases[$t] as $alias | select($alias != null)
       | select($model == $alias or ($model | startswith("claude-\($alias)-"))) | $t] as $matches
    | if ($model | test("^[A-Za-z0-9._-]{1,128}\\z")) and ($matches | length) == 1
         and ($order | index($matches[0]) > index($tier)) then $model else null end
    end;
