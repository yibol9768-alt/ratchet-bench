"""Deterministic machines assembled from independent mechanism hooks.

The calibrated program is the machine's workload, not a mechanism: its changing
requirements are visible only as lamps. Rules decide when that workload advances.
All time below counts actions, including malformed and ineffective actions.
"""
from copy import deepcopy
import random

from ratchet.core import Instance as CoreInstance


LIGHTS = ("off", "dim", "bright", "blink")


class Mechanism:
    def __init__(self, machine, params):
        self.m, self.p = machine, params

    def before(self, action):
        pass

    def act(self, action):
        pass

    def tick(self):
        pass

    def permits(self, action):
        return True

    def accepted(self, action):
        pass

    def matches(self, action):
        return action is not None and action[0:2] == tuple(self.p["trigger"])


class Interlock(Mechanism):
    def before(self, action):
        if action and action[:2] in [tuple(t) for t in self.p["triggers"]]:
            if not self.m.conditions(self.p["conditions"]):
                self.m.stop(self)


class OrderedStart(Mechanism):
    def act(self, action):
        if action and action[0] == "press" and action[1] in self.p["sequence"]:
            if self.m.pending or self.m.phase >= self.m.rounds:
                return
            expected = self.p["sequence"][self.m.phase]
            if action[1] == expected and self.m.conditions(self.p.get("conditions", [])):
                self.m.request_advance(action)


class Overload(Mechanism):
    def before(self, action):
        if self.p.get("on", "action") == "action":
            self.accept(action)
        if action and action[:2] == tuple(self.p.get("relief", ())):
            name = self.p["scalar"]
            self.m.scalars[name] = max(0, self.m.scalars[name] - self.p["relief_amount"])
        self.tick()

    def accept(self, action):
        if action and action[:2] in [tuple(t) for t in self.p["triggers"]]:
            self.m.scalars[self.p["scalar"]] += self.p["amount"]
            self.tick()

    def tick(self):
        if self.m.scalars[self.p["scalar"]] > self.p["limit"]:
            self.m.stop(self)


class DelayedEffect(Mechanism):
    """Intercept workload advances; keep captured controls steady until delivery."""
    def defer(self, action):
        if action[:2] not in [tuple(t) for t in self.p["triggers"]]:
            return False
        self.m.pending = {
            "due": self.m.clock + self.p["steps"] + 1,
            "values": {r: self.m.values[r] for r in self.p.get("stable", [])},
        }
        return True


class Bistable(Mechanism):
    def act(self, action):
        if self.matches(action):
            name = self.p["channel"]
            self.m.channels[name] = 1 - self.m.channels[name]


class Coupling(Mechanism):
    def act(self, action):
        if self.matches(action):
            target = self.p["target"]
            source = self.p.get("source", target)
            self.m.values[target] = (self.m.values[source] + self.p["offset"]) % self.p["modulus"]


class Cooldown(Mechanism):
    def __init__(self, machine, params):
        super().__init__(machine, params)
        self.last = None

    def before(self, action):
        if self.matches(action):
            if self.last is not None and self.m.clock - self.last <= self.p["steps"]:
                self.m.stop(self)
            self.last = self.m.clock

    def ready(self):
        return self.last is None or self.m.clock - self.last > self.p["steps"]


class CombinationCondition(Mechanism):
    def act(self, action):
        if self.matches(action) and self.m.conditions(self.p["conditions"]):
            self.m.request_advance(action)


class LampCode(Mechanism):
    """A configurable interval sensor; does not change the measured quantity."""
    def light(self):
        value = self.m.scalars[self.p["scalar"]]
        level = sum(value >= boundary for boundary in self.p["boundaries"])
        return LIGHTS[min(level, 3)]


class ResetCondition(Mechanism):
    def act(self, action):
        if self.matches(action) and self.m.conditions(self.p["conditions"]):
            self.m.scalars[self.p["scalar"]] = self.p["value"]


