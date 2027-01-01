"""Validation of the items and of the registry (areas, watches, models, Notion, after_pr)."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

from kitlib import ctx
from kitlib.paths import (ACTIONS, CLAUDE_RULES, EFFORTS, LEGACY_LOCAL, LEVELS, LOCAL_SRC, NAME_RE, PONYTAIL_LEVELS, QA_DEPTHS,
                          PRICE_KEYS, ROOT, SECRET_ENV_RE, SRC, TIERS, VENDOR)
from kitlib.util import as_list, die, license_files, load_yaml, rel, warn
from kitlib.registry import local_conf, local_on, registry
from kitlib.model import Config, Item


def validate(cfg: Config, items: dict[str, dict[str, Item]]) -> list[str]:
    errors: list[str] = []
    owner: dict[str, str] = {}
    for kind, group in items.items():
        for name, it in sorted(group.items()):
            where = rel(it.path)
            if not NAME_RE.match(name) or len(name) > 64:
                errors.append(f"{where}: invalid name '{name}' (lowercase letters, digits, hyphens; max 64)")
            if name != it.expected:
                errors.append(f"{where}: name '{name}' must match '{it.expected}'")
            desc = it.meta.get("description")
            if not isinstance(desc, str) or not desc.strip():
                errors.append(f"{where}: missing description (it is what makes agents pick it)")
            elif len(desc) > 1024:
                errors.append(f"{where}: description longer than 1024 characters")
            if not it.body.strip():
                errors.append(f"{where}: empty body")
            if name in owner and owner[name] != kind:
                errors.append(f"{where}: '{name}' is also a {owner[name]} name; agents and workflows "
                              f"become skills on some targets, so names must be unique across kinds")
            owner.setdefault(name, kind)

            if kind == "agent":
                for tool in as_list(it.meta.get("tools")) or []:
                    if tool not in cfg.caps and tool not in cfg.tool_reverse:
                        warn(f"{where}: tool '{tool}' is not a known capability; passed through as-is")
                model = it.meta.get("model")
                if model is not None and model not in cfg.tiers:
                    errors.append(f"{where}: model '{model}' must be one of {cfg.tiers} "
                                  f"(put native model names under targets.<tool>.model)")
                entry = it.meta.get("entry")
                if entry is not None and not (isinstance(entry, list) and all(isinstance(x, str) for x in entry)):
                    errors.append(f"{where}: entry must be a list of workflow ids")
                for wf in entry if isinstance(entry, list) else []:
                    target = next((w for w in items["workflow"].values() if w.id == wf), None)
                    if target is None:
                        errors.append(f"{where}: entry names unknown workflow '{wf}'")
                    elif it.id not in ((target.meta.get("uses") or {}).get("agents") or []):
                        errors.append(f"{where}: entry '{wf}' does not list {it.id} in its uses.agents")
            effort = it.meta.get("effort")
            if kind != "skill" and effort is not None and effort not in EFFORTS:
                errors.append(f"{where}: effort '{effort}' must be one of {list(EFFORTS)}")
            if kind == "workflow":
                if it.meta.get("model") is not None and it.meta["model"] not in cfg.tiers:
                    errors.append(f"{where}: model '{it.meta['model']}' must be one of {cfg.tiers}")
                uses = it.meta.get("uses") or {}
                for key in ("skills", "agents", "workflows"):
                    known = {i.id for i in items[key[:-1]].values()} | set(items[key[:-1]])
                    for ref in uses.get(key) or []:
                        if ref not in known:
                            errors.append(f"{where}: uses unknown {key[:-1]} '{ref}'")
    for tgt in cfg.default_targets:
        cfg.target(tgt)

    delegable = {i.id for i in items["agent"].values() if i.meta.get("delegable")}
    reg = registry()
    agent_ids = {i.id for i in items["agent"].values()} | set(items["agent"])
    errors += validate_registry(reg, agent_ids, delegable,
                                {i.name for i in items["skill"].values()} | set(items["skill"]),
                                {w.id for w in items["workflow"].values()})
    errors += validate_roles(reg, items, agent_ids)
    errors += import_licenses(cfg)
    if not local_on():   # the public registry must leave no agent unreachable
        for orphan in orphan_agents(reg, items):
            errors.append(f"orphan agent '{orphan}': no area role, fallback or entry names it")
        errors += orphan_skills(cfg, items)
    return errors


# agent roles of an area, and the agent families each may come from (single place)
ROLE_FAMILIES = {"build": ("feat", "test", "docs", "chore"), "fix": ("fix", "test", "refactor", "ci", "docs", "chore"),
                 "perf": ("perf",), "review": ("review",), "qa": ("test",)}
AREA_KEYS = {"paths", "content", "content_paths", *ROLE_FAMILIES, "skills", "sub", "e2e"}
# a repo's own skill in an area list: checked on shape only, the kit has no checkout of the repo
REPO_SKILL_RE = re.compile(r"/[A-Za-z0-9_-]+(?::[A-Za-z0-9_-]+)?")
# the families a fallback may come from: a nit is a fix, a missing test a test, a perf point a perf agent, or a fixer
# with the perf skill (the neutral default: perf agents are stack-specific), a QA pass a test agent
FALLBACK_FAMILIES = {"nit": ROLE_FAMILIES["fix"], "test": ("test",), "perf": ROLE_FAMILIES["perf"] + ("fix",),
                     "qa": ROLE_FAMILIES["qa"]}
AREA_REVIEWERS_MSG = ("`area_reviewers` is replaced by `areas.<area>.review`: run the adorno-setup skill (mode repo) "
                      "to migrate; `bin/kit migrate areas` prints the conversion")
# agents merged into another one: old id -> the id that took over its checks (`bin/kit migrate agents`)
AGENT_RENAMES = {"agent:review:perf": "agent:review:front", "agent:review:perf-back": "agent:review:back"}


def unknown_agent(name: str) -> str:
    if name in AGENT_RENAMES:
        return (f"names unknown agent '{name}' (merged into '{AGENT_RENAMES[name]}': "
                f"`bin/kit migrate agents` prints the conversion)")
    return f"names unknown agent '{name}'"


def area_refs(conf: dict) -> list[tuple[str, str]]:
    """(path, agent ref) of every role of `areas` and `fallbacks`; a leading `-` (removal) is stripped."""
    refs: list[tuple[str, str]] = []

    def one(path: str, value) -> None:
        for v in value if isinstance(value, list) else [value]:
            if isinstance(v, str):
                refs.append((path, v[1:] if v.startswith("-") else v))

    def area(path: str, a: dict) -> None:
        for role in ROLE_FAMILIES:
            one(f"{path}.{role}", a.get(role))
        for name, sub in (a.get("sub") or {}).items():
            if isinstance(sub, dict):
                area(f"{path}.sub.{name}", sub)

    for name, a in (conf.get("areas") or {}).items():
        if isinstance(a, dict):
            area(f"areas.{name}", a)
    for key, v in (conf.get("fallbacks") or {}).items():
        one(f"fallbacks.{key}", v.get("agent") if isinstance(v, dict) else v)
    return refs


def validate_roles(reg: dict, items: dict, known: set) -> list[str]:
    """`roles:` of a dispatcher workflow: known roles, and `uses.agents` covers every agent the areas give them."""
    errors: list[str] = []
    scopes = [reg.get("defaults") or {}, *(c or {} for c in (reg.get("presets") or {}).values()),
              *(c or {} for c in (reg.get("workspaces") or {}).values()), *(c or {} for c in (reg.get("repos") or {}).values())]
    # an unknown agent is validate_areas' error, with its migration hint
    refs = [(path, ref) for conf in scopes if isinstance(conf, dict) for path, ref in area_refs(conf) if ref in known]
    for it in sorted(items["workflow"].values(), key=lambda w: w.id):
        roles = it.meta.get("roles")
        if roles is None:
            continue
        where = rel(it.path)
        if not (isinstance(roles, list) and all(isinstance(r, str) for r in roles)):
            errors.append(f"{where}: roles must be a list of roles")
            continue
        for r in roles:
            if r not in ROLE_FAMILIES:
                errors.append(f"{where}: roles: unknown role '{r}' (known: {', '.join(ROLE_FAMILIES)})")
        used = set((it.meta.get("uses") or {}).get("agents") or [])
        for r in (r for r in roles if r in ROLE_FAMILIES):
            wanted = {ref for path, ref in refs if path.endswith(f".{r}")}
            if r in ("fix", "perf"):
                wanted |= {ref for path, ref in refs if path.startswith("fallbacks.")}
            for ref in sorted(wanted - used):
                errors.append(f"{it.id} dispatches role '{r}' but uses.agents lacks '{ref}' ({where})")
    return errors


def orphan_agents(reg: dict, items: dict) -> list[str]:
    """Agents no public area role, fallback or stack preset names, and without an `entry`."""
    public = load_yaml(ROOT / "repos.yaml").get("presets") or {}
    scopes = [reg.get("defaults") or {}, *(c or {} for c in public.values())]
    reached = {ref for conf in scopes if isinstance(conf, dict) for _, ref in area_refs(conf)}
    return sorted(i.id for i in items["agent"].values() if i.id not in reached and not i.meta.get("entry"))


def cites(name: str, text: str) -> bool:
    """`text` names the skill `name` exactly (not as part of a longer name)."""
    return bool(re.search(rf"(?<![\w-]){re.escape(name)}(?![\w-])", text))


def citing_texts(local: list[Item]) -> list[tuple[str, str]]:
    """What can cite an imported skill, as (label, text): our items (frontmatter and body), the instructions and
    repos.yaml."""
    texts = [(i.id, json.dumps(i.meta, default=str) + i.body) for i in local]
    texts += [(rel(p), p.read_text(encoding="utf-8")) for p in sorted((SRC / "instructions").glob("*.md"))]
    if (ROOT / "repos.yaml").exists():
        texts.append(("repos.yaml", (ROOT / "repos.yaml").read_text(encoding="utf-8")))
    return texts


def import_licenses(cfg: Config) -> list[str]:
    """The plugin redistributes every import: each must declare its license and carry its text, at the root of
    vendor/<import>/ or inside its skills (the build ships both, see build.license_tree)."""
    errors: list[str] = []
    for imp in cfg.manifest.get("imports") or []:
        name = imp.get("name")
        if not imp.get("license"):
            errors.append(f"kit.yaml: import {name}: missing `license` (its SPDX id, e.g. MIT or Apache-2.0)")
        folder = VENDOR / str(name)
        if not license_files(folder) and not any(
                license_files(d) for d in (folder / "skills").glob("*")):
            errors.append(f"vendor/{name}: no LICENSE, COPYING or NOTICE file, at its root or in its skills")
    return errors


def orphan_skills(cfg: Config, items: dict) -> list[str]:
    """An imported skill ships everywhere and its description can trigger it alone: one that no item of ours,
    instruction or repos.yaml names must be listed in its import's `uncited` (called by hand)."""
    local = [i for g in items.values() for i in g.values() if i.origin == "local"]
    corpus = "\n".join(text for _, text in citing_texts(local))
    errors: list[str] = []
    for imp in cfg.manifest.get("imports") or []:
        uncited = imp.get("uncited") or []
        if not isinstance(uncited, list):
            errors.append(f"kit.yaml: import {imp.get('name')}: uncited must be a list of skill names")
            continue
        mine = {i.name for i in items["skill"].values() if i.origin == imp.get("name")}
        errors += [f"kit.yaml: import {imp.get('name')}: uncited '{n}' is not one of its skills"
                   for n in uncited if n not in mine]
        errors += [f"orphan skill '{n}' (import {imp.get('name')}): no item cites it; cite it or list it in uncited"
                   for n in sorted(mine - set(uncited)) if not cites(n, corpus)]
    return errors


