# What review-merge, review-report and review-analysis must read the same way.

# Two findings with the same key are the same point.
def finding_key: [(.file // ""), ((.line // 0) | tostring), (.title | ascii_downcase | gsub("\\s+"; " ") | ltrimstr(" ") | rtrimstr(" "))];

# Who a run {agent, model, file} is in raised_by: agent@model, the agent alone without a model. A run of the panel twice
# on the same model (file tag opus-2) is told apart by its tag; claude-opus-5.6 is the plain tag of "Claude Opus 5.6"
# (review-panel --host). $panel: the expected runs, file names without folder.
def raiser($panel):
  .file as $f | ([$panel[] | select(.file == $f)][0]) as $e | ([$f | capture("@(?<t>.+)\\.json$")][0].t) as $t
  | if $e != null and $e.agent == .agent and $t != null and $t != $e.model
        and $t != ($e.model // "" | ascii_downcase | gsub("[^a-z0-9._-]+"; "-")) then "\(.agent)@\($t)"
    elif .model == null then .agent else "\(.agent)@\(.model)" end;

# The agent id behind an agent type of usage.json.
def agent_id: sub("^adorno:"; "")
  | if . == "adorno" then "agent:adorno"
    else ((capture("^adorno-agent-(?<t>[a-z]+)-(?<s>.+)$") | "agent:\(.t):\(.s)") // .) end;