class LimitedUse(Mechanism):
    def __init__(self, machine, params):
        super().__init__(machine, params)
        self.used = 0

    def before(self, action):
        if self.matches(action):
            self.used += 1
            if self.used > self.p["count"]:
                self.m.stop(self)


class SlowDrift(Mechanism):
    def tick(self):
        if (self.m.clock % self.p["period"] == 0
                and self.m.conditions(self.p.get("conditions", []))):
            self.m.scalars[self.p["scalar"]] += self.p["amount"]


class ChargeReservoir(Mechanism):
    """A charge supplies one accepted operation; a separate overload sets capacity."""
    def act(self, action):
        if self.matches(action):
            self.m.scalars[self.p["scalar"]] += self.p.get("amount", 1)

    def permits(self, action):
        return (action[:2] != tuple(self.p["consumer"])
                or self.m.scalars[self.p["scalar"]] >= self.p.get("cost", 1))

    def accepted(self, action):
        if action[:2] == tuple(self.p["consumer"]):
            self.m.scalars[self.p["scalar"]] -= self.p.get("cost", 1)


class PulsePair(Mechanism):
    """An opening pulse is consumed by one accepted closing pulse."""
    def act(self, action):
        if self.matches(action):
            self.m.channels[self.p["channel"]] = 1

    def permits(self, action):
        return (action[:2] != tuple(self.p["consumer"])
                or self.m.channels[self.p["channel"]] == 1)

    def accepted(self, action):
        if action[:2] == tuple(self.p["consumer"]):
            self.m.channels[self.p["channel"]] = 0


class TimedWindow(Mechanism):
    """Only a particular age accepts a delivery; an unattended window expires."""
    def act(self, action):
        if self.matches(action):
            self.m.channels[self.p["channel"]] = 1

    def permits(self, action):
        return (action[:2] != tuple(self.p["consumer"])
                or (self.m.channels[self.p["channel"]] == 1
                    and self.m.scalars[self.p["scalar"]] == self.p["age"]))

    def accepted(self, action):
        if action[:2] == tuple(self.p["consumer"]):
            self.m.channels[self.p["channel"]] = 0

    def tick(self):
        if (self.m.channels[self.p["channel"]]
                and self.m.scalars[self.p["scalar"]] > self.p["maximum"]):
            self.m.stop(self)


class SampleHold(Mechanism):
    def __init__(self, machine, params):
        super().__init__(machine, params)
        self.sample = None

    def act(self, action):
        if self.matches(action):
            if self.sample is not None and self.p.get("reject_overwrite", False):
                self.m.stop(self)
                return
            self.sample = {role: self.m.values[role] for role in self.p["controls"]}
            self.m.channels[self.p["channel"]] = 1

    def permits(self, action):
        if action[:2] not in [tuple(t) for t in self.p["consumers"]]:
            return True
        return (self.sample is not None
                and all(value == self.m.target(role) for role, value in self.sample.items()))

    def accepted(self, action):
        if action[:2] in [tuple(t) for t in self.p["consumers"]]:
            self.sample = None
            self.m.channels[self.p["channel"]] = 0


class Consumable(Mechanism):
    """Unlike charging, loading is atomic and cannot add to an occupied slot."""
    def act(self, action):
        if self.matches(action):
            if self.m.scalars[self.p["scalar"]] == 0:
                self.m.scalars[self.p["scalar"]] = self.p.get("amount", 1)
            elif self.p.get("reject_overwrite", False):
                self.m.stop(self)

    def permits(self, action):
        return (action[:2] != tuple(self.p["consumer"])
                or self.m.scalars[self.p["scalar"]] >= self.p.get("cost", 1))

    def accepted(self, action):
        if action[:2] == tuple(self.p["consumer"]):
            self.m.scalars[self.p["scalar"]] -= self.p.get("cost", 1)


class EdgeTrigger(Mechanism):
    def permits(self, action):
        if not self.matches(action):
            return True
        return (self.m.previous_values[action[1]] == self.p["from"]
                and self.m.values[action[1]] == self.p["to"]
                and self.m.conditions(self.p.get("conditions", [])))

    def act(self, action):
        if self.matches(action) and self.permits(action):
            self.m.request_advance(action)


