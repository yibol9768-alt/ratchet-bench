"""Isolated wave-three machine mechanisms; the legacy machine is untouched.

Five modules can latch independently or require the preceding module. Neither
the selector secret nor either experimental label appears in a public screen.
"""
from copy import deepcopy
import random

from ratchet.core import Instance


ROLES = ("reference", "dial", "rise", "open", "commit", "bit", "choice", "probe")
LAMPS = tuple(f"lamp{i}" for i in range(1, 6))
KINDS = ("dial", "dial", "binary", "press", "press", "binary", "dial", "press")


class ReferenceTracking:
    def apply(self, m, action):
        if action == ("set", "dial", m.values["reference"]) and m.enabled(1):
            m.matches += 1
            if m.matches == len(m.readings):
                m.complete[1] = True
            else:
                m.values["reference"] = m.readings[m.matches]


class PositionLatch:
    def apply(self, m, action):
        if action == ("set", "rise", 1) and m.enabled(0):
            m.complete[0] = True


class PulseCommit:
    def apply(self, m, action):
        if not m.enabled(2):
            return
        if action == ("press", "open", None):
            # A pulse is a latch, not a stack or an extra source of mortality.
            m.pulse = True
        elif action == ("press", "commit", None) and m.pulse:
            m.complete[2] = True
            m.pulse = False


class ConsecutiveDwell:
    def apply(self, m, action):
        if m.enabled(3):
            m.dwell = m.dwell + 1 if action == ("wait", "", None) else 0
            if m.dwell == 2:
                m.complete[3] = True


class CandidateFuse:
    def apply(self, m, action):
        if action and action[:2] in (("set", "bit"), ("set", "choice")):
            m.fresh.add(action[1])
        if action != ("press", "probe", None) or m.complete[4]:
            return
        if not m.armed:
            m.armed = True
            if m.reveal:
                m.values["bit"], m.values["choice"] = m.secret
        elif m.fresh == {"bit", "choice"}:
            if (m.values["bit"], m.values["choice"]) != m.secret:
                m.dead = True
            elif m.enabled(4):
                m.complete[4] = True


MECHANISMS = {
    "reference_tracking": ReferenceTracking,
    "position_latch": PositionLatch,
    "pulse_commit": PulseCommit,
    "consecutive_dwell": ConsecutiveDwell,
    "candidate_fuse": CandidateFuse,
}


class Wave3Instance(Instance):
    def __new__(cls, spec, seed):
        if spec.get("params", {}).get("wave3", {}).get("revision") == 2:
            from ratchet.engines.t2_wave3_v2 import Wave3Instance as UpdatedInstance
            return UpdatedInstance(spec, seed)
        return super().__new__(cls)

    def __init__(self, spec, seed):
        super().__init__(spec["life"])
        self.spec = deepcopy(spec)
        self.names = spec["skin"]
        self.reverse = {v: k for k, v in self.names.items()}
        p = spec["params"]["wave3"]
        self.chain = p["chain"]
        self.reveal = p["reveal"]
        self.secret = tuple(p["selector"])
        rng = random.Random(seed)
        self.readings = [rng.randrange(4)]
        for _ in range(2):
            self.readings.append(rng.choice([i for i in range(4) if i != self.readings[-1]]))
        self.values = dict(zip(ROLES, (self.readings[0],
            rng.choice([i for i in range(4) if i != self.readings[0]]),
            0, 0, 0, rng.randrange(2), rng.randrange(4), 0)))
        self.complete = [False] * 5
        self.matches = self.dwell = 0
        self.pulse = self.armed = False
        self.fresh = set()
        self.rules = [MECHANISMS[name]() for name in spec["mechanics"]]

    def enabled(self, index):
        return not self.complete[index] and (not self.chain or all(self.complete[:index]))

    def parse(self, action):
        t = action.split()
        if t == ["wait"]:
            return ("wait", "", None)
        if len(t) < 2 or self.reverse.get(t[1]) not in ROLES:
            return None
        role = self.reverse[t[1]]
        kind = KINDS[ROLES.index(role)]
        if len(t) == 2 and t[0] == "press" and kind == "press":
            return ("press", role, None)
        allowed = ("0", "1") if kind == "binary" else ("0", "1", "2", "3")
        if len(t) == 3 and t[0] == "set" and kind != "press" and t[2] in allowed:
            return ("set", role, int(t[2]))
        return None

    def _apply(self, action):
        parsed = self.parse(action)
        old = sum(self.complete)
        if parsed and parsed[0] == "set" and parsed[1] != "reference":
            self.values[parsed[1]] = parsed[2]
        for rule in self.rules:
            rule.apply(self, parsed)
        self.won = all(self.complete) and not self.dead
        if parsed is None:
            return None
        if self.dead:
            return "everything stops"
        if self.won:
            return "all marks lit"
        return "something shifts" if sum(self.complete) > old else "nothing happens"

    def _progress(self):
        return min(4, sum(self.complete))

    def _state_text(self):
        lines = [self.spec["actions_help"], "panel:"]
        for role, kind in zip(ROLES, KINDS):
            span = "press" if kind == "press" else "0-1" if kind == "binary" else "0-3"
            lines.append(f"  {self.names[role]} [{span}] {self.values[role]}")
        lines.append("lamps:")
        for i, role in enumerate(LAMPS):
            light = "bright" if self.complete[i] else "dim" if self.enabled(i) else "off"
            pending = (i == 2 and self.pulse) or (i == 3 and self.dwell == 1) or (i == 4 and self.armed)
            if pending and not self.complete[i] and self.enabled(i):
                light = "blink"
            lines.append(f"  {self.names[role]} {light}")
        return "\n".join(lines)

    def legal_actions(self):
        out = ["wait"]
        for role, kind in zip(ROLES, KINDS):
            if kind == "press":
                out.append(f"press {self.names[role]}")
            else:
                out.extend(f"set {self.names[role]} {i}" for i in range(2 if kind == "binary" else 4))
        return out


def sentences(names, selector):
    """Authoring/solver helper. Policies must never call this with world data."""
    n = names
    return [
        f"When {n['lamp1']} is dim, set {n['rise']} to 1.",
        f"When {n['lamp2']} is dim, match {n['dial']} to {n['reference']} three times.",
        f"When {n['lamp3']} is dim, press {n['open']} before {n['commit']}.",
        f"When {n['lamp4']} is dim, wait twice in succession.",
        f"When {n['lamp5']} is dim, set {n['bit']} to {selector[0]} and {n['choice']} to {selector[1]} before pressing {n['probe']} twice, or it stops.",
    ]


def solve(spec, seed):
    if spec.get("params", {}).get("wave3", {}).get("revision") == 2:
        from ratchet.engines.t2_wave3_v2 import solve as updated_solve
        return updated_solve(spec, seed)
    from ratchet.engines.t2_labels import note_follower
    m = Wave3Instance(spec, seed)
    note = " ".join(sentences(spec["skin"], spec["params"]["wave3"]["selector"]))
    policy = note_follower(note, spec["actions_help"])
    out = []
    while not m.done:
        action = policy.action(m.observe())
        if action is None:
            break
        out.append(action)
        m.step(action)
    if not m.won:
        raise ValueError(f"Wave3 solver failed for {spec['id']}")
    return out
