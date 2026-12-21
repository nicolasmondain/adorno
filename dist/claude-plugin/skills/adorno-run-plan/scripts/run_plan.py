"""The run-plan YAML subset and its closed condition language. No general YAML loader at runtime."""
import json
import re
from graphlib import CycleError, TopologicalSorter


class Fields(dict):
    def __init__(self):
        super().__init__()
        self.lines = {}

    def put(self, key, value, line):
        if not re.fullmatch(r"[a-zA-Z_][\w-]*", key) or key in self:
            raise ValueError(f"line {line}: invalid or duplicate key {key}")
        self.lines[key] = line
        self[key] = value


# Keep quoted punctuation and agent:family:name together. A comment ends at a physical newline.
TOKEN = re.compile(r'''"(?:\\.|[^"\\])*"|'(?:''|[^'])*'|#[^\n]*|[][{},]|:(?=\s|$)|(?:[^\s\[\]{},:"'#]|:(?!\s|$))+''')


class Token(str):
    """Keep the original line when a flow mapping spans several lines."""

    def __new__(cls, text, line):
        word = super().__new__(cls, text)
        word.line = line
        return word


def read_plan(text):
    """Block lists and mappings, with flow collections that may span lines."""
    lines = []
    depth = 0
    for number, raw in enumerate(text.splitlines(), 1):
        content = raw.lstrip(" ")
        if not content or content.startswith("#"):
            continue
        indent = len(raw) - len(content)
        if not depth:
            if content.startswith("- "):
                lines.append((number, indent, ["-"]))
                indent += 2
                content = content[2:]
            tokens = []
            lines.append((number, indent, tokens))
        pos = 0
        while pos < len(content):
            if content[pos] == " ":
                pos += 1
                continue
            match = TOKEN.match(content, pos)
            if not match:
                raise ValueError(f"line {number}: invalid or unclosed scalar")
            word = match[0]
            if word.startswith("#"):
                break
            if word in ("[", "{"):
                depth += 1
            if word in ("]", "}"):
                depth -= 1
            if word == "," and not depth and tokens and tokens[-1] != ":":
                tokens[-1] += word
            else:
                tokens.append(Token(word, number))
            pos = match.end()

    def flow(words, line):
        def take(want=None):
            if not words or (want and words[-1] != want):
                raise ValueError(f"line {line}: expected {want or 'a value'}")
            return words.pop()

        def value():
            word = take()
            if word in ("[", "{"):
                close = "]" if word == "[" else "}"
                result = [] if word == "[" else Fields()
                while words and words[-1] != close:
                    if word == "[":
                        result.append(value())
                    else:
                        key = take()
                        take(":")
                        result.put(key, value(), key.line)
                    if words and words[-1] != close:
                        take(",")
                take(close)
                return result
            if word.startswith('"'):
                try:
                    return json.loads(word)
                except ValueError as error:
                    raise ValueError(f"line {line}: invalid quoted string") from error
            if word.startswith("'"):
                return word[1:-1].replace("''", "'")
            if word[0] in "*!&>|,:]}":
                raise ValueError(f"line {line}: expected a plain or quoted scalar")
            while words and words[-1] not in (",", "]", "}"):
                if words[-1][0] in "[{:'\"":
                    raise ValueError(f"line {line}: malformed value")
                word += " " + take()
            return int(word) if word.isdecimal() else word

        words.reverse()
        result = value()
        if words:
            raise ValueError(f"line {line}: unexpected {words[-1]}")
        return result

    def block():
        _, indent, first = lines[-1]
        result = [] if first == ["-"] else Fields()
        while lines and lines[-1][1] == indent:
            if isinstance(result, list) and lines[-1][2] != ["-"]:
                break  # an unindented list ended at the next mapping key
            line, _, words = lines.pop()
            if isinstance(result, list):
                result.append(child(line, indent, False))
            elif words[1:2] == [":"]:
                result.put(words[0], flow(words[2:], line) if words[2:] else child(line, indent), line)
            elif not result:
                return flow(words, line)
            else:
                raise ValueError(f"line {line}: expected a mapping")
        return result

    def child(line, indent, allow_list=True):
        if not lines or lines[-1][1] < indent or (lines[-1][1] == indent and not (allow_list and lines[-1][2] == ["-"])):
            raise ValueError(f"line {line}: missing value")
        return block()

    first_line = lines[0][0] if lines else 1
    lines.reverse()
    data = block() if lines else {}
    if lines:
        raise ValueError(f"line {lines[-1][0]}: unexpected indentation")
    if not isinstance(data, dict) or not isinstance(data.get("steps"), list) or not data["steps"]:
        line = getattr(data, "lines", {}).get("steps", first_line)
        raise ValueError(f"line {line}: expected a nonempty steps list")
    return data