class DirectionalStep(Mechanism):
    def before(self, action):
        if (self.matches(action) and self.m.conditions(self.p.get("conditions", []))
                and action[2] not in (self.m.values[action[1]],
                                      (self.m.values[action[1]] + 1) % 4)):
            self.m.stop(self)


class Confirmation(Mechanism):
    def act(self, action):
        if action and ((action[0] == "set" and action[1] in self.p["controls"])
                       or action[:2] in [tuple(t) for t in self.p.get("invalidators", [])]):
            self.m.channels[self.p["channel"]] = 0
        if self.matches(action):
            self.m.channels[self.p["channel"]] = 1

    def permits(self, action):
        return (action[:2] != tuple(self.p["consumer"])
                or self.m.channels[self.p["channel"]] == 1)

    def accepted(self, action):
        if action[:2] == tuple(self.p["consumer"]):
            self.m.channels[self.p["channel"]] = 0


class AlternatingBank(Mechanism):
    def permits(self, action):
        if action[:2] not in [tuple(t) for t in self.p["triggers"]]:
            return True
        return (action[:2] == tuple(self.p["triggers"][self.m.phase % 2])
                and self.m.conditions(self.p.get("conditions", [])))

    def act(self, action):
        if (action and action[:2] in [tuple(t) for t in self.p["triggers"]]
                and self.permits(action)):
            self.m.request_advance(action)


class RatchetRelease(Mechanism):
    def act(self, action):
        if self.matches(action):
            self.m.channels[self.p["channel"]] = 0
            self.m.values[self.p["control"]] = 0

    def permits(self, action):
        return (action[:2] != tuple(self.p["consumer"])
                or self.m.channels[self.p["channel"]] == 0)

    def accepted(self, action):
        if action[:2] == tuple(self.p["consumer"]):
            self.m.channels[self.p["channel"]] = 1


MECHANISMS = {
    "interlock": Interlock, "ordered_start": OrderedStart, "overload": Overload,
    "delayed_effect": DelayedEffect, "bistable": Bistable, "coupling": Coupling,
    "cooldown": Cooldown, "combination_condition": CombinationCondition,
    "lamp_code": LampCode, "reset_condition": ResetCondition,
    "limited_use": LimitedUse, "slow_drift": SlowDrift,
    "charge_reservoir": ChargeReservoir, "pulse_pair": PulsePair,
    "timed_window": TimedWindow, "sample_hold": SampleHold,
    "consumable": Consumable, "edge_trigger": EdgeTrigger,
    "directional_step": DirectionalStep, "confirmation": Confirmation,
    "alternating_bank": AlternatingBank, "ratchet_release": RatchetRelease,
}


