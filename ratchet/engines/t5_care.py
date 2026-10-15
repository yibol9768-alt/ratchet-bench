"""Composable, deterministic care systems. See docs/engines/T5.md."""

import random

from ratchet.core import Instance as CoreInstance, skin_names


MECHANICS = (
    "saturation", "delayed_effect", "mutual_inhibition", "periodic_rhythm",
    "threshold_transition", "cumulative_toxicity", "recovery_period",
    "resource_competition", "substitution", "lethal_overdose",
    "observation_lag", "stage_change",
    "reserve_transfer", "closed_recharge", "timed_uptake", "reserve_inversion",
    "gate_exchange", "acclimation", "growth_erosion", "paired_growth",
)


class Instance(CoreInstance):
    """Two or three bodies, each with reserve a, growth b, and optionally load c.

    Tick order: command, arrivals, threshold crossing, bounds, load recovery,
    rhythmic drain, growth, bounds, history. Arrival times and recovery times
    refer to the displayed clock, including the tick spent issuing a command.
    """

    def __init__(self, spec, seed):
        super().__init__(spec["life"])
        self.spec = spec
        self.params = spec.get("params", {})
        self.explain = self.params.get("explain", False)
        self._ending = self._rejection = None
        self.mechanics = frozenset(spec["mechanics"])
        unknown = self.mechanics.difference(MECHANICS)
        if unknown:
            raise ValueError(f"Unknown T5 mechanics: {sorted(unknown)}")
        self.n = self.params.get("bodies", 2)
        if not 2 <= self.n <= 3:
            raise ValueError("T5 requires two or three bodies")
        nr = self.params.get("resources", self.n)
        names = skin_names(self.params.get("skin_seed", 51001), self.n + nr)
        skin = spec.get("skin", {})
        self.bodies = [skin.get(f"body{i}", names[i]) for i in range(self.n)]
        self.resources = [skin.get(f"resource{i}", names[self.n + i]) for i in range(nr)]
        rng = random.Random(seed)
        initial = self.params.get("initial", {})
        self.a = [rng.randint(*initial.get("a", [4, 6])) for _ in range(self.n)]
        if "sum_min" in initial:
            if initial["sum_min"] > self.n * initial.get("a", [4, 6])[1]:
                raise ValueError("Initial reserve sum cannot be reached")
            while sum(self.a) < initial["sum_min"]:
                self.a = [rng.randint(*initial.get("a", [4, 6])) for _ in range(self.n)]
        self.b = [rng.randint(*initial.get("b", [0, 0])) for _ in range(self.n)]
        if initial.get("one_b_zero"):
            self.b[rng.randrange(self.n)] = 0
        self.c = [rng.randint(*initial.get("c", [0, 0])) for _ in range(self.n)]
        self.opened = [True] * self.n
        if initial.get("one_closed", True):
            self.opened[rng.randrange(self.n)] = False
        # Active reserves can start farther from the drift boundary without
        # collapsing the unattended body's instance-to-instance variation.
        if "open_a" in initial:
            for i in range(self.n):
                if self.opened[i]:
                    self.a[i] = rng.randint(*initial["open_a"])
        self.time = 0
        # Cycle phases independently of reserve sampling: contiguous instance
        # seeds cover the whole rhythm rather than clustering by chance.
        self.period = (self.cfg("periodic_rhythm").get("period", 2) if self.has("periodic_rhythm")
                       else self.cfg("timed_uptake").get("period", 2) if self.has("timed_uptake") else 0)
        self.phase = seed % self.period if self.period else 0
        self.ready = [0] * self.n
        self.settled = [0] * self.n
        self.pending = []  # (arrival time, resource index, quantity)
        self.threshold_high = [a >= self.cfg("threshold_transition").get("threshold", 6) for a in self.a]
        self.history = [self._quantities()]
        self.stage_thresholds = self.params.get("stages", [1, 3, 5, 7, 9])
        self._actions = ([f"add {r} {q}" for r in self.resources for q in self.params.get("quantities", [1, 2, 3])]
                         + [f"{verb} {body}" for verb in ("open", "close") for body in self.bodies] + ["wait"])
        self._commands = {action: self._parse(action) for action in self._actions}

    def has(self, name):
        return name in self.mechanics

    def cfg(self, name):
        return self.params.get(name, {})

    def explains(self, mechanism):
        return self.explain is True or (isinstance(self.explain, list)
                                        and mechanism in self.explain)

    def _note(self, mechanism, reason, ending=False):
        field = "_ending" if ending else "_rejection"
        if getattr(self, field) is None:
            setattr(self, field, (mechanism, reason))

    def _feedback(self, text, cause):
        if cause and self.explains(cause[0]):
            return f"{text} ({cause[1]})"
        return text

    def _quantities(self):
        return tuple(zip(self.a, self.b, self.c))

    def _parse(self, action):
        parts = action.split()
        if parts == ["wait"]:
            return ("wait",)
        if len(parts) == 2 and parts[0] in ("open", "close") and parts[1] in self.bodies:
            return parts[0], self.bodies.index(parts[1])
        if len(parts) == 3 and parts[0] == "add" and parts[1] in self.resources:
            # Exact decimal syntax; legal_actions enumerates the whole domain.
            quantities = self.params.get("quantities", [1, 2, 3])
            if parts[2] in [str(q) for q in quantities]:
                return "add", self.resources.index(parts[1]), int(parts[2])
        return None

    def _allocation(self, resource, quantity):
        allocation = [0] * self.n
        if self.has("resource_competition"):
            candidates = [i for i in range(self.n) if self.opened[i]]
            # Each unit goes to the currently lowest open reserve. Ties use
            # screen row order. This conserves the shared resource exactly.
            for _ in range(quantity):
                if candidates:
                    i = min(candidates, key=lambda j: (self.a[j] + allocation[j], j))
                    allocation[i] += 1
        else:
            target = self.params.get("targets", list(range(len(self.resources))))[resource]
            if self.has("substitution"):
                rule = self.cfg("substitution").get("resources", {}).get(str(resource))
                if rule:
                    target = rule["target"]
                    quantity = quantity * rule.get("numerator", 1) // rule.get("denominator", 1)
            if self.opened[target] or not self.params.get("dose_requires_open", True):
                allocation[target] = quantity
        return allocation

    def _deliver(self, resource, quantity, dosed):
        if self.has("timed_uptake") and self.phase != self.cfg("timed_uptake").get("phase", 1):
            self._note("timed_uptake", f"{self.resources[resource]} needs phase {self.cfg('timed_uptake').get('phase', 1)}")
            return
        allocation = self._allocation(resource, quantity)
        if not any(allocation):
            mechanism = "resource_competition" if self.has("resource_competition") else "substitution" if self.has("substitution") else "uptake"
            self._note(mechanism, f"{self.resources[resource]} has no open recipient" if not any(self.opened)
                       else f"{self.resources[resource]} supplies no units to an open recipient")
        inhibition = self.cfg("mutual_inhibition").get("amount", 1)
        delta = allocation[:]
        if self.has("reserve_inversion"):
            delta = [-amount for amount in allocation]
        if self.has("reserve_transfer"):
            donors = self.cfg("reserve_transfer").get("donors", [1, 0])
            for i, amount in enumerate(allocation):
                delta[donors[i]] -= amount
        for i, amount in enumerate(allocation):
            if amount <= 0:
                continue
            dosed[i] = True
            if self.has("mutual_inhibition"):
                for j in range(self.n):
                    if i != j and self.opened[j]:
                        delta[j] -= inhibition
            if self.has("cumulative_toxicity"):
                self.c[i] += amount * self.cfg("cumulative_toxicity").get("per_unit", 1)
            if self.has("recovery_period"):
                self.ready[i] = self.time + self.cfg("recovery_period").get("ticks", 2)
        for i in range(self.n):
            self.a[i] += delta[i]
            if self.has("saturation") and allocation[i] > 0:
                self.a[i] = min(self.a[i], self.cfg("saturation").get("cap", 7))

    def _bounds(self, mechanism="reserve_bounds"):
        upper = self.cfg("lethal_overdose").get("limit", 9) if self.has("lethal_overdose") else 9
        breached = next((i for i, a in enumerate(self.a) if a <= 0 or a > upper), None)
        if breached is not None:
            if not self.dead:
                owner = "lethal_overdose" if self.a[breached] > upper and self.has("lethal_overdose") else mechanism
                self._note(owner, f"{self.bodies[breached]} a left 1..{upper}", ending=True)
            self.dead = True
        if self.has("cumulative_toxicity") and any(c > self.cfg("cumulative_toxicity").get("limit", 6) for c in self.c):
            if not self.dead:
                i = next(i for i, c in enumerate(self.c) if c > self.cfg("cumulative_toxicity").get("limit", 6))
                self._note("cumulative_toxicity", f"{self.bodies[i]} c passed {self.cfg('cumulative_toxicity').get('limit', 6)}", ending=True)
            self.dead = True

    def _growth_rules(self):
        band = self.params.get("growth_band", [3, 6])
        cost = self.params.get("growth_cost", 0)
        if self.has("stage_change") and min(self.b) >= self.cfg("stage_change").get("at_growth", 5):
            band = self.cfg("stage_change").get("growth_band", [4, 7])
            cost = self.cfg("stage_change").get("growth_cost", cost)
        return band, cost

    def _apply(self, action):
        self._ending = self._rejection = None
        command = self._commands.get(action) if action in self._commands else self._parse(action)
        self.time += 1
        dosed = [False] * self.n
        if self.period:
            self.phase = (self.phase + 1) % self.period
        if command:
            if command[0] in ("open", "close"):
                i = command[1]
                opening = command[0] == "open"
                if opening != self.opened[i] and self.has("gate_exchange"):
                    amount = self.cfg("gate_exchange").get("amount", 1)
                    self.a[i] -= amount
                    self.a[(i + 1) % self.n] += amount
                    self._bounds("gate_exchange")
                self.opened[i] = opening
            elif command[0] == "add":
                _, resource, quantity = command
                dose_limit = self.cfg("lethal_overdose").get("dose_limit")
                if self.has("lethal_overdose") and dose_limit is not None and quantity > dose_limit:
                    self._note("lethal_overdose", f"{self.resources[resource]} quantity {quantity} passed {dose_limit}", ending=True)
                    self.dead = True
                else:
                    delay = self.cfg("delayed_effect").get("ticks", 2) if self.has("delayed_effect") else 0
                    self.pending.append((self.time + delay, resource, quantity))
        arrivals = [p for p in self.pending if p[0] <= self.time]
        self.pending = [p for p in self.pending if p[0] > self.time]
        for _, resource, quantity in arrivals:
            if not self.dead:
                self._deliver(resource, quantity, dosed)
                # Separate arrivals cannot conceal a temporary boundary breach.
                mechanism = next((m for m in ("reserve_transfer", "reserve_inversion", "mutual_inhibition", "lethal_overdose") if self.has(m)), "reserve_bounds")
                self._bounds(mechanism)
        if self.has("threshold_transition") and not self.dead:
            cfg = self.cfg("threshold_transition")
            for i in range(self.n):
                high = self.a[i] >= cfg.get("threshold", 6)
                if high and not self.threshold_high[i]:
                    self.a[i] += cfg.get("jump", 1)
                self.threshold_high[i] = high
        self._bounds("threshold_transition" if self.has("threshold_transition") else "reserve_bounds")
        if not self.dead:
            if self.has("closed_recharge"):
                cfg = self.cfg("closed_recharge")
                for i in range(self.n):
                    if not self.opened[i]:
                        if self.a[i] < cfg.get("cap", 6):
                            self.a[i] = min(cfg.get("cap", 6), self.a[i] + cfg.get("amount", 1))
            if self.has("cumulative_toxicity"):
                decay = self.cfg("cumulative_toxicity").get("decay", 1)
                for i in range(self.n):
                    if not dosed[i]:
                        self.c[i] = max(0, self.c[i] - decay)
            beat = not self.has("periodic_rhythm") or self.phase == self.cfg("periodic_rhythm").get("active_phase", 0)
            grew = [False] * self.n
            (lo, hi), cost = self._growth_rules()
            if beat:
                drain = self.cfg("periodic_rhythm").get("drain", 1) if self.has("periodic_rhythm") else self.params.get("drain", 0)
                self.a = [a - drain if self.opened[i] else a for i, a in enumerate(self.a)]
                self._bounds("periodic_rhythm" if self.has("periodic_rhythm") else "reserve_bounds")
            for i in range(self.n):
                if self.has("acclimation"):
                    ticks = self.cfg("acclimation").get("ticks", 2)
                    self.settled[i] = min(ticks, self.settled[i] + 1) if self.opened[i] and lo <= self.a[i] <= hi else 0
            if beat and not self.dead:
                eligible = [self.opened[i] and self.time >= self.ready[i] and lo <= self.a[i] <= hi
                            and self.b[i] < self.stage_thresholds[-1]
                            and (not self.has("acclimation") or self.settled[i] >= self.cfg("acclimation").get("ticks", 2))
                            for i in range(self.n)]
                if self.has("paired_growth"):
                    gap = self.cfg("paired_growth").get("gap", 0)
                    if gap == 0:
                        eligible = [all(eligible)] * self.n
                    else:
                        eligible = [eligible[i] and self.b[i] < min(self.b) + gap for i in range(self.n)]
                for i in range(self.n):
                    if eligible[i]:
                        self.a[i] -= cost
                        self.b[i] += 1
                        grew[i] = True
                self._bounds("stage_change" if self.has("stage_change") else "growth_cost")
            if self.has("growth_erosion") and (beat or not self.cfg("growth_erosion").get("on_beat", False)):
                loss = self.cfg("growth_erosion").get("loss", 1)
                for i in range(self.n):
                    completed = (self.cfg("growth_erosion").get("preserve_completed", False)
                                 and self.b[i] >= self.stage_thresholds[-1])
                    if not grew[i] and not completed:
                        self.b[i] = max(0, self.b[i] - loss)
            self._bounds()
        if not self.dead and min(self.b) >= self.stage_thresholds[-1]:
            self.won = True
        self.history.append(self._quantities())
        if self.dead:
            return self._feedback("everything stops", self._ending)
        if self.won:
            return "all marks lit"
        return None if command is None else self._feedback("something shifts", self._rejection)

    def _state_text(self):
        clock = f"time: {self.time}"
        if self.period:
            clock += f"   ~: {self.phase}/{self.period}"
        lag = self.cfg("observation_lag").get("ticks", 1) if self.has("observation_lag") else 0
        shown = self.history[max(0, len(self.history) - 1 - lag)]
        lines = [clock]
        for i, (a, b, c) in enumerate(shown):
            # The physical gauges have a 0..9 scale, including the final
            # observation of a boundary breach. Internal values are not clipped.
            a, b, c = (max(0, min(9, value)) for value in (a, b, c))
            values = f"a={a} b={b}"
            if self.has("cumulative_toxicity"):
                values += f" c={c}"
            lines.append(f"{self.bodies[i]}: {values} [{'+' if self.opened[i] else '-'}]")
        lines.append("resources: " + ", ".join(self.resources))
        if self.pending:
            lines.append("... " + "; ".join(f"{self.resources[r]} {q} @{t}" for t, r, q in self.pending))
        return "\n".join(lines)

    def _progress(self):
        return min(4, sum(min(self.b) >= t for t in self.stage_thresholds))

    def legal_actions(self):
        return self._actions[:]

    def _clone(self):
        other = object.__new__(Instance)
        other.__dict__ = self.__dict__.copy()
        for field in ("a", "b", "c", "opened", "ready", "settled", "pending", "threshold_high", "history"):
            setattr(other, field, getattr(self, field)[:])
        return other

    def _search_state(self):
        return (tuple(self.a), tuple(self.b), tuple(self.c), tuple(self.opened), self.phase,
                tuple(max(0, t - self.time) for t in self.ready),
                tuple((t - self.time, r, q) for t, r, q in self.pending), tuple(self.threshold_high), tuple(self.settled))