def validate_areas(conf: dict, where: str, scope: str, agent_ids: set, skill_names: set) -> list[str]:
    """`areas` and `fallbacks`: known keys, agents and skills that exist, one family set per role."""
    errors: list[str] = []
    if "area_reviewers" in conf:
        errors.append(f"{where}: {scope}: {AREA_REVIEWERS_MSG}")

    def regex(path: str, rx) -> None:
        if not isinstance(rx, str):
            errors.append(f"{where}: {path} must be a regex string")
        else:  # the engine pr-areas runs: awk, POSIX ERE
            res = subprocess.run(["awk", 'BEGIN { if ("" ~ ENVIRON["AREA_RE"]) {} }'],
                                 env={**os.environ, "AREA_RE": rx}, capture_output=True, text=True)
            if res.returncode != 0:
                errors.append(f"{where}: {path} is an invalid regex (not a valid awk POSIX ERE): {res.stderr.strip()[:200]}")

    def agent(path: str, ref, families: tuple | None) -> None:
        if not isinstance(ref, str):
            errors.append(f"{where}: {path} must name an agent")
            return
        name = ref[1:] if ref.startswith("-") else ref
        if name not in agent_ids:
            errors.append(f"{where}: {path} {unknown_agent(name)}")
        elif families and name.split(":")[1:2] and name.split(":")[1] not in families:
            errors.append(f"{where}: {path}: '{name}' is not a {'/'.join(families)} agent")

    def skills(path: str, value) -> None:
        if not isinstance(value, list):
            errors.append(f"{where}: {path} must be a list of skills")
            return
        for sk in value:
            name = sk[1:] if isinstance(sk, str) and sk.startswith("-") else sk
            if isinstance(name, str) and name.startswith("/"):
                if not REPO_SKILL_RE.fullmatch(name):
                    errors.append(f"{where}: {path} names an invalid repo skill '{name}' "
                                  "(a / then letters, digits, '_', '-', at most one ':' between two names, "
                                  "like /acme-design or /acme-plugin:acme-review)")
            elif name not in skill_names:
                errors.append(f"{where}: {path} names unknown skill '{name}'")

    def role(path: str, a: dict, role: str) -> None:
        value = a.get(role)
        if value is None:
            return
        if role == "skills":
            skills(path, value)
        elif role == "review":
            if not isinstance(value, list):
                errors.append(f"{where}: {path} must be a list of agents")
            for ref in value if isinstance(value, list) else []:
                agent(path, ref, ROLE_FAMILIES[role])
        else:
            agent(path, value, ROLE_FAMILIES[role])

    def area(path: str, a, keys: set) -> None:
        if not isinstance(a, dict):
            errors.append(f"{where}: {path} must be a mapping")
            return
        for key in a:
            if key not in keys:
                errors.append(f"{where}: {path}.{key}: unknown key (known: {', '.join(sorted(keys))})")
        for area_key in ("paths", "content_paths"):
            globs = a.get(area_key)
            if globs is not None and not (isinstance(globs, list) and all(isinstance(glob, str) for glob in globs)):
                errors.append(f"{where}: {path}.{area_key} must be a list of strings")
        if a.get("content") is not None:
            regex(f"{path}.content", a["content"])
        if a.get("e2e") is not None and not isinstance(a["e2e"], str):
            errors.append(f"{where}: {path}.e2e must be a string")
        for r in (*ROLE_FAMILIES, "skills"):
            if r in keys:
                role(f"{path}.{r}", a, r)

    areas = conf.get("areas")
    if areas is not None and not isinstance(areas, dict):
        errors.append(f"{where}: {scope}.areas must be a mapping")
        areas = {}
    for name, a in (areas or {}).items():
        p = f"{scope}.areas.{name}"
        if name == "always":
            area(p, a, {"review", "skills"})
            continue
        area(p, a, AREA_KEYS)
        if isinstance(a, dict) and a.get("sub") is not None:
            if not isinstance(a["sub"], dict):
                errors.append(f"{where}: {p}.sub must be a mapping")
                continue
            for sname, sub in a["sub"].items():
                area(f"{p}.sub.{sname}", sub, AREA_KEYS - {"sub"})
    fb = conf.get("fallbacks")
    if fb is not None and not isinstance(fb, dict):
        errors.append(f"{where}: {scope}.fallbacks must be a mapping")
        fb = {}
    for key, v in (fb or {}).items():
        p = f"{scope}.fallbacks.{key}"
        if key not in FALLBACK_FAMILIES:
            errors.append(f"{where}: {p}: unknown key (known: {', '.join(FALLBACK_FAMILIES)})")
        elif key == "perf" and isinstance(v, dict):
            for k in v:
                if k not in ("agent", "skills"):
                    errors.append(f"{where}: {p}.{k}: unknown key (known: agent, skills)")
            agent(f"{p}.agent", v.get("agent"), FALLBACK_FAMILIES[key])
            if v.get("skills") is not None:
                skills(f"{p}.skills", v["skills"])
        else:
            agent(p, v, FALLBACK_FAMILIES[key])
    return errors