class Instance(CoreInstance):
    def __init__(self, spec, seed):
        super().__init__(spec["life"])
        self.spec = deepcopy(spec)
        self.p = self.spec["params"]
        self.explain = self.p.get("explain", False)
        self._reason = None
        self.names = self.spec["skin"]
        self.roles = {v: k for k, v in self.names.items()}
        self.controls = self.p["controls"]
        self.program = self.p["program"]
        self.rounds = self.program["rounds"]
        self.clock = self.phase = 0
        self._requested = False
        self.pending = None
        self.scalars = dict(self.p.get("scalars", {}))
        self.channels = dict(self.p.get("channels", {}))
        self.values = {}
        rng = random.Random(seed)
        self.targets = []
        for phase in range(self.rounds):
            row = {}
            for role in self.program["targets"]:
                choices = list(range(4))
                if phase:
                    choices.remove(self.targets[-1][role])
                exclusion = self.program.get("exclude_link", {}).get(role)
                if exclusion:
                    excluded = (row[exclusion["source"]] + exclusion["offset"]) % 4
                    choices = [v for v in choices if v != excluded]
                if role in self.program.get("directional_targets", []):
                    if phase:
                        row[role] = (self.targets[-1][role] + rng.choice((1, 2))) % 4
                    else:
                        row[role] = rng.randrange(4)
                else:
                    row[role] = rng.choice(choices)
            self.targets.append(row)
        for role, control in self.controls.items():
            initial = control.get("initial", 0)
            if initial == "different":
                choices = [v for v in range(4) if v != self.targets[0][role]]
                initial = rng.choice(choices)
            elif initial == "two_before":
                initial = (self.targets[0][role] - 2) % 4
            self.values[role] = initial
        self.previous_values = dict(self.values)
        self.rules = []
        for name in spec["mechanics"]:
            entries = self.p["mechanisms"][name]
            if isinstance(entries, dict):
                entries = [entries]
            for entry in entries:
                rule = MECHANISMS[name](self, entry)
                rule.name = name
                self.rules.append(rule)

    def explains(self, mechanism):
        return self.explain is True or (isinstance(self.explain, list)
                                        and mechanism in self.explain)

    def rule_reason(self, rule, reason):
        return reason if self.explains(rule.name) else None

    def condition_reason(self, action, conditions):
        missing = [c for c in conditions if not self.conditions([c])]
        subject = self.names[action[1]] if action and action[1] else "this operation"
        if missing and all(c[0] == "control" and c[2] == "target" for c in missing):
            names = " and ".join(self.names[c[1]] for c in missing)
            return f"{subject} needs {names} to match the lamps"
        if missing:
            kind, role, expected = missing[0]
            name = self.sensor_name(kind, role)
            value = "its lamp reading" if expected == "target" else expected
            return f"{subject} needs {name} at {value}"
        return None

    def sensor_name(self, kind, role):
        if kind == "control":
            return self.names[role]
        for lamp, config in self.p["lamps"].items():
            if config.get(kind) == role:
                return self.names[lamp]
        return "the stored amount" if kind == "scalar" else "the indicated state"

    def stop(self, rule):
        """Record the first rule that ends this event; never replace it later."""
        if self.dead:
            return
        self.dead = True
        if not self.explains(rule.name):
            return
        p = rule.p
        trigger = self.names[p["trigger"][1]] if "trigger" in p else None
        if isinstance(rule, Interlock):
            self._reason = self.condition_reason(self._event, p["conditions"])
        elif isinstance(rule, Overload):
            self._reason = f"{self.sensor_name('scalar', p['scalar'])} passed {p['limit']}"
        elif isinstance(rule, Cooldown):
            self._reason = f"{trigger} repeated before {p['steps']} intervening moves"
        elif isinstance(rule, LimitedUse):
            self._reason = f"{trigger} was attempted more than {p['count']} times"
        elif isinstance(rule, TimedWindow):
            consumer = self.names[p["consumer"][1]]
            self._reason = f"{p['maximum']} moves passed after {trigger} without a matching {consumer}"
        elif isinstance(rule, SampleHold):
            self._reason = f"{trigger} found an unused sample"
        elif isinstance(rule, Consumable):
            self._reason = f"{trigger} found an occupied slot"
        elif isinstance(rule, DirectionalStep):
            self._reason = f"{trigger} attempted to skip a position while enabled"

    def rejection_reason(self, action):
        """Inspect only prerequisites of the operation just attempted, before ticking."""
        if not action or action[0] == "wait":
            return None
        subject = self.names[action[1]]
        producers = (OrderedStart, CombinationCondition, EdgeTrigger, AlternatingBank)
        relevant = []
        for rule in self.rules:
            p = rule.p
            matches = (rule.matches(action) if "trigger" in p else
                       action[:2] in [tuple(t) for t in p.get("triggers", [])])
            if isinstance(rule, OrderedStart):
                matches = action[0] == "press" and action[1] in p["sequence"]
            if isinstance(rule, producers) and matches:
                relevant.append(rule)
            if isinstance(rule, ResetCondition) and matches:
                reason = self.condition_reason(action, p["conditions"])
                if reason:
                    return self.rule_reason(rule, reason)
            if (isinstance(rule, Consumable) and matches
                    and self.previous_scalars[p["scalar"]] and not p.get("reject_overwrite")):
                return self.rule_reason(rule, f"{subject} needs an empty slot")
        if not relevant:
            return None
        if self.pending:
            return (f"{subject} needs the pending operation to settle"
                    if self.explains("delayed_effect") else None)
        if self.phase >= self.rounds:
            return self.rule_reason(relevant[0], f"{subject} has no remaining operation")
        for rule in relevant:
            p = rule.p
            if isinstance(rule, OrderedStart) and action[1] != p["sequence"][self.phase]:
                return self.rule_reason(rule, f"{subject} needs {self.names[p['sequence'][self.phase]]} first")
            reason = self.condition_reason(action, p.get("conditions", []))
            if reason:
                return self.rule_reason(rule, reason)
        for rule in self.rules:
            if rule.permits(action):
                continue
            p = rule.p
            if isinstance(rule, TimedWindow):
                opening = self.names[p["trigger"][1]]
                if not self.channels[p["channel"]]:
                    return self.rule_reason(rule, f"{subject} needs an opening press of {opening}")
                return self.rule_reason(rule, f"{subject} needs age {p['age']} after {opening}; age is {self.scalars[p['scalar']]}")
            if isinstance(rule, (ChargeReservoir, Consumable)):
                return self.rule_reason(rule, f"{subject} needs {p.get('cost', 1)} stored unit")
            if isinstance(rule, (PulsePair, Confirmation, RatchetRelease)):
                return self.rule_reason(rule, f"{subject} needs a fresh {self.names[p['trigger'][1]]} press")
            if isinstance(rule, SampleHold):
                return self.rule_reason(rule, f"{subject} needs a sample matching the lamps")
            if isinstance(rule, EdgeTrigger):
                return self.rule_reason(rule, f"{subject} needs a {p['from']}-to-{p['to']} change")
            if isinstance(rule, AlternatingBank):
                return self.rule_reason(rule, f"{subject} needs {self.names[p['triggers'][self.phase % 2][1]]} next")
        return None

    def feedback(self, text, reason):
        return f"{text} ({reason})" if self.explain and reason else text

    def target(self, role):
        return self.targets[min(self.phase, self.rounds - 1)][role]

    def target_channel(self, role):
        return self.program["channel_targets"][role][min(self.phase, self.rounds - 1)]

    def conditions(self, conditions):
        for condition in conditions:
            kind, role, expected = condition
            if kind == "control":
                actual = self.values[role]
                if expected == "target":
                    expected = self.target(role)
            elif kind == "channel":
                actual = self.channels[role]
                if expected == "target":
                    expected = self.target_channel(role)
            elif kind == "scalar":
                actual = self.scalars[role]
            else:
                raise ValueError(f"Unknown condition kind: {kind}")
            if actual != expected:
                return False
        return True

    def request_advance(self, action):
        if self._requested or self.pending or self.phase >= self.rounds:
            return
        # When both rules govern one button, they are joint prerequisites rather
        # than two independently advancing workloads.
        for rule in self.rules:
            if isinstance(rule, CombinationCondition) and rule.matches(action):
                if not self.conditions(rule.p["conditions"]):
                    return
            if isinstance(rule, OrderedStart) and action[1] in rule.p["sequence"]:
                if action[1] != rule.p["sequence"][self.phase]:
                    return
                if not self.conditions(rule.p.get("conditions", [])):
                    return
            if not rule.permits(action):
                return
        self._requested = True
        for rule in self.rules:
            if isinstance(rule, Overload) and rule.p.get("on") == "accepted":
                rule.accept(action)
                if self.dead:
                    return
        for rule in self.rules:
            rule.accepted(action)
        for rule in self.rules:
            if isinstance(rule, DelayedEffect) and rule.defer(action):
                return
        self.commit()

    def commit(self):
        self.phase += 1
        if self.phase == self.rounds:
            self.won = True

    def parse(self, action):
        tokens = action.split()
        if tokens == ["wait"]:
            return ("wait", "", None)
        if len(tokens) not in (2, 3):
            return None
        role = self.roles.get(tokens[1])
        if role not in self.controls:
            return None
        kind = self.controls[role]["kind"]
        if tokens[0] == "press" and len(tokens) == 2 and kind == "press":
            return ("press", role, None)
        if tokens[0] == "set" and len(tokens) == 3 and kind != "press":
            allowed = ("0", "1") if kind == "binary" else ("0", "1", "2", "3")
            if tokens[2] in allowed:
                return ("set", role, int(tokens[2]))
        return None

    def _apply(self, action):
        parsed = self.parse(action)
        self._event = parsed
        self._reason = None
        self.previous_values = dict(self.values)
        self.previous_scalars = dict(self.scalars)
        self._requested = False
        old_phase = self.phase
        for rule in self.rules:
            rule.before(parsed)
            if self.dead:
                break
        if not self.dead:
            if parsed and parsed[0] == "set":
                self.values[parsed[1]] = parsed[2]
            # Physical transforms precede conditions irrespective of JSON order.
            producers = (OrderedStart, CombinationCondition, EdgeTrigger, AlternatingBank)
            for rule in self.rules:
                if not isinstance(rule, producers):
                    rule.act(parsed)
                    if self.dead:
                        break
            for rule in self.rules:
                if self.dead:
                    break
                if isinstance(rule, producers):
                    rule.act(parsed)
        rejected = (self.rejection_reason(parsed)
                    if self.explain and not self.dead and not self._requested else None)
        self.clock += 1
        if not self.dead:
            # Drift precedes safety checks, including when an action is malformed.
            for rule in self.rules:
                if isinstance(rule, SlowDrift):
                    rule.tick()
            for rule in self.rules:
                if isinstance(rule, (Overload, TimedWindow)):
                    rule.tick()
            if self.dead:
                self.won = False
            if self.pending and not self.dead:
                event = self.pending
                if any(self.values[r] != v for r, v in event["values"].items()):
                    self.pending = None
                    if self.explains("delayed_effect"):
                        rejected = "a captured position changed before settling"
                elif self.clock >= event["due"]:
                    self.pending = None
                    self.commit()
        if self.dead and self._reason:
            return self.feedback("everything stops", self._reason)
        if parsed is None:
            return None
        if self.dead:
            return "everything stops"
        if self.won:
            return self.feedback("all marks lit", rejected)
        if self.phase != old_phase:
            return self.feedback("something shifts", rejected)
        return self.feedback("a low hum" if self.pending else "nothing happens", rejected)

    def visible_lamps(self):
        lights = {}
        for role, lamp in self.p["lamps"].items():
            kind = lamp["kind"]
            if kind == "target":
                light = LIGHTS[self.target(lamp["control"])]
            elif kind == "target_channel":
                light = LIGHTS[2 * self.target_channel(lamp["channel"])]
            elif kind == "channel":
                light = LIGHTS[2 * self.channels[lamp["channel"]]]
            elif kind == "phase":
                light = LIGHTS[min(self.phase, 3)]
            elif kind == "pending":
                light = "blink" if self.pending else "off"
            elif kind == "scalar":
                light = LIGHTS[min(3, max(0, self.scalars[lamp["scalar"]]))]
            elif kind == "cooldown":
                rule = next(r for r in self.rules if isinstance(r, Cooldown))
                light = "bright" if rule.ready() else "dim"
            elif kind == "code":
                rule = next(r for r in self.rules if isinstance(r, LampCode) and r.p["lamp"] == role)
                light = rule.light()
            elif kind == "sample":
                rule = next(r for r in self.rules if isinstance(r, SampleHold))
                light = "off" if rule.sample is None else LIGHTS[rule.sample[lamp["control"]]]
            else:
                raise ValueError(f"Unknown lamp kind: {kind}")
            lights[role] = light
        return lights

    def _state_text(self):
        lines = [self.spec["actions_help"], "panel:"]
        for role, control in self.controls.items():
            if control["kind"] == "press":
                text = "[press] 0"
            else:
                span = "0-1" if control["kind"] == "binary" else "0-3"
                text = f"[{span}] {self.values[role]}"
            lines.append(f"  {self.names[role]} {text}")
        lines.append("lamps:")
        lines.extend(f"  {self.names[role]} {light}" for role, light in self.visible_lamps().items())
        return "\n".join(lines)

    def _progress(self):
        if self.phase:
            return min(4, self.phase + 1)
        return int(self.conditions(self.program["first_mark"]))

    def legal_actions(self):
        actions = ["wait"]
        for role, control in self.controls.items():
            name = self.names[role]
            if control["kind"] == "press":
                actions.append(f"press {name}")
            else:
                count = 2 if control["kind"] == "binary" else 4
                actions.extend(f"set {name} {v}" for v in range(count))
        return actions