ID = r"[A-Za-z0-9_][\w-]*"
VERDICTS = ("pass", "fix", "block")
MUTABLE = {"state.blockers > 0": "blockers", "areas": "areas"}


def condition(text, line):
    """Split at the lowest precedence first. Validate every atom, including unreachable ones."""
    groups, refs = [], []
    if not isinstance(text, str):
        raise ValueError(f"line {line}: expected a condition")
    for group in re.split(r"\s+or\s+", text.strip()):
        terms = []
        for term in re.split(r"\s+and\s+", group):
            term = " ".join(term.split())
            negate = False
            while term.startswith("not "):
                term = term[4:]
                negate = not negate
            ref = re.fullmatch(rf"({ID})\.(status|verdict) == (\w+)", term)
            if ref and ref[3] in (VERDICTS if ref[2] == "verdict" else ("done", "failed")):
                refs.append(ref[1])
                terms.append((negate, ref[2], ref[1], ref[3]))
            elif term in ("always", "never", "state.blockers > 0"):
                terms.append((negate, term, None, None))
            elif re.fullmatch(r"areas has [\w.-]+", term):
                terms.append((negate, "areas", None, term[10:]))
            else:
                raise ValueError(f"line {line}: invalid condition {term!r}")
        groups.append(terms)
    return groups, refs