WATCH_NOTIFY = ("dm", "draft", "none")
SINCE_RE = re.compile(r"^(\d+[mhd]|\d{4}-\d{2}-\d{2}(T[\d:]+Z?)?)$")
SLACK_CHANNEL_RE = re.compile(r"^[CG][A-Z0-9]{2,}$")
SLACK_USER_RE = re.compile(r"^[UW][A-Z0-9]+$")
# adorno-slack builds a permalink by appending /archives/<channel id>/p<ts> to it: a path or a query would break it
SLACK_WORKSPACE_RE = re.compile(r"^https://[^/\s?#]+$")


def validate_journal(reg: dict, where: str) -> list[str]:
    """`journal` of the personal layer: what the run journal keeps (adorno-journal/scripts/journal.py › DEFAULTS)."""
    conf = reg.get("journal")
    if conf is None:
        return []
    if not isinstance(conf, dict):
        return [f"{where}: journal must be a mapping"]
    errors = [f"{where}: journal.{k}: unknown setting (known: reasoning, retention_days, max_mb)"
              for k in conf if k not in ("reasoning", "retention_days", "max_mb")]
    if "reasoning" in conf and not isinstance(conf["reasoning"], bool):
        errors.append(f"{where}: journal.reasoning must be true or false")
    for k in ("retention_days", "max_mb"):
        if k in conf and not (isinstance(conf[k], int) and not isinstance(conf[k], bool) and conf[k] > 0):
            errors.append(f"{where}: journal.{k} must be a positive integer")
    return errors


