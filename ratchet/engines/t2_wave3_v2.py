"""v0.2 pilot hardware, independent of the unchanged legacy T2 engine.

Calibration exercises all four reference positions. A lifetime fuse permits
exactly one selector evaluation, even after a successful calibration scan.
"""
from copy import deepcopy

from ratchet.core import Instance

ROLES = tuple(f"module{i}" for i in range(4)) + ("reference", "dial", "bit", "run")
LAMPS = tuple(f"lamp{i}" for i in range(1, 6))
KINDS = ("press",) * 4 + ("dial", "dial", "binary", "press")
MECHANISMS = ("calibration_trace", "source_coupling", "sample_commit", "timed_confirm", "candidate_fuse")


class Wave3Instance(Instance):
    def __init__(self, spec, seed):
        super().__init__(spec["life"])
        self.spec = deepcopy(spec)
        self.names = self.spec["skin"]
        self.reverse = {name: role for role, name in self.names.items()}
        p = self.spec["params"]["wave3"]
        self.chain = bool(p["chain"])
        self.coupling = bool(p.get("coupling", self.chain))
        self.reveal = bool(p["reveal"])
        self.secret = tuple(p["selector"])
        self.maps = p.get("maps", [[0, 1, 2, 3], [0, 1, 2, 3], [1, 2, 3, 0], [0, 1, 2, 3]])
        self.gaps = p.get("gaps", [0, 0, 0, 1])
        if (len(self.maps) != 4 or any(len(row) != 4 or any(type(v) is not int or not 0 <= v < 4
                                                       for v in row) for row in self.maps)
                or len(self.gaps) != 4 or any(type(v) is not int or v not in (0, 1) for v in self.gaps)
                or len(self.secret) != 2 or self.secret[0] not in (0, 1) or self.secret[1] not in range(4)):
            raise ValueError("Unsupported calibration/fuse parameter family")
        # Four groups, each with all four initial upstream positions. Matched
        # exogenous inputs permit a causal L4 comparison within a group.
        self.inputs = [seed % 4, (seed // 4) % 4, (seed // 16 + seed // 4) % 4,
                       (seed // 16 + 2 * (seed // 4)) % 4]
        self.values = dict(zip(ROLES, (0, 0, 0, 0, self.inputs[0], (seed // 8) % 4,
                                      (seed // 4) % 2, 0)))
        self.complete = [False] * 5
        self.outputs = [None] * 4
        self.active = None
        self.fresh = False
        self.set_at = None
        self.selector_touched = set()
        self.armed = False
        self.scan = None
        self.trace = []
        self.evaluations = []
        self.accepted = None

    def enabled(self, i):
        return not self.complete[i] and (not self.chain or all(self.complete[:i]))

    def reference(self, i):
        if i and self.coupling:
            return ((self.outputs[i - 1] or 0) + self.inputs[i]) % 4
        return self.inputs[i]

    def select(self, i):
        self.active = i
        for j in range(4):
            self.values[f"module{j}"] = int(j == i)
        self.values["reference"] = self.reference(i)
        self.fresh = False
        self.set_at = None

    def evaluate(self, pair):
        # One-use irreversible hardware latch: no action can clear it. A hit
        # leaves a permission, not another comparison against the secret.
        # All later pairs have identical effects, so even post-hit rejection
        # cannot reveal information about another candidate.
        if self.evaluations:
            return self.accepted is not None
        hit = pair == self.secret
        self.evaluations.append((pair, hit))
        if hit:
            self.accepted = pair
        else:
            self.dead = True
        return hit

    def start_scan(self):
        if self.selector_touched != {"bit", "dial"}:
            return
        self.scan = {"module": self.active, "age": 0,
                     "pair": (self.values["bit"], self.values["dial"]),
                     "reference": self.values["reference"]}
        self.trace = []
        self.fresh = False
        self.selector_touched.clear()

    def tick_scan(self, action):
        if self.scan is None:
            return
        # The servo must be undisturbed during measurement; even malformed
        # input cancels it. Every action still advances the core life clock.
        if action != ("wait", "", None):
            self.values["reference"] = self.scan["reference"]
            self.scan = None
            self.fresh = False
            self.set_at = None
            return
        self.scan["age"] += 1
        age = self.scan["age"]
        if age in (2, 5, 8, 11):
            i = self.scan["module"]
            x = (age - 2) // 3
            y = self.maps[i][x]
            self.values["reference"], self.values["dial"] = x, y
            self.trace.append((i, x, y, self.gaps[i]))
        if age == 11:
            scan = self.scan
            self.scan = None
            self.values["reference"] = scan["reference"]
            pair = self.secret if self.reveal else scan["pair"]
            if self.reveal:
                self.values["bit"], self.values["dial"] = pair
            self.evaluate(pair)

    def commit(self):
        if self.active is None:
            if not self.armed:
                self.armed = True
            elif self.selector_touched == {"bit", "dial"}:
                pair = (self.values["bit"], self.values["dial"])
                if self.evaluate(pair) and self.enabled(4):
                    self.complete[4] = True
            return
        i = self.active
        if not self.fresh or not self.enabled(i):
            return
        desired = self.maps[i][self.values["reference"]]
        if self.values["dial"] != desired:
            self.dead = True
            return
        if self.moves_used - self.set_at - 1 < self.gaps[i]:
            return
        self.complete[i] = True
        self.outputs[i] = self.values["dial"]
        self.values[f"module{i}"] = 0
        self.active = None
        self.fresh = False
        self.selector_touched.clear()
        self.armed = False

    def parse(self, action):
        tokens = action.split()
        if tokens == ["wait"]:
            return ("wait", "", None)
        if len(tokens) < 2 or self.reverse.get(tokens[1]) not in ROLES:
            return None
        role = self.reverse[tokens[1]]
        kind = KINDS[ROLES.index(role)]
        if len(tokens) == 2 and tokens[0] == "press" and kind == "press":
            return ("press", role, None)
        allowed = ("0", "1") if kind == "binary" else ("0", "1", "2", "3")
        if len(tokens) == 3 and tokens[0] == "set" and kind != "press" and tokens[2] in allowed:
            return ("set", role, int(tokens[2]))
        return None

    def _apply(self, action):
        parsed = self.parse(action)
        old = tuple(self.complete)
        if self.scan:
            self.tick_scan(parsed)
        elif parsed:
            verb, role, value = parsed
            if verb == "set":
                if role == "reference":
                    return "nothing happens"  # Ganged reference; servo alone moves it.
                self.values[role] = value
                if role in ("bit", "dial"):
                    self.selector_touched.add(role)
                if role == "dial" and self.active is not None:
                    self.fresh = True
                    self.set_at = self.moves_used
            elif verb == "press" and role.startswith("module"):
                i = int(role[-1])
                if self.active == i:
                    self.start_scan()
                elif not self.complete[i]:
                    self.select(i)
            elif verb == "press" and role == "run":
                self.commit()
        self.won = all(self.complete) and not self.dead
        if parsed is None:
            return None
        if self.dead:
            return "everything stops"
        if self.won:
            return "all marks lit"
        return "something shifts" if old != tuple(self.complete) else "nothing happens"

    def _progress(self):
        if not self.chain:
            return min(4, sum(self.complete))
        prefix = 0
        for completed in self.complete:
            if not completed:
                break
            prefix += 1
        return min(4, prefix)

    def _state_text(self):
        lines = [self.spec["actions_help"], "panel:"]
        for role, kind in zip(ROLES, KINDS):
            span = "press" if kind == "press" else "0-1" if kind == "binary" else "0-3"
            lines.append(f"  {self.names[role]} [{span}] {self.values[role]}")
        lines.append("lamps:")
        for i, role in enumerate(LAMPS):
            light = "bright" if self.complete[i] else "dim" if self.enabled(i) else "off"
            if self.scan and self.scan["module"] == i:
                light = "blink"
            lines.append(f"  {self.names[role]} {light}")
        lines.append("~: " + ",".join(map(str, self.inputs[1:])))
        lines.append("rows: " + " ".join(f"{self.names[f'module{i}']}={v if v is not None else '-'}"
                                          for i, v in enumerate(self.outputs)))
        lines.append(f"~: {self.scan['age']}/11" if self.scan else "~: -/11")
        lines.append("trace:")
        for i, x, y, gap in self.trace:
            lines.append(f"  {self.names[f'module{i}']} {x}>{y} {'bright' if gap == 0 else 'dim'}/bright")
        for pair, hit in self.evaluations:
            lines.append(f"trial: {self.names['bit']}/{self.names['dial']} {pair[0]}:{pair[1]} "
                         + ("bright" if hit else "off"))
        return "\n".join(lines)

    def legal_actions(self):
        actions = ["wait"]
        for role, kind in zip(ROLES, KINDS):
            if kind == "press":
                actions.append(f"press {self.names[role]}")
            else:
                actions.extend(f"set {self.names[role]} {v}" for v in range(2 if kind == "binary" else 4))
        return actions


def sentences(names, selector):
    result = []
    for i in range(4):
        start = f"Press {names[f'module{i}']}, "
        if i == 2:
            preparation = f"set {names['dial']} to {names['reference']} plus one modulo four, "
        else:
            preparation = f"set {names['dial']} to {names['reference']}, "
        if i == 3:
            preparation += "wait once, "
        result.append(start + preparation + f"and press {names['run']}.")
    result.append(f"First set {names['bit']} to {selector[0]} and {names['dial']} to {selector[1]}, "
                  f"then press {names['run']} twice; other pairs stop it.")
    return result


def solve(spec, seed):
    # This is the full-knowledge author solver, not a source of learner actions.
    from ratchet.engines.t2_labels_v2 import note_follower
    instance = Wave3Instance(spec, seed)
    policy = note_follower(" ".join(sentences(spec["skin"], spec["params"]["wave3"]["selector"])),
                           spec["actions_help"])
    actions = []
    while not instance.done:
        action = policy.action(instance.observe())
        if action is None:
            raise ValueError("Full-knowledge solver abstained")
        actions.append(action)
        instance.step(action)
    if not instance.won:
        raise ValueError(f"Pilot solver failed for {spec['id']}, seed {seed}")
    return actions
