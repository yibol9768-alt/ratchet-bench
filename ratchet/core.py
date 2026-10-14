"""Common contract that every theme engine implements. See docs/AUTHORING-SPEC.md.

An engine module exposes two functions:
    make_instance(spec: dict, seed: int) -> Instance
    solve(spec: dict, seed: int) -> list[str]      # a winning action list, using full knowledge
"""
import importlib
import json
import os
import random

ENGINES = {
    "T1": "ratchet.engines.t1_grid",
    "T2": "ratchet.engines.t2_machine",
    "T3": "ratchet.engines.t3_craft",
    "T4": "ratchet.engines.t4_tool",
    "T5": "ratchet.engines.t5_care",
    "T6": "ratchet.engines.t6_trade",
}
MARKS = 5
INVALID = "not understood"


class Instance:
    """One playable instance of a world. Engines subclass this and fill in the four hooks."""

    def __init__(self, life):
        self.life = life
        self.moves_used = 0
        self.dead = False
        self.won = False
        self.best = 0
        self.last = "-"

    # --- hooks for engines ---------------------------------------------------
    def _apply(self, action):
        """Apply one action. Return a short neutral feedback string, or None if the action is malformed.
        Set self.dead / self.won here when they happen."""
        raise NotImplementedError

    def _state_text(self):
        """What the player sees of the world right now (no marks line, no feedback line)."""
        raise NotImplementedError

    def _progress(self):
        """Current milestone, 0..4. (5 is reserved for a win and set by the base class.)"""
        raise NotImplementedError

    def legal_actions(self):
        """Every well-formed action available now, for the random-policy checks."""
        raise NotImplementedError

    # --- common behaviour ----------------------------------------------------
    @property
    def done(self):
        return self.dead or self.won or self.moves_used >= self.life

    def step(self, action):
        """One move. A malformed action still costs a move."""
        if self.done:
            return
        feedback = self._apply(str(action).strip())
        self.moves_used += 1
        self.last = INVALID if feedback is None else feedback
        self.best = max(self.best, MARKS if self.won else min(self._progress(), MARKS - 1))

    def observe(self):
        marks = "●" * self.best + "○" * (MARKS - self.best)
        return f"{self._state_text()}\nmarks: {marks}   moves left: {self.life - self.moves_used}\nlast: {self.last}"


class World:
    def __init__(self, path):
        self.path = path
        self.spec = json.load(open(os.path.join(path, "world.json"), encoding="utf-8"))
        self.facts = json.load(open(os.path.join(path, "facts.json"), encoding="utf-8"))
        self.oracle_note = open(os.path.join(path, "oracle_note.txt"), encoding="utf-8").read().strip()
        self.id = self.spec["id"]
        self.theme = self.spec["theme"]
        self.life = self.spec["life"]
        self.actions_help = self.spec["actions_help"]
        self.seeds = self.spec["instances"]
        self.engine = importlib.import_module(ENGINES[self.theme])

    @property
    def n_instances(self):
        return len(self.seeds)

    def instance(self, k):
        return self.engine.make_instance(self.spec, self.seeds[k])

    def solve(self, k):
        return self.engine.solve(self.spec, self.seeds[k])


def load_world(path):
    return World(path)


_CONS = "bdfgklmnprstvz"
_VOWS = "aeiou"


def skin_names(seed, n, taken=()):
    """n distinct neutral pseudo-words (e.g. 'vork', 'tamu') that carry no meaning."""
    rng = random.Random(seed)
    out, seen = [], set(taken)
    while len(out) < n:
        w = rng.choice(_CONS) + rng.choice(_VOWS) + rng.choice(_CONS) + rng.choice(_VOWS + _CONS)
        if w not in seen:
            seen.add(w)
            out.append(w)
    return out