def validate_watches(reg: dict, where: str, agent_ids: set) -> list[str]:
    """`slack` and `notion` sections of the personal layer (workflow:slack:*, workflow:notion:*)."""
    errors: list[str] = []

    def common(scope: str, conf: dict) -> None:
        if conf.get("since") is not None and not SINCE_RE.match(str(conf["since"])):
            errors.append(f"{where}: {scope}.since must look like 90m, 24h, 7d or 2026-11-01")
        if conf.get("max_messages") is not None and not (isinstance(conf["max_messages"], int)
                                                         and conf["max_messages"] > 0):
            errors.append(f"{where}: {scope}.max_messages must be a positive integer")
        if conf.get("notify") is not None and conf["notify"] not in WATCH_NOTIFY:
            errors.append(f"{where}: {scope}.notify must be one of {', '.join(WATCH_NOTIFY)}")
        lvl = (conf.get("action") or {}).get("level", conf.get("level"))
        if lvl is not None and lvl not in LEVELS:
            errors.append(f"{where}: {scope} level must be one of {', '.join(LEVELS)}")

    def trusted(scope: str, ids) -> None:
        if ids is not None and not (isinstance(ids, list) and all(isinstance(i, str) and i for i in ids)):
            errors.append(f"{where}: {scope}.trusted_authors must be a list of non-empty strings")

    slack = reg.get("slack") or {}
    if slack:
        common("slack", slack)
        posts = slack.get("post_channels")
        # the guard compares the connector's channel_id: a #name would never match, so it is refused here
        if posts is not None and not (isinstance(posts, list)
                                      and all(isinstance(c, str) and SLACK_CHANNEL_RE.match(c) for c in posts)):
            errors.append(f"{where}: slack.post_channels must be a list of channel ids (C… or G…), not names")
        dm_allow = slack.get("dm_allow")
        if dm_allow is not None and not (isinstance(dm_allow, list)
                                         and all(isinstance(i, str) and SLACK_USER_RE.match(i) for i in dm_allow)):
            errors.append(f"{where}: slack.dm_allow must be a list of Slack user ids (U… or W…), not channels")
        workspace = slack.get("workspace")
        if workspace is not None and not (isinstance(workspace, str) and SLACK_WORKSPACE_RE.match(workspace)):
            errors.append(f"{where}: slack.workspace must be https://<host> without a path (the base of a message permalink)")
        for name, w in (slack.get("watches") or {}).items():
            scope = f"slack.watches.{name}"
            if not isinstance(w, dict):
                errors.append(f"{where}: {scope} must be a mapping")
                continue
            common(scope, w)
            if not w.get("channels"):
                errors.append(f"{where}: {scope} needs `channels`")
            if not (w.get("includes") or w.get("regex")):
                errors.append(f"{where}: {scope} needs `includes` (words) or `regex`")
            if w.get("regex"):
                # the scripts match with jq (Oniguruma): validate with the same engine when it is here
                if shutil.which("jq"):
                    res = subprocess.run(["jq", "-n", "--arg", "r", str(w["regex"]), '"" | test($r)'],
                                         capture_output=True, text=True)
                    if res.returncode != 0:
                        errors.append(f"{where}: {scope}.regex is invalid: {res.stderr.strip()[:200]}")
                else:
                    try:
                        re.compile(str(w["regex"]))
                    except re.error as e:
                        errors.append(f"{where}: {scope}.regex is invalid: {e}")
            action = w.get("action") or {}
            if action.get("agent") and action["agent"] not in agent_ids:
                errors.append(f"{where}: {scope}.action.agent {unknown_agent(action['agent'])}")
            if action and not (action.get("agent") or action.get("workflow") or action.get("prompt")):
                errors.append(f"{where}: {scope}.action needs `agent`, `workflow` or `prompt`")
            trusted(f"{scope}.action", action.get("trusted_authors"))
        if slack.get("mentions") is not None:
            common("slack.mentions", slack["mentions"] or {})
    notion = reg.get("notion") or {}
    if notion.get("assigned") is not None:
        a = notion["assigned"] or {}
        common("notion.assigned", a)
        if a.get("mode") is not None and a["mode"] not in ("report", "run"):
            errors.append(f"{where}: notion.assigned.mode must be report or run")
        trusted("notion.assigned", a.get("trusted_authors"))
        for db, target in (a.get("agents") or {}).items():
            if isinstance(target, str) and target.startswith("agent:") and target not in agent_ids:
                errors.append(f"{where}: notion.assigned.agents.{db} {unknown_agent(target)}")
    return errors




