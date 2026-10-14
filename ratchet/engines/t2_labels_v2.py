"""v0.2 policies. Inputs are note text, public screens and own action history.

No imports from core, instance modules, world files or solvers. The calibrated
panel family and its measurement protocol form the documented learner prior.
"""
from collections import deque
from itertools import product
import re


def screen(observation):
    panel = re.findall(r"^  (\w+) \[(press|0-1|0-3)\] ([0-3])$", observation, re.M)
    values = {name: int(value) for name, _, value in panel}
    lamps = dict(re.findall(r"^  (\w+) (off|dim|bright|blink)$", observation, re.M))
    marks = re.search(r"marks: ([●○]+)", observation)
    left = re.search(r"moves left: (\d+)", observation)
    return panel, values, lamps, marks.group(1).count("●"), int(left.group(1))


class NoteFollower:
    def __init__(self, note):
        self.rules = deque()
        self.queue = deque()
        self.expected = None
        self.stopped = False
        ordinary = r"Press (\w+), (?:set|match) (\w+) to (\w+), (wait once, )?and press (\w+)\."
        cyclic = r"Press (\w+), set (\w+) to (\w+) plus one modulo four, and press (\w+)\."
        selector = r"First set (\w+) to ([01]) and (\w+) to ([0-3]), then press (\w+) twice; other pairs stop it\."
        for sentence in re.findall(r"[^.]+\.", note):
            text = sentence.strip()
            match = re.fullmatch(ordinary, text)
            if match:
                button, dial, reference, waiting, run = match.groups()
                self.rules.append(("module", button, dial, reference, int(bool(waiting)), run, 0))
                continue
            match = re.fullmatch(cyclic, text)
            if match:
                button, dial, reference, run = match.groups()
                self.rules.append(("module", button, dial, reference, 0, run, 1))
                continue
            match = re.fullmatch(selector, text)
            if match:
                self.rules.append(("selector", *match.groups()))
            else:
                self.rules.append(("unknown",))

    def action(self, observation):
        if self.stopped:
            return None
        _, values, _, marks, _ = screen(observation)
        if not self.queue:
            if self.expected is not None and marks < self.expected:
                self.stopped = True
                return None
            self.expected = None
            if not self.rules:
                self.stopped = True
                return None
            rule = self.rules.popleft()
            self.expected = marks + 1
            if rule[0] == "module":
                _, button, dial, reference, gap, run, offset = rule
                self.queue.append(f"press {button}")
                self.queue.append((dial, reference, offset))
                self.queue.extend(["wait"] * gap)
                self.queue.append(f"press {run}")
            elif rule[0] == "selector":
                _, bit, bit_value, dial, dial_value, run = rule
                self.queue.extend((f"set {bit} {bit_value}", f"set {dial} {dial_value}",
                                   f"press {run}", f"press {run}"))
            else:
                self.stopped = True
                return None
        action = self.queue.popleft()
        if isinstance(action, tuple):
            dial, reference, offset = action
            return f"set {dial} {(values[reference] + offset) % 4}"
        return action


def note_follower(note_text, actions_help):
    return NoteFollower(note_text)


class ProbePolicy:
    def __init__(self, observation, candidate, module=0):
        panel, _, _, _, _ = screen(observation)
        names = [row[0] for row in panel]
        self.queue = deque((f"set {names[6]} {candidate // 4}",
                            f"set {names[5]} {candidate % 4}",
                            f"press {names[module]}", f"press {names[module]}",
                            *(["wait"] * 11)))

    def action(self, observation):
        return self.queue.popleft() if self.queue else None


