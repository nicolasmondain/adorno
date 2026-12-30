# Which model and effort an agent or a workflow gets on a host that takes them per delegation (n8n Werk).
# Shared by agent-model and review-panel. $reg: the registry; $conf: the repo's resolved settings (repo_conf).

def tier_names: ["fast", "balanced", "deep", "frontier"];

# tier -> model name: models.tiers.<host> of the personal layer over the registry's (adapters/targets.yaml › hosts)
def host_tiers($reg; $conf; $host): ($reg.tiers[$host] // {}) + ($conf.models.tiers[$host] // {});

# false for a host nobody maps (a typo); a registry older than `efforts` cannot tell, so it passes
def host_known($reg; $conf; $host):
  $reg.efforts == null or ([$reg.tiers, $reg.efforts, $conf.models.tiers, $conf.models.efforts] | any(.[]; . != null and has($host)));

# {spec, routed}: a tier, `inherit` or a native model id; null when nothing declares the id. An agent sent to an
# external route runs on the route's host tier, as in bin/kit install, and never climbs.
def model_spec($reg; $conf; $id):
  $conf.models[if $id | startswith("workflow:") then "workflows" else "agents" end][$id] as $s
  | $reg.declared_models[$id] as $declared
  | if ($s | type) == "string" then {spec: $s, routed: false}
    elif ($s | type) == "object" and $s.route != null and $conf.models.external != false
    then {spec: ($conf.models.routes[$s.route].host_tier // "fast"), routed: true}
    elif ($s | type) == "object" then {spec: ($s.model // $s.tier // $declared), routed: false}
    else {spec: $declared, routed: false} end;

# the effort the item declares, else the host's default: without one, a subagent inherits the thread's
def host_effort($reg; $conf; $id; $host):
  $reg.declared_efforts[$id] // $conf.models.efforts[$host] // $reg.efforts[$host];

# {agent, tier, model, effort}: tier null for a native model id, model null for `inherit` or a tier without a model.
# Round $round of $cap: the last one climbs a tier, the ones between go again at effort high (docs/models.md, rule 6).
def host_model($reg; $conf; $id; $host; $round; $cap):
  model_spec($reg; $conf; $id) as $m
  | (tier_names | index([$m.spec])) as $i
  | ($round > 1 and ($m.routed | not) and $m.spec != "inherit") as $again
  | ($again and $round == $cap and $i != null and $i < (tier_names | length) - 1) as $climb
  | (if $climb then tier_names[$i + 1] else $m.spec end) as $spec
  | {agent: $id,
     tier: (if $i != null or $spec == "inherit" then $spec else null end),
     model: (if $i != null then host_tiers($reg; $conf; $host)[$spec] elif $spec == "inherit" then null else $spec end),
     effort: (if $again and ($climb | not) then "high" else host_effort($reg; $conf; $id; $host) end)};