# shared by models.routes and models.runners: an endpoint, and the variable holding its key
BASE_URL_RE = re.compile(r"^(https://[A-Za-z0-9.-]+|http://(localhost|127\.0\.0\.1))(:\d{1,5})?(/[^@\s]*)?$")
MODEL_KEY_ENV_RE = re.compile(r"^[A-Z][A-Z0-9_]*_(API_KEY|LLM_KEY)$")
RUNNER_NAME_RE = re.compile(r"^[a-z][a-z0-9-]*$")  # a provider name has the same shape
RUNNER_CLIS = ("claude", "codex")
RUNNER_KEYS = ("cli", "model", "base_url", "token_env", "provider")
# the official hosts of the providers `models.memory_providers` names: a runner calling one is that provider
OFFICIAL_PROVIDERS = {"api.anthropic.com": "anthropic", "api.openai.com": "openai", "api.deepseek.com": "deepseek"}


def validate_runners(runners, where: str) -> list[str]:
    """`models.runners`: a headless CLI (claude, codex) and its model, named to be put in a review panel."""
    if not isinstance(runners, dict):
        return [f"{where} must be a mapping of runner names to {{cli, model}}"]
    errors: list[str] = []
    for name, r in runners.items():
        at = f"{where}.{name}"
        if not isinstance(name, str) or not RUNNER_NAME_RE.match(name):
            errors.append(f"{at}: a runner name is lowercase letters, digits and dashes, starting with a letter")
        elif name in TIERS:
            errors.append(f"{at}: '{name}' is a tier, give the runner another name")
        if not isinstance(r, dict):
            errors.append(f"{at} must be a mapping of {', '.join(RUNNER_KEYS)}")
            continue
        for k in r.keys() - set(RUNNER_KEYS):
            if SECRET_ENV_RE.search(str(k)):
                errors.append(f"{at}.{k}: never put a key here; use `token_env` (a variable name)")
            else:
                errors.append(f"{at}: unknown key '{k}' (known: {', '.join(RUNNER_KEYS)})")
        if r.get("cli") not in RUNNER_CLIS:
            errors.append(f"{at}.cli must be one of {', '.join(RUNNER_CLIS)}")
        if not isinstance(r.get("model"), str) or not r["model"]:
            errors.append(f"{at} needs `model`")
        if r.get("cli") == "codex":
            errors += [f"{at}.{k}: only a claude runner takes it" for k in ("base_url", "token_env", "provider") if k in r]
        if "base_url" in r and not BASE_URL_RE.match(str(r["base_url"])):
            errors.append(f"{at}.base_url must be https://host[/path] (plain http for localhost only)")
        if "token_env" in r and not MODEL_KEY_ENV_RE.match(str(r["token_env"])):
            errors.append(f"{at}.token_env must name a model key variable (…_API_KEY or …_LLM_KEY)")
        if "provider" in r and not (isinstance(r["provider"], str) and RUNNER_NAME_RE.match(r["provider"])):
            errors.append(f"{at}.provider must be a lowercase provider name")
        # `provider:` is a declaration: one that contradicts the official host it calls is a lie
        host = re.sub(r"^https?://([^/:]+).*$", r"\1", str(r.get("base_url") or "")).lower()
        if host in OFFICIAL_PROVIDERS and r.get("provider") and r["provider"] != OFFICIAL_PROVIDERS[host]:
            errors.append(f"{at}.provider: '{r['provider']}' contradicts base_url {host} ({OFFICIAL_PROVIDERS[host]})")
        # alone, base_url lets the CLI fall back on the owner's own login on that host; token_env alone sends a key
        # meant for another host to Anthropic's
        if r.get("cli") == "claude" and ("base_url" in r) != ("token_env" in r):
            missing = "token_env" if "base_url" in r else "base_url"
            errors.append(f"{at}: `base_url` and `token_env` go together, `{missing}` is missing")
    return errors


def validate_models(m, where: str, agent_ids: set, delegable: set) -> list[str]:
    """`models`: tiers per target, per-agent / per-workflow choice, external routes, Claude Code env."""
    if m is None:
        return []
    if not isinstance(m, dict):
        return [f"{where} must be a mapping"]
    errors: list[str] = []
    for target, tiers in (m.get("tiers") or {}).items():
        for tier in (tiers or {}):
            if tier not in TIERS:
                errors.append(f"{where}.tiers.{target}.{tier}: tiers are {', '.join(TIERS)}")
    routes = m.get("routes") or {}
    for name, r in routes.items():
        if not isinstance(r, dict) or not r.get("base_url") or not r.get("model"):
            errors.append(f"{where}.routes.{name} needs `base_url` and `model`")
        elif not BASE_URL_RE.match(str(r["base_url"])):
            errors.append(f"{where}.routes.{name}.base_url must be https://host[/path] (plain http for localhost only)")
        elif r.get("api_key_env") and not MODEL_KEY_ENV_RE.match(str(r["api_key_env"])):
            errors.append(f"{where}.routes.{name}.api_key_env must name a model key variable (…_API_KEY or …_LLM_KEY)")
        if isinstance(r, dict) and r.get("api_key"):
            errors.append(f"{where}.routes.{name}: never put a key here; use `api_key_env` (a variable name)")
    for key in ("agents", "workflows"):
        for ref, spec in (m.get(key) or {}).items():
            if key == "agents" and ref not in agent_ids:
                errors.append(f"{where}.agents {unknown_agent(ref)}")
            if isinstance(spec, dict):
                if spec.get("route") and key == "workflows":
                    errors.append(f"{where}.workflows.{ref}: only agents can be sent to a route")
                if spec.get("route") and key == "agents" and ref not in delegable:
                    errors.append(f"{where}.agents.{ref}: not `delegable` (it needs tools while it thinks), "
                                  f"it cannot go to a route")
                if spec.get("route") and spec["route"] not in routes:
                    # the route may come from another scope: checked again at install
                    warn(f"{where}.{key}.{ref}: route '{spec['route']}' is not defined in this scope")
            elif not isinstance(spec, str):
                errors.append(f"{where}.{key}.{ref} must be a tier, a model id or {{route: …}}")
    if m.get("runners") is not None:
        errors += validate_runners(m["runners"], f"{where}.runners")
    mp = m.get("memory_providers")
    if mp is not None and not (isinstance(mp, list) and all(isinstance(p, str) and RUNNER_NAME_RE.match(p) for p in mp)):
        errors.append(f"{where}.memory_providers must be a list of lowercase provider names (like anthropic)")
    for k in (m.get("claude_env") or {}):
        if SECRET_ENV_RE.search(str(k)):
            errors.append(f"{where}.claude_env.{k}: secrets stay in your shell profile, never in this file")
        if k == "CLAUDE_CODE_SUBAGENT_MODEL":
            errors.append(f"{where}.claude_env.{k} would override every agent's model; set tiers instead")
    return errors


