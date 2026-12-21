# At a fixed pair count, keep the most unchanged texts, then minimize total movement.
def prefer($next):
  if . == null or [$next.kept, -$next.distance] > [.kept, -.distance] then $next else . end;

# Find the best way to add one pair. Reassigning an occupied submission frees its previous
# draft. Keep only the best path to each freed draft, with at most one hop per existing pair.
def augment($edges):
  . as $current
  | [.pairs[] | select(.) | .i] as $used
  | (reduce $used[] as $i ([]; .[$i] = true)) as $taken
  | reduce range(0; ($used | length) + 1) as $_ ({paths:[], best:null};
      reduce $edges[] as $e (.;
        (if $taken[$e.i] then .paths[$e.i] else $current end) as $from
        | $current.pairs[$e.j] as $old
        | if $from == null or $from.pairs[$e.j] != $old then . else
            ($from | .pairs[$e.j] = $e
              | .kept += ($e.keep - ($old.keep // 0))
              | .distance += ($e.distance - ($old.distance // 0))) as $next
            | if $old then .paths[$old.i] |= prefer($next) else .best |= prefer($next) end
          end))
  | .best;

.review.url as $url | (($draft[0].comments // [])[:$count]) as $before | .comments as $after
| if $count != null and $count > ($before | length) then error("missing draft comments") else . end
| [ $before|to_entries[] as $d | $after|to_entries[] as $s
    | select($d.value.path == $s.value.path)
    | ($d.value.line - $s.value.line) as $delta | select($delta >= -3 and $delta <= 3)
    | {i:$d.key,j:$s.key,keep:(if $d.value.body == $s.value.body then 1 else 0 end),
       distance:(if $delta < 0 then -$delta else $delta end)} ] as $edges
| reduce range(0; [($before | length), ($after | length)] | min) as $_ ({pairs:[],kept:0,distance:0};
    if .done then . else augment($edges) as $next
    | if $next == null or $next.kept < .kept then .done = true else $next end end)
| (.pairs | map(select(.)) | sort_by($before[.i].line)) as $matches
| {kept:[$matches[] | select(.keep == 1) | $after[.j]],
   reworded:[$matches[] | select(.keep == 0) | $after[.j] + {before:$before[.i].body,after:$after[.j].body}],
   dropped:[$before|to_entries[] as $d | select(all($matches[]; .i != $d.key)) | $d.value + {url:$url,ordinal:$d.key}],
   added:[$after|to_entries[] as $s | select(all($matches[]; .j != $s.key)) | $s.value]}