def make_instance(spec, seed):
    return Instance(spec, seed)


def solve(spec, seed):
    """Knowledge-based beam search, expanding in increasing elapsed time.

    Growth and viable reserves guide pruning; no target action sequence or
    seed-specific route is stored. The first successful depth is returned.
    """
    start = make_instance(spec, seed)
    frontier = [(start, [])]
    width = spec.get("params", {}).get("solver_width", 400)
    visited = {start._search_state()}

    def rank(item):
        inst, _ = item
        (lo, hi), _ = inst._growth_rules()
        # Priority is balanced growth, followed by capacity for the next bout.
        projected = inst.a[:]
        for _, resource, quantity in inst.pending:
            amounts = inst._allocation(resource, quantity)
            for i, amount in enumerate(amounts):
                projected[i] += amount
                if amount and inst.has("mutual_inhibition"):
                    for j in range(inst.n):
                        if i != j and inst.opened[j]:
                            projected[j] -= inst.cfg("mutual_inhibition").get("amount", 1)
        viability = sum(min(a - lo, hi - a) for a in projected)
        return (min(inst.b), sum(inst.b), sum(inst.opened), viability,
                -sum(max(0, t - inst.time) for t in inst.ready), -sum(inst.c))

    for _ in range(start.life):
        candidates = {}
        for inst, path in frontier:
            for action in inst.legal_actions():
                nxt = inst._clone()
                nxt.step(action)
                if nxt.won:
                    return path + [action]
                if nxt.done:
                    continue
                state = nxt._search_state()
                if state not in visited and state not in candidates:
                    candidates[state] = (nxt, path + [action])
        frontier = sorted(candidates.values(), key=rank, reverse=True)[:width]
        visited.update(inst._search_state() for inst, _ in frontier)
        if not frontier:
            break
    raise ValueError(f"No solution found for {spec.get('id', 'T5')} seed {seed}")