NOTION_STEPS = ("start", "pr_opened")  # the steps adorno-github/scripts/notion-step knows


def validate_notion_spec(spec, where: str) -> list[str]:
    """`notion_spec`: per workflow step, the properties set on the Notion page used as the spec."""
    if spec is None:
        return []
    if not isinstance(spec, dict):
        return [f"{where} must be a mapping of steps ({', '.join(NOTION_STEPS)})"]
    errors: list[str] = []
    for step, props in spec.items():
        if step not in NOTION_STEPS:
            errors.append(f"{where}: unknown step '{step}' (known: {', '.join(NOTION_STEPS)})")
            continue
        if props is None:
            continue
        if not isinstance(props, dict):
            errors.append(f"{where}.{step} must map property names to values")
            continue
        for name, value in props.items():
            if value is not None and not isinstance(value, (str, int, float, bool)):
                errors.append(f"{where}.{step}.{name} must be a string, a number, a boolean or null")
            elif isinstance(value, str) and set(re.findall(r"\{\{(.*?)\}\}", value)) - {"today", "pr_url"}:
                errors.append(f"{where}.{step}.{name}: unknown placeholder (known: {{{{today}}}}, {{{{pr_url}}}})")
            elif step != "pr_opened" and isinstance(value, str) and "{{pr_url}}" in value:
                errors.append(f"{where}.{step}.{name}: {{{{pr_url}}}} only exists once the PR is open (pr_opened)")
    return errors


AFTER_PR_NEEDS = ("notion",)  # what an after_pr entry can require of the run


def validate_after_pr(entries, where: str, workflow_ids: set) -> list[str]:
    """`after_pr`: repo skills run once the PR exists, each for the workflows that trigger it."""
    if entries is None:
        return []
    if not isinstance(entries, list):
        return [f"{where} must be a list of {{skill, workflows, needs}}"]
    errors: list[str] = []
    seen: set = set()
    for i, e in enumerate(entries):
        at = f"{where}[{i}]"
        if not isinstance(e, dict):
            errors.append(f"{at} must be a mapping with skill and workflows")
            continue
        for key in e.keys() - {"skill", "workflows", "needs"}:
            errors.append(f"{at}: unknown key '{key}' (known: skill, workflows, needs)")
        if not (isinstance(e.get("skill"), str) and re.fullmatch(r"/?[A-Za-z0-9:_-]+", e["skill"])):
            errors.append(f"{at}.skill must be a skill or command name (like /acme-notion-fields)")
        elif e["skill"] in seen:
            errors.append(f"{at}.skill '{e['skill']}' is already listed: list several workflows in one entry")
        else:
            seen.add(e["skill"])
        wf = e.get("workflows")
        if not (isinstance(wf, list) and wf and all(isinstance(w, str) and re.fullmatch(r"workflow:[a-z0-9]+:[a-z0-9-]+", w) for w in wf)):
            errors.append(f"{at}.workflows must be a non-empty list of workflow ids (like workflow:issue:fix)")
        else:
            errors += [f"{at}.workflows: unknown workflow '{w}'" for w in wf if w not in workflow_ids]
        if e.get("needs") is not None and e["needs"] not in AFTER_PR_NEEDS:
            errors.append(f"{at}.needs must be one of {', '.join(AFTER_PR_NEEDS)}")
    return errors


REVIEW_KEYS = ("panel", "agents", "workflows")


def validate_review(review, where: str, agent_ids: set, workflow_ids: set,
                    runners: set, all_runners: set) -> list[str]:
    """`review`: the panel of tiers or runners each reviewer runs on, the reviewers it multiplies, per-workflow panels.

    `runners`: the runner names this scope sees; `all_runners`: those declared anywhere in the registry."""
    if review is None:
        return []
    if not isinstance(review, dict):
        return [f"{where} must be a mapping of {', '.join(REVIEW_KEYS)}"]
    tiers = [t for t in TIERS if t != "inherit"]  # a panel names one model per run: inherit means none

    def panel(p, at: str) -> list[str]:
        if p is None:
            return []
        if not isinstance(p, list):
            return [f"{at} must be a list of tiers ({', '.join(tiers)}) or runners of models.runners"]
        p = [str(t) for t in p]  # a YAML mapping in the list would not hash
        for t in p:
            if t not in tiers and t not in runners and t in all_runners:
                # the runner may come from a workspace or a preset of a preset: review-panel checks it at run time
                warn(f"{at}: runner '{t}' is not declared in a scope this one sees")
        return [f"{at}: '{t}' is not a tier (tiers are {', '.join(tiers)}) nor a runner of models.runners"
                for t in p if t not in tiers and t not in all_runners]

    errors = [f"{where}: unknown key '{k}' (known: {', '.join(REVIEW_KEYS)})" for k in review.keys() - set(REVIEW_KEYS)]
    errors += panel(review.get("panel"), f"{where}.panel")
    agents = review.get("agents")
    if agents is not None and not isinstance(agents, list):
        errors.append(f"{where}.agents must be a list of review agents (like agent:review:code)")
    for a in agents if isinstance(agents, list) else ():
        if not isinstance(a, str) or a not in agent_ids:
            errors.append(f"{where}.agents {unknown_agent(str(a))}")
        elif not a.startswith("agent:review:") or a == "agent:review:impact":
            errors.append(f"{where}.agents: '{a}' is not a review agent (agent:review:*, but impact)")
    wfs = review.get("workflows")
    if wfs is not None and not isinstance(wfs, dict):
        errors.append(f"{where}.workflows must be a mapping of workflow ids to {{panel: […]}}")
    for w, spec in wfs.items() if isinstance(wfs, dict) else ():
        at = f"{where}.workflows.{w}"
        if w not in workflow_ids:
            errors.append(f"{where}.workflows: unknown workflow '{w}'")
        elif not isinstance(spec, dict):
            errors.append(f"{at} must be a mapping with panel")
        else:
            errors += [f"{at}: unknown key '{k}' (known: panel)" for k in spec.keys() - {"panel"}]
            errors += panel(spec.get("panel"), f"{at}.panel")
    return errors


