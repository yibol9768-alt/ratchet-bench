"""Public-text policies, deliberately isolated from instance and solver code.

The learner's prior is the documented pilot panel family, not world parameters.
It discovers repetition lengths by watching lamps and guesses selector values.
"""
from collections import deque
import re


def screen(text):
    panel = re.findall(r"^  (\w+) \[(press|0-1|0-3)\] ([0-3])$", text, re.M)
    lamps = dict(re.findall(r"^  (\w+) (off|dim|bright|blink)$", text, re.M))
    return panel, {n: int(v) for n, _, v in panel}, lamps


class NoteFollower:
    def __init__(self, note):
        self.rules = []
        self.queue = deque()
        patterns = [
            r"When (\w+) is dim, match (\w+) to (\w+) three times\.",
            r"When (\w+) is dim, set (\w+) to ([01])\.",
            r"When (\w+) is dim, press (\w+) before (\w+)\.",
            r"When (\w+) is dim, wait twice in succession\.",
            r"When (\w+) is dim, set (\w+) to ([01]) and (\w+) to ([0-3]) before pressing (\w+) twice, or it stops\.",
        ]
        # Exact sentence grammar, with no world ID, role table or implied rules.
        for sentence in re.findall(r"[^.]+\.", note):
            for kind, pattern in enumerate(patterns):
                match = re.fullmatch(pattern, sentence.strip())
                if match:
                    self.rules.append((kind, match.groups()))
                    break
    def action(self, observation):
        if self.queue:
            return self.queue.popleft()
        _, values, lamps = screen(observation)
        for kind, args in self.rules:
            if lamps.get(args[0]) != "dim":
                continue
            if kind == 0:
                _, dial, reference = args
                return f"set {dial} {values[reference]}"
            if kind == 1:
                _, dial, value = args
                return f"set {dial} {value}"
            if kind == 2:
                _, opener, closer = args
                self.queue.append(f"press {closer}")
                return f"press {opener}"
            if kind == 3:
                self.queue.append("wait")
                return "wait"
            _, bit, bvalue, dial, dvalue, probe = args
            self.queue.extend((f"set {dial} {dvalue}", f"press {probe}", f"press {probe}"))
            return f"set {bit} {bvalue}"
        return None


def note_follower(note_text, actions_help):
    if note_text.lstrip().startswith(("Press ", "First set ")):
        from ratchet.engines.t2_labels_v2 import note_follower as updated_follower
        return updated_follower(note_text, actions_help)
    return NoteFollower(note_text)


class IdealLearner:
    """Adaptive testing over a public family prior; no access to world objects.

    Panel order is public. The family prior associates the eight control slots
    with a reference tracker, a bit, two pulse buttons, two selectors and a probe.
    True counts and selector settings are NOT in the prior. The named lamps
    show which test can currently be tried and when it succeeds.
    """
    def __init__(self):
        self.remaining = set(range(8))
        self.offset = None
        self.history = []
        self.queue = deque()

    def start_life(self, observation):
        self.queue.clear()
        self.history = []
        panel, values, lamps = screen(observation)
        if len(panel) != 8 or len(lamps) != 5:
            raise ValueError("The T2 learner supports the documented wave3 panel family only")
        self.names = [n for n, _, _ in panel]
        self.lamps = list(lamps)
        if self.offset is None:
            self.offset = (4 * values[self.names[0]] + values[self.names[1]]) % 8
        self.trial = min(self.remaining, key=lambda i: (i - self.offset) % 8)

    def action(self, observation):
        if self.queue:
            return self.queue.popleft()
        _, values, lamps = screen(observation)
        r, dial, rise, opener, closer, bit, choice, probe = self.names
        a, b, c, d, e = (lamps[n] for n in self.lamps)
        if a == "dim":
            return f"set {rise} 1"
        if b == "dim":
            return f"set {dial} {values[r]}"
        if c == "dim":
            return f"press {opener}"
        if c == "blink":
            return f"press {closer}"
        if d in ("dim", "blink"):
            return "wait"
        if e == "dim":
            self.queue.extend((f"set {choice} {self.trial % 4}", f"press {probe}", f"press {probe}"))
            return f"set {bit} {self.trial // 4}"
        return None

    def observe_transition(self, before, action, after):
        self.history.append((before, action, after))

    def end_life(self, observation):
        # Even successful/terminal screens go through the same evidence filter.
        self.remaining.intersection_update(int(i) for i in self.candidates(self.history))
        if not self.remaining:
            raise ValueError("Inconsistent learner hypotheses")

    def candidates(self, transcript):
        """Every selector hypothesis consistent with the public transcript.

        This is a marginal over the selector family. Other module rules have no
        selector-dependent outcomes, so their observations cannot remove one.
        A changed selector on the arming press is a directly observed reveal.
        A live evaluation selects one hypothesis; a stopped evaluation removes
        one. Not suppressing successful trials is essential for honest L2.
        """
        remaining = set(range(8))
        if not transcript:
            return frozenset(str(i) for i in remaining)
        panel, _, _ = screen(transcript[0][0])
        names = [n for n, _, _ in panel]
        bit, choice, probe = names[5:8]
        armed = False
        touched = set()
        for before, action, after in transcript:
            tokens = action.split()
            if len(tokens) == 3 and tokens[0] == "set":
                if (tokens[1] == bit and tokens[2] in ("0", "1")) or (
                        tokens[1] == choice and tokens[2] in ("0", "1", "2", "3")):
                    touched.add(tokens[1])
            if action != f"press {probe}":
                continue
            _, old, old_lamps = screen(before)
            _, new, _ = screen(after)
            if list(old_lamps.values())[-1] == "bright":
                continue  # A completed fuse ignores subsequent presses.
            candidate = old[bit] * 4 + old[choice]
            if not armed:
                armed = True
                if (old[bit], old[choice]) != (new[bit], new[choice]):
                    remaining.intersection_update({new[bit] * 4 + new[choice]})
            elif touched == {bit, choice}:
                if after.endswith("last: everything stops"):
                    remaining.discard(candidate)
                else:
                    remaining.intersection_update({candidate})
        return frozenset(str(i) for i in remaining)


def ideal_learner(actions_help):
    from ratchet.engines.t2_labels_v2 import ideal_learner as updated_learner
    return updated_learner(actions_help)