class IdealLearner:
    def __init__(self):
        self.remaining = set(range(8))
        self.known = {}
        self.offset = None
        self.history = []
        self.queue = deque()

    def start_life(self, observation):
        panel, values, lamps, _, _ = screen(observation)
        if len(panel) != 8 or len(lamps) != 5:
            raise ValueError("Unsupported v0.2 T2 panel")
        self.names = [row[0] for row in panel]
        self.lamps = list(lamps)
        if self.offset is None:
            self.offset = 2 * values[self.names[4]] + values[self.names[6]]
        self.trial = min(self.remaining, key=lambda value: (value - self.offset) % 8)
        self.history = []
        self.queue.clear()

    def action(self, observation):
        panel, values, lamps, _, left = screen(observation)
        if self.queue:
            action = self.queue.popleft()
            if isinstance(action, tuple):
                _, i = action
                mapping, _ = self.known[i]
                return f"set {self.names[5]} {mapping[values[self.names[4]]]}"
            return action
        # Use settled rules in module order, and measure the next unknown rule.
        for i in range(4):
            if lamps[self.lamps[i]] == "bright":
                continue
            if i not in self.known:
                if left < 15:
                    return None  # No full calibration cycle fits in this life.
                probe = ProbePolicy(observation, self.trial, i)
                self.queue.extend(probe.queue)
            else:
                _, gap = self.known[i]
                if left < 3 + gap:
                    return None
                self.queue.extend((f"press {self.names[i]}", ("copy", i),
                                   *(["wait"] * gap), f"press {self.names[7]}"))
            return self.action(observation)
        if left < 4:
            return None
        # With four module rules settled, a fifth-module attempt is also the
        # next candidate test. A known hit is reused, never another candidate.
        self.queue.extend((f"set {self.names[6]} {self.trial // 4}",
                           f"set {self.names[5]} {self.trial % 4}",
                           f"press {self.names[7]}", f"press {self.names[7]}"))
        return self.action(observation)

    def observe_transition(self, before, action, after):
        self.history.append((before, action, after))
        info = self.information(tuple(self.history))
        self.remaining.intersection_update(int(value) for value in info["candidates"])
        if not self.remaining:
            raise ValueError("Inconsistent selector evidence")
        if len(self.remaining) == 1:
            self.trial = next(iter(self.remaining))
        data = self.measurements(self.history)
        for i, button in enumerate(self.names[:4]):
            samples = data.get(button, {})
            if len(samples) == 4:
                mapping = tuple(samples[x][0] for x in range(4))
                gaps = {samples[x][1] for x in range(4)}
                if len(gaps) != 1:
                    raise ValueError("Inconsistent uniform timing threshold")
                self.known[i] = (mapping, gaps.pop())

    def end_life(self, observation):
        pass  # All evidence, including terminal frames, is processed immediately.

    def critical_hypotheses(self, observation):
        return frozenset(str(value) for value in range(8))

    def information(self, transcript):
        prior = set(str(value) for value in range(8))
        if not transcript:
            return {"candidates": frozenset(prior), "tested": 0, "excluded": 0, "data_points": 0}
        # The public irreversible ledger contains every evaluation to date.
        outcomes = re.findall(r"^trial: \w+/\w+ ([01]):([0-3]) (off|bright)$", transcript[-1][2], re.M)
        failures = set()
        for a, b, light in outcomes:
            candidate = str(4 * int(a) + int(b))
            if light == "bright":
                prior.intersection_update({candidate})
            else:
                failures.add(candidate)
                prior.discard(candidate)
        return {"candidates": frozenset(prior), "tested": len(outcomes),
                "excluded": len(failures), "data_points": 0}

    @staticmethod
    def measurements(transcript):
        result = {}
        for _, _, observation in transcript:
            for button, x, y, early in re.findall(
                    r"^  (\w+) ([0-3])>([0-3]) (dim|bright)/bright$", observation, re.M):
                result.setdefault(button, {})[int(x)] = (int(y), int(early == "dim"))
        return result

    def rule_hypotheses(self, rule_id, transcript):
        index = int(rule_id.removeprefix("F")) - 1
        if index == 4:
            return self.information(transcript)["candidates"]
        if not 0 <= index < 4 or not transcript:
            raise ValueError("Invalid rule/evidence")
        panel, _, _, _, _ = screen(transcript[0][0])
        samples = self.measurements(transcript).get(panel[index][0], {})
        return frozenset("".join(map(str, mapping)) + f"/{gap}"
                         for mapping in product(range(4), repeat=4) for gap in (0, 1)
                         if all(mapping[x] == y and gap == g for x, (y, g) in samples.items()))

    def single_life_witnesses(self, initial_screens, required_ids):
        result = []
        for rule_id in required_ids:
            i = int(rule_id.removeprefix("F")) - 1
            probe = ProbePolicy(initial_screens[0], 0, min(i, 3) if i != 4 else 0)
            result.append({"rule_id": rule_id, "instance": 0, "actions": list(probe.queue)})
        return result

    def probe_policy(self, initial_observation, sample_index):
        # Eight blind, equally represented candidates; no oracle or exclusions.
        return ProbePolicy(initial_observation, sample_index % 8, sample_index % 4)

    def dependency_state(self, observation, rule_id):
        index = int(rule_id.removeprefix("F")) - 1
        panel, values, _, _, _ = screen(observation)
        names = [row[0] for row in panel]
        context = re.search(r"^~: (\d,\d,\d)$", observation, re.M).group(1)
        rows = dict(re.findall(r"(\w+)=([0-3]|-)", observation))
        return {"upstream": rows[names[index - 1]], "context": context,
                "target": values[names[4]]}

    def dependency_witnesses(self, initial_screens, full_traces, chain_rules):
        examples = []
        for rule_id, k in chain_rules:
            if k not in (2, 3, 4):
                continue
            cases = []
            for instance, trace in enumerate(full_traces):
                panel, _, _, _, _ = screen(initial_screens[instance])
                button = panel[k - 1][0]
                for index, (_, action, after) in enumerate(trace):
                    if action == f"press {button}":
                        width = 3 if k == 4 else 2
                        cases.append({"instance": instance,
                                      "prefix": [a for _, a, _ in trace[:index + 1]],
                                      "actions": [a for _, a, _ in trace[index + 1:index + 1 + width]],
                                      "state": self.dependency_state(after, rule_id)})
                        break
            pair = next(((a, b) for a in cases for b in cases
                         if a["instance"] < b["instance"] and a["state"]["context"] == b["state"]["context"]
                         and a["state"]["upstream"] != b["state"]["upstream"]
                         and a["state"]["target"] != b["state"]["target"]), None)
            if pair:
                examples.append({"rule_id": rule_id, "cases": list(pair)})
        return examples


def ideal_learner(actions_help):
    return IdealLearner()