def runner_names(confs) -> set:
    """The names under models.runners of these scopes (shapes are checked by validate_runners)."""
    names: set = set()
    for c in confs:
        m = c.get("models") if isinstance(c, dict) else None
        if isinstance(m, dict) and isinstance(m.get("runners"), dict):
            names |= set(m["runners"])
    return names


PROFILE_FILES = ("owner.md", "voice.md", "engineering-types.md", "engineering-scale.md", "process.md",
                 "personality.md", "people.md")


def validate_memory(owner: dict) -> None:
    if "memory_push" in owner and not isinstance(owner["memory_push"], bool):
        die("owner.memory_push must be a boolean")
    if "memory_branch" in owner:
        branch = owner["memory_branch"]
        if (not isinstance(branch, str) or branch == "HEAD" or "@{" in branch or "\0" in branch
                or subprocess.run(["git", "check-ref-format", "--branch", branch], capture_output=True).returncode):
            die("owner.memory_branch must be a literal Git branch name other than HEAD")
    if "memory" not in owner:
        return
    root = Path(owner["memory"])
    if not root.is_dir():
        die(f"owner.memory: folder missing: {root}")
    profile = root / "profile"
    if profile.is_symlink() or not profile.is_dir():
        die(f"owner.memory: expected a real directory at {profile}")
    for name in PROFILE_FILES:
        path = profile / name
        if path.is_symlink() or (path.exists() and not path.is_file()):
            die(f"owner.memory: expected a regular file at {path}")
    summary = LOCAL_SRC / "instructions/20-owner.md"
    refs = (LOCAL_SRC / "skills" / skill / "references" for skill in ("adorno-profile", "adorno-voice"))
    if summary.is_symlink() or summary.exists() or any(
            p.is_symlink() or (p.exists() and (not p.is_dir() or any(p.iterdir()))) for p in refs):
        die("owner.memory conflicts with a profile in local/src/: remove one of the two sources")