def make_instance(spec, seed):
    if "wave3" in spec.get("params", {}):
        from ratchet.engines.t2_wave3 import Wave3Instance
        return Wave3Instance(spec, seed)
    return Instance(spec, seed)


def solve(spec, seed):
    """Rule-aware policy. Calibration is read from lamps, with no spare actions."""
    if "wave3" in spec.get("params", {}):
        from ratchet.engines.t2_wave3 import solve as solve_wave3
        return solve_wave3(spec, seed)
    m = make_instance(spec, seed)
    actions = []
    style = m.program["style"]

    def do(verb, role="", value=None):
        text = "wait" if verb == "wait" else f"{verb} {m.names[role]}"
        if value is not None:
            text += f" {value}"
        actions.append(text)
        m.step(text)
        if m.dead or (m.done and not m.won):
            raise ValueError(f"Policy failed for {spec['id']}: {text}")

    def calibrate():
        for role in m.program["targets"]:
            lamp = next(k for k, v in m.p["lamps"].items()
                        if v["kind"] == "target" and v["control"] == role)
            desired = LIGHTS.index(m.visible_lamps()[lamp])
            if role in m.program.get("directional_targets", []):
                while m.values[role] != desired:
                    do("set", role, (m.values[role] + 1) % 4)
            elif m.values[role] != desired:
                do("set", role, desired)

    if style == "sample":
        do("press", "mode")
    if style == "direction":
        do("set", "guard", 1)
    for index in range(m.rounds):
        if style in ("charge", "edges"):
            do("press", "load")
        if style == "combination":
            lamps = m.visible_lamps()
            if lamps["lm"] != lamps["want"]:
                do("press", "mode")
        calibrate()
        if style in ("sample", "banks"):
            do("press", "sample")
            if style == "sample":
                do("press", "confirm")
        if style == "paired":
            do("press", "pair")
        if style == "window":
            do("press", "arm")
            do("wait")
        if style == "direction":
            do("press", "confirm")
        if style == "ordered":
            do("press", ("first", "second", "third", "fourth")[index])
            for settling in range(3):
                if index == 2 and settling == 0:
                    do("press", "relief")
                else:
                    do("wait")
        elif style == "banks":
            do("press", "left" if index % 2 == 0 else "right")
            do("wait")
        elif style in ("edges", "release"):
            do("set", "run", 1)
            if index < m.rounds - 1:
                if style == "release":
                    do("press", "release")
                    do("press", "relief")
                else:
                    do("set", "run", 0)
        else:
            do("press", "run")
    if not m.won:
        raise ValueError(f"Policy did not complete {spec['id']}")
    return actions


def ideal_learner(actions_help):
    """Wave3 public-observation learner; see docs/engines/LABELS.md."""
    from ratchet.engines.t2_labels import ideal_learner as factory
    return factory(actions_help)


def note_follower(note_text, actions_help):
    """Wave3 sentence parser and public-screen policy."""
    from ratchet.engines.t2_labels import note_follower as factory
    return factory(note_text, actions_help)