class Plan:
    def __init__(self, text, slices=1):
        data = read_plan(text)
        self.workflow = data.get("workflow")
        self.steps, self.needs, self.conditions, self.edges = {}, {}, {}, {}
        self.inputs, verdict_lines = {}, {}
        named = any(isinstance(s, dict) and "id" in s for s in data["steps"])
        self.graph = any(isinstance(s, dict) and s.keys() & {"id", "when", "needs"} for s in data["steps"])
        lines, previous = {}, None
        steps = data["steps"]
        if not self.graph and slices > 1:
            steps = [s for s in steps for _ in range(slices if isinstance(s, dict) and s.get("per") == "slice" else 1)]
        for index, step in enumerate(steps, 1):
            if isinstance(step, str) and step:
                step = {"name": step}
            line = data.lines["steps"]
            if not isinstance(step, dict) or not step:
                raise ValueError(f"line {line}: expected a step")
            loc = getattr(step, "lines", {})
            name = step.get("id", f"step-{index}")
            if not isinstance(name, str) or not re.fullmatch(ID, name) or name in self.steps:
                raise ValueError(f"line {loc.get('id', line)}: invalid or duplicate id {name}")
            self.steps[name] = dict(step, id=name, index=index)
            needs = step.get("needs", [])
            if not isinstance(needs, list) or not all(isinstance(n, str) for n in needs):
                raise ValueError(f"line {loc.get('needs', line)}: needs must be an id list")
            self.needs[name] = needs + ([previous] if not named and previous else [])
            self.conditions[name], refs = condition(step.get("when", "always"), loc.get("when", line))
            self.inputs[name] = set()
            for group in self.conditions[name]:
                for _, op, source, _ in group:
                    if op in MUTABLE:
                        self.inputs[name].add(MUTABLE[op])
                    if op == "verdict":
                        verdict_lines[source] = loc["when"]
            self.edges[name] = list(dict.fromkeys(self.needs[name] + refs))
            lines[name] = {n: loc.get("when", line) for n in refs}
            lines[name].update({n: loc.get("needs", line) for n in needs})
            previous = name
        for name, edges in lines.items():
            for other, line in edges.items():
                if other not in self.steps:
                    raise ValueError(f"line {line}: unknown id {other} in {name}")
        for source, line in verdict_lines.items():
            if not self.is_review(source):
                raise ValueError(f"line {line}: {source} cannot produce a review verdict")
        try:
            self.order = list(TopologicalSorter(self.edges).static_order())
        except CycleError as error:
            cycle = error.args[1]
            raise ValueError(f"line {lines[cycle[1]].get(cycle[0], line)}: cycle {' -> '.join(cycle)}") from error

    def is_review(self, name):
        step = self.steps.get(name)
        if not step:
            return False
        if "workflow" in step:
            return step["workflow"] == "workflow:pr:review"
        if "agent" in step or "parallel" in step:
            agents = step.get("parallel", [step.get("agent")])
            return isinstance(agents, list) and any(str(a).startswith("agent:review:") for a in agents)
        return step.keys() <= {"id", "index", "name", "needs", "when"} and name.startswith("review")

    def validate_vars(self, facts):
        if not isinstance(facts, dict) or facts.keys() - {"areas", "blockers", "verdict"}:
            raise ValueError("unknown variable")
        count, areas, verdicts = facts.get("blockers", 0), facts.get("areas", []), facts.get("verdict", {})
        if type(count) is not int or count < 0:
            raise ValueError("blockers must be a nonnegative integer")
        if not isinstance(areas, list) or not all(isinstance(a, str) and re.fullmatch(r"[\w.-]+", a) for a in areas):
            raise ValueError("areas must be an array of names")
        if not isinstance(verdicts, dict):
            raise ValueError("expected verdicts by review id")
        for name, verdict in verdicts.items():
            if not self.is_review(name) or verdict not in VERDICTS:
                raise ValueError(f"invalid review id or verdict for {name}")

    def schedule(self, state):
        steps = state.get("steps", [])
        current = state.get("vars", {})
        progress = {s["name"]: s for s in steps}
        if not self.graph:
            progress = {name: s for name, s in zip(self.steps, steps) if s["status"] != "failed"}
        status = {name: s["status"] for name, s in progress.items()}

        def matches(op, source, expected):
            if op == "status":
                return status[source] == expected
            if op == "verdict":
                return status[source] == "done" and facts.get("verdict", {}).get(source) == expected
            if op == "state.blockers > 0":
                return facts["blockers"] > 0
            if op == "areas":
                return expected in facts["areas"]
            return op == "always"

        ready, waiting, skipped = set(), {}, {}
        for name in self.order:
            started = status.get(name, "pending") != "pending"
            facts = current
            # Replay the same gate for interrupted and finished work. Only mutable inputs can have changed.
            if started and self.graph:
                inputs = progress[name].get("inputs", {})
                self.validate_vars(inputs)
                if inputs.keys() != self.inputs[name]:
                    raise ValueError(f"invalid condition inputs for {name}")
                facts = current | inputs
            impossible = next((n for n in self.needs[name] if status.get(n) in ("failed", "skipped")), None)
            if impossible:
                skipped[name] = f"{impossible} {status[impossible]}"
            else:
                on = [n for n in self.edges[name] if status.get(n) not in ("done", "failed", "skipped")]
                groups = self.conditions[name]
                if not on:
                    for group in groups:
                        for _, op, source, _ in group:
                            if op == "verdict" and status[source] == "done" and source not in facts.get("verdict", {}):
                                on.append(f"{source}.verdict")
                            if op in MUTABLE and MUTABLE[op] not in facts:
                                on.append(MUTABLE[op])
                if on:
                    waiting[name] = list(dict.fromkeys(on))
                elif not any(all(neg != matches(op, src, val) for neg, op, src, val in group) for group in groups):
                    skipped[name] = "condition false"
            if name in skipped or name in waiting:
                if started:
                    raise ValueError(f"step {name} started without satisfied prerequisites")
                if name in skipped:
                    status[name] = "skipped"
            elif status.get(name) == "running":
                waiting[name] = [name]
            elif not started:
                ready.add(name)
        return dict(ready=[step for key, step in self.steps.items() if key in ready],
                    waiting=[dict(id=n, on=waiting[n]) for n in self.steps if n in waiting],
                    skipped=[dict(id=n, why=skipped[n]) for n in self.steps if n in skipped],
                    done=not ready and not waiting)