def validate_registry(reg: dict, agent_ids: set, delegable: set, skill_names: set,
                      workflow_ids: set) -> list[str]:
    """repos.yaml and the personal layer: references, levels, permissions, shapes."""
    errors: list[str] = []
    if ctx.USE_LOCAL and LEGACY_LOCAL.exists():
        errors.append(f"{rel(LEGACY_LOCAL)} is replaced by local/adorno.yaml: move it there "
                      f"(`owner` goes top-level; see local.example/)")
    where = "local/adorno.yaml" if local_on() else "repos.yaml"
    presets = reg.get("presets") or {}
    if local_on():
        loc = local_conf()
        validate_memory(loc.get("owner", {}))
        public = set(load_yaml(ROOT / "repos.yaml").get("presets") or {})
        for name in sorted(public & set(loc.get("presets") or {})):
            errors.append(f"{where}: presets.{name} reuses the name of a public preset (repos.yaml): give yours "
                          f"another name and `use: [{name}]` in it, then add your keys")
        if "implicit" in loc:
            errors.append(f"{where}: implicit is a public setting (repos.yaml): declare your repos instead")
    imp = reg.get("implicit")
    if isinstance(imp, dict):  # fail closed: a level, and every write denied but the pending review
        if imp.get("max_level") not in LEVELS:
            errors.append(f"{where}: implicit.max_level must be one of {', '.join(LEVELS)}")
        perms = imp.get("permissions")
        deny = (perms.get("deny") or []) if isinstance(perms, dict) else []
        missing = [a for a in ACTIONS if a != "review" and a not in deny]
        if missing:
            errors.append(f"{where}: implicit.permissions.deny must list every action but review: "
                          f"missing {', '.join(missing)}")
        if "review" in deny:
            errors.append(f"{where}: implicit.permissions.deny must not list review (the pending review)")
        errors += [f"{where}: implicit.pending: unknown workflow '{w}'"
                   for w in imp.get("pending") or [] if w not in workflow_ids]
    scopes = [("defaults", reg.get("defaults") or {})] + ([("implicit", imp)] if imp is not None else [])
    scopes += [(f"presets.{n}", c or {}) for n, c in presets.items()]
    scopes += [(f"workspaces.{n}", c or {}) for n, c in (reg.get("workspaces") or {}).items()]
    scopes += [(f"repos.{r}", c or {}) for r, c in (reg.get("repos") or {}).items()]
    all_runners = runner_names(c for _, c in scopes)
    for scope, conf in scopes:
        if not isinstance(conf, dict):
            errors.append(f"{where}: {scope} must be a mapping")
            continue
        errors += validate_areas(conf, where, scope, agent_ids, skill_names)
        for ref in conf.get("use") or []:
            if ref not in presets:
                errors.append(f"{where}: {scope}.use names unknown preset '{ref}'")
        if conf.get("max_level") is not None and conf["max_level"] not in LEVELS:
            errors.append(f"{where}: {scope}.max_level must be one of {', '.join(LEVELS)}")
        if conf.get("ponytail") is not None and conf["ponytail"] not in PONYTAIL_LEVELS:
            errors.append(f"{where}: {scope}.ponytail must be one of {', '.join(PONYTAIL_LEVELS)}")
        if conf.get("qa_depth") is not None and conf["qa_depth"] not in QA_DEPTHS:
            errors.append(f"{where}: {scope}.qa_depth must be one of {', '.join(QA_DEPTHS)}")
        if "rules_dir" in conf:
            path = conf["rules_dir"]
            if not isinstance(path, str) or not path.strip() or os.path.isabs(path) or ".." in path.split("/"):
                errors.append(f"{where}: {scope}.rules_dir must be a relative path without '..' components")
        if "memory_dir" in conf:
            name = conf["memory_dir"]
            if (not isinstance(name, str) or not name.strip() or name in (".", "..")
                    or re.search(r"[/\\\x00-\x1f]", name)):
                errors.append(f"{where}: {scope}.memory_dir must be a single directory name")
        for key in ("context", "vision"):
            if conf.get(key) is not None and not (isinstance(conf[key], list)
                                                  and all(isinstance(x, str) for x in conf[key])):
                errors.append(f"{where}: {scope}.{key} must be a list of lines")
        errors += validate_models(conf.get("models"), f"{where}: {scope}.models", agent_ids, delegable)
        imp = conf.get("impact")
        if imp is not None:
            if not isinstance(imp, dict):
                errors.append(f"{where}: {scope}.impact must be a mapping")
            else:
                for k in ("window", "min_age"):
                    if imp.get(k) is not None and not re.match(r"^\d+[hd]$", str(imp[k])):
                        errors.append(f"{where}: {scope}.impact.{k} must look like 48h or 7d")
                if imp.get("post") is not None and imp["post"] not in ("comment", "none"):
                    errors.append(f"{where}: {scope}.impact.post must be comment or none")
                if imp.get("sources") is not None and not isinstance(imp["sources"], list):
                    errors.append(f"{where}: {scope}.impact.sources must be a list")
        for key in ("commit_skill", "pr_skill", "setup_skill"):
            if conf.get(key) is not None and not (isinstance(conf[key], str)
                                                  and re.fullmatch(r"/?[A-Za-z0-9:_-]+", conf[key])):
                errors.append(f"{where}: {scope}.{key} must be a skill or command name (like adorno-commit or /acme-pr)")
        errors += validate_notion_spec(conf.get("notion_spec"), f"{where}: {scope}.notion_spec")
        errors += validate_after_pr(conf.get("after_pr"), f"{where}: {scope}.after_pr", workflow_ids)
        seen = [conf] + ([] if scope == "defaults" else [reg.get("defaults") or {}])
        seen += [presets.get(u) or {} for u in conf.get("use") or [] if isinstance(presets.get(u), dict)]
        errors += validate_review(conf.get("review"), f"{where}: {scope}.review", agent_ids, workflow_ids,
                                  runner_names(seen), all_runners)
        # `off` (YAML reads it as False): no cap from this scope, or for that workflow
        caps = conf.get("max_usd")
        if caps is not None and caps is not False:
            if not isinstance(caps, dict):
                errors.append(f"{where}: {scope}.max_usd must be off or a mapping of workflow ids to USD")
            else:
                for w, usd in caps.items():
                    if isinstance(w, bool):
                        errors.append(f"{where}: {scope}.max_usd: `off` is a value, not a key: write max_usd: off")
                    elif w not in workflow_ids:
                        errors.append(f"{where}: {scope}.max_usd: unknown workflow '{w}'")
                    elif usd is not False and (isinstance(usd, bool) or not isinstance(usd, (int, float))
                                               or not usd > 0):
                        errors.append(f"{where}: {scope}.max_usd.{w} must be a number > 0 or off")
        if conf.get("voice") is not None and not isinstance(conf["voice"], dict):
            errors.append(f"{where}: {scope}.voice must be a mapping")
        perms = conf.get("permissions")
        if perms is not None:
            if not isinstance(perms, dict):
                errors.append(f"{where}: {scope}.permissions must be a mapping")
                continue
            for a in perms.get("deny") or []:
                if a not in ACTIONS:
                    errors.append(f"{where}: {scope}.permissions.deny: unknown action '{a}' (known: {', '.join(ACTIONS)})")
            for key in (perms.get("claude") or {}):
                if key not in CLAUDE_RULES:
                    errors.append(f"{where}: {scope}.permissions.claude.{key}: expected {', '.join(CLAUDE_RULES)}")
        if scope.startswith("workspaces.") and not (conf.get("repos") or conf.get("paths")):
            errors.append(f"{where}: {scope} needs `repos` (GitHub globs) or `paths` (local folders)")
    errors += validate_watches(reg, where, agent_ids)
    errors += validate_journal(reg, where)
    prices = reg.get("prices")
    if prices is not None and not isinstance(prices, dict):
        errors.append(f"{where}: prices must be a mapping of model id to rates")
    for model, rates in (prices or {}).items() if isinstance(prices, dict) else ():
        if not (isinstance(rates, dict) and set(rates) == set(PRICE_KEYS) and all(
                isinstance(v, (int, float)) and not isinstance(v, bool) and v >= 0 for v in rates.values())):
            errors.append(f"{where}: prices.{model}: numbers >= 0 ($ per million tokens) for all of {', '.join(PRICE_KEYS)}")
    # presets that use each other must not loop
    def walk(name: str, seen: tuple) -> None:
        if name in seen:
            errors.append(f"{where}: presets loop: {' -> '.join((*seen, name))}")
            return
        for ref in (presets.get(name) or {}).get("use") or []:
            if ref in presets:
                walk(ref, (*seen, name))
    for name in presets:
        walk(name, ())
    return list(dict.fromkeys(errors))
