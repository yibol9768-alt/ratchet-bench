"""Composable hidden recipes; configuration and screen conventions: docs/engines/T3.md."""
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
from itertools import combinations_with_replacement, product
import random

from ratchet.core import Instance as BaseInstance

MECHANICS = (
    "binary_combination", "catalyst", "thermal_product", "order_sensitive",
    "equivalent_substitution", "byproduct", "unstable_item", "capacity_limit",
    "irreversible_degradation", "ratio", "ruinous_combination", "purification",
    "thermal_cycle", "contact_transfer", "recipe_interlock", "charge_consumption",
    "annealing", "batch_completion", "residue_inhibition", "reversible_split",
    "catalyst_regeneration", "encapsulation",
)


@lru_cache(maxsize=None)
def _work_compositions(costs, count, work):
    return tuple(v for v in product(range(count + 1), repeat=len(costs))
                 if sum(v) == count and v[0] >= 1
                 and sum(n * cost for n, cost in zip(v, costs)) == work)


@dataclass
class Unit:
    temperature: str = "ambient"
    passes: int = 0
    born: int = 0
    phase: int = 0
    charges: int = 0
    wrapped: bool = False


class Instance(BaseInstance):
    """Units of a named item are used from left to right, as displayed."""

    def __init__(self, spec, seed):
        super().__init__(spec["life"])
        self.spec = spec
        self.params = spec.get("params", {})
        self.explain = self.params.get("explain", False)
        self._rejection = None
        self.mechanics = set(spec["mechanics"])
        if not self.mechanics <= set(MECHANICS):
            raise ValueError("unknown T3 mechanic")
        self.names = dict(spec["skin"])
        if len(set(self.names.values())) != len(self.names):
            raise ValueError("item names must be distinct")
        self.roles = {name: role for role, name in self.names.items()}
        self.items = {role: [] for role in self.names}
        self.produced = Counter()
        self.stage = 0
        self._initialise(random.Random(seed))

    def _add(self, role, count=1, temperature="ambient", passes=0):
        self.items[role].extend(Unit(temperature, passes, self.moves_used + 1,
                                    charges=self.params.get("charges", {}).get(role, 0))
                                for _ in range(count))

    def _initialise(self, rng):
        for role, units in self.params.get("initial", {}).items():
            if isinstance(units, int):
                self._add(role, units)
            else:
                for unit in units:
                    if isinstance(unit, str):
                        self._add(role, temperature=unit)
                    else:
                        self._add(role, temperature=unit.get("temperature", "ambient"),
                                  passes=unit.get("passes", 0))
        generator = self.params.get("generator", {})
        kind = generator.get("kind")
        if kind == "thermal_batches":
            n = generator["batches"]
            existing = rng.randrange(generator["max_intermediate"] + 1)
            saved = generator["saved_moves"] - existing
            matching = set(rng.sample(range(n), saved))
            temperatures = [("hot" if i % 2 == 0 else "cold")
                            if i in matching else "ambient" for i in range(n)]
            # Existing intermediates precede newly produced units on screen.
            for temperature in temperatures[:existing]:
                self._add(generator["intermediate"], temperature=temperature)
            for temperature in temperatures[existing:]:
                self._add(generator["feed"], temperature=temperature)
            spare = generator["spare"]
            self._add(generator["feed"], spare)
            self._add(generator["partner"], n - existing + spare)
            self._add(generator["catalyst"], generator["catalyst_count"])
        elif kind == "split_stock":
            roles = generator["roles"]
            # Uniformly choose a composition, including mixtures and absent types.
            compositions = list(combinations_with_replacement(range(len(roles)),
                                                               generator["count"]))
            counts = Counter(rng.choice(compositions))
            for index, role in enumerate(roles):
                self._add(role, counts[index])
        elif kind == "workpieces":
            roles, costs, count = generator["roles"], generator["costs"], generator["count"]
            compositions = _work_compositions(tuple(costs), count, generator["work"])
            counts = rng.choice(compositions)
            spares = self.items[roles[0]] if generator.get("spares_last") else []
            if spares:
                self.items[roles[0]] = []
            hot = (set(rng.sample(range(count), generator["hot_units"]))
                   if "hot_units" in generator else None)
            index = 0
            for role, n in zip(roles, counts):
                for _ in range(n):
                    temperature = (("hot" if index in hot else "ambient") if hot is not None
                                   else generator.get("temperature", "ambient"))
                    self._add(role, temperature=temperature)
                    index += 1
            self.items[roles[0]].extend(spares)
        elif kind is not None:
            raise ValueError("unknown initial-state generator")
        for units in self.items.values():
            for unit in units:
                unit.born = 0
                unit.wrapped = "encapsulation" in self.mechanics

    def _pool(self, role):
        if "equivalent_substitution" in self.mechanics:
            for group in self.params.get("equivalents", []):
                if role in group:
                    return [role] + [other for other in group if other != role]
        return [role]

    def _matches(self, actual, expected):
        return actual in self._pool(expected)

    def explains(self, mechanism):
        return self.explain is True or (isinstance(self.explain, list)
                                        and mechanism in self.explain)

    def feedback(self, text, reason, mechanism="binary_combination"):
        return f"{text} ({reason})" if self.explains(mechanism) and reason else text

    def reject(self, reason, mechanism="binary_combination"):
        # Keep the first failed prerequisite even if its mechanism is unlisted.
        if self._rejection is None:
            self._rejection = (reason, mechanism)

    def _plan(self, recipe, operands):
        """Return a non-mutating consumption plan, or None for an unavailable recipe."""
        expected = recipe["inputs"]
        orientations = [operands]
        if not ("order_sensitive" in self.mechanics and recipe.get("ordered", False)):
            orientations.append(operands[::-1])
        for actual in orientations:
            if not all(self._matches(a, e) for a, e in zip(actual, expected)):
                continue
            selected, temperatures, debits, contacts = [], {}, {}, {}
            available = True
            for a, e in zip(actual, expected):
                # A named operand must actually be present, even for a substitution.
                used = {id(unit) for _, unit, _ in selected}
                if not any(id(unit) not in used for unit in self.items[a]):
                    self.reject(f"{self.names[a]} is absent")
                    available = False
                    break
                amount = recipe.get("amounts", {}).get(e, 1) if "ratio" in self.mechanics else 1
                candidates = [(role, unit) for role in self._pool(a)
                              for unit in self.items[role] if id(unit) not in used]
                if "charge_consumption" in self.mechanics and e in recipe.get("charged", []):
                    candidates = [(r, u) for r, u in candidates
                                  if u.charges >= recipe.get("charge_cost", 1)]
                if len(candidates) < amount:
                    if "charge_consumption" in self.mechanics and e in recipe.get("charged", []):
                        self.reject(f"{self.names[a]} needs {recipe.get('charge_cost', 1)} charge", "charge_consumption")
                    else:
                        self.reject(f"this reaction needs {amount} {self.names[a]} units", "ratio")
                    available = False
                    break
                chosen = candidates[:amount]
                condition = recipe.get("temperatures", {}).get(e)
                if ("thermal_product" in self.mechanics and condition and
                        any(unit.temperature != condition for _, unit in chosen)):
                    self.reject(f"{self.names[a]} needs to be {condition}", "thermal_product")
                    available = False
                    break
                charged = "charge_consumption" in self.mechanics and e in recipe.get("charged", [])
                retained = charged or ("catalyst" in self.mechanics and e in recipe.get("catalysts", []))
                if charged:
                    debits.update((id(unit), recipe.get("charge_cost", 1)) for _, unit in chosen)
                contacts[e] = chosen[0][1]
                selected.extend((role, unit, retained) for role, unit in chosen)
                temperatures[e] = chosen[0][1].temperature
            if available and "recipe_interlock" in self.mechanics:
                available = (all(self.items[r] for r in recipe.get("requires", [])) and
                             not any(self.items[r] for r in recipe.get("absent", [])))
                if not available:
                    missing = next((r for r in recipe.get("requires", []) if not self.items[r]), None)
                    if missing:
                        self.reject(f"this reaction needs {self.names[missing]} present", "recipe_interlock")
                    else:
                        present = next(r for r in recipe["absent"] if self.items[r])
                        self.reject(f"this reaction needs no {self.names[present]} remaining", "recipe_interlock")
            if available and "residue_inhibition" in self.mechanics:
                available = not any(self.items[r] for r in recipe.get("inhibitors", []))
                if not available:
                    present = next(r for r in recipe["inhibitors"] if self.items[r])
                    self.reject(f"{self.names[present]} remains and prevents this reaction", "residue_inhibition")
            if available:
                return selected, temperatures, debits, contacts
        return None

    def _remove(self, role, unit):
        # Equal-temperature units remain distinct physical units.
        self.items[role] = [other for other in self.items[role] if other is not unit]

    def _combine(self, operands):
        self._rejection = None
        if "ruinous_combination" in self.mechanics:
            for recipe in self.params.get("ruinous", []):
                plan = self._plan(recipe, operands)
                if plan is not None:
                    if any(unit.wrapped for _, unit, _ in plan[0]):
                        for _, unit, _ in plan[0]:
                            unit.wrapped = False
                        return "something shifts"
                    for role, unit, _ in plan[0]:
                        self._remove(role, unit)
                    self._loss_mechanism = "ruinous_combination"
                    return "something shifts"
        for recipe in self.params.get("recipes", []):
            plan = self._plan(recipe, operands)
            if plan is None:
                continue
            if "contact_transfer" in self.mechanics and recipe.get("contact"):
                target, donor = recipe["contact"]
                units = plan[3]
                if units[target].temperature != units[donor].temperature:
                    units[target].temperature = units[donor].temperature
                    return "something shifts"
            outputs = list(recipe.get("outputs", []))
            if "byproduct" in self.mechanics:
                outputs += recipe.get("byproducts", [])
            used = sum(not retained for _, _, retained in plan[0])
            resulting = sum(map(len, self.items.values())) - used + sum(n for _, n in outputs)
            if ("capacity_limit" in self.mechanics and
                    resulting > self.params["capacity"]):
                return self.feedback("nothing happens", f"this reaction needs space for {resulting} units", "capacity_limit")
            for role, unit, retained in plan[0]:
                if id(unit) in plan[2]:
                    unit.charges -= plan[2][id(unit)]
                elif not retained:
                    self._remove(role, unit)
            temperature = "ambient"
            if "thermal_product" in self.mechanics and recipe.get("inherit_temperature"):
                temperature = plan[1][recipe["inherit_temperature"]]
            for role, count in outputs:
                self._add(role, count, temperature)
                self.produced[role] += count
            return "appears: " + ", ".join(f"{self.names[r]} {n}" for r, n in outputs)
        reason, mechanism = self._rejection or (
            f"{self.names[operands[0]]} with {self.names[operands[1]]} has no reaction",
            "order_sensitive" if "order_sensitive" in self.mechanics else "binary_combination")
        return self.feedback("nothing happens", reason, mechanism)

    def _perform(self, action):
        parts = action.split()
        if (len(parts) == 3 and parts[0] == "combine" and
                all(name in self.roles for name in parts[1:])):
            return self._combine(tuple(self.roles[name] for name in parts[1:]))
        if (len(parts) != 2 or parts[0] not in ("heat", "cool", "drop") or
                parts[1] not in self.roles):
            return None
        verb, role = parts[0], self.roles[parts[1]]
        if not self.items[role]:
            return self.feedback("nothing happens", f"{self.names[role]} is absent")
        unit = self.items[role][0]
        if verb == "drop":
            if unit.wrapped:
                unit.wrapped = False
                return "something shifts"
            self._remove(role, unit)
            return "something shifts"
        split = (self.params.get("splits", {}).get(role)
                 if "reversible_split" in self.mechanics else None)
        if (split and verb == split["action"] and "capacity_limit" in self.mechanics
                and sum(map(len, self.items.values())) - 1 + sum(n for _, n in split["outputs"])
                > self.params["capacity"]):
            return self.feedback("nothing happens", "this separation needs more space", "capacity_limit")
        unit.wrapped = False
        unit.temperature = "hot" if verb == "heat" else "cold"
        if "catalyst_regeneration" in self.mechanics:
            rule = self.params.get("regeneration", {}).get(role)
            if rule and verb == rule["action"]:
                unit.charges = rule["charges"]
        if "reversible_split" in self.mechanics:
            rule = self.params.get("splits", {}).get(role)
            if rule and verb == rule["action"]:
                self._remove(role, unit)
                for target, n in rule["outputs"]:
                    self._add(target, n, unit.temperature)
                    self.produced[target] += n
                return "appears: " + ", ".join(f"{self.names[r]} {n}" for r, n in rule["outputs"])
        for mechanic, field in (("thermal_cycle", "cycles"), ("annealing", "annealing")):
            if mechanic in self.mechanics:
                rule = self.params.get(field, {}).get(role)
                if rule:
                    sequence = rule["actions"]
                    unit.phase = (unit.phase + 1 if verb == sequence[unit.phase]
                                  else int(verb == sequence[0]))
                    if unit.phase == len(sequence):
                        self._remove(role, unit)
                        self._add(rule["product"], temperature=unit.temperature)
                        self.produced[rule["product"]] += 1
                        return f"appears: {self.names[rule['product']]} 1"
        if "irreversible_degradation" in self.mechanics:
            target = self.params.get("degradation", {}).get(role, {}).get(verb)
            if target:
                self._loss_mechanism = "irreversible_degradation"
                self._remove(role, unit)
                self._add(target, temperature=unit.temperature)
                self.produced[target] += 1
                return f"appears: {self.names[target]} 1"
        if "purification" in self.mechanics:
            rule = self.params.get("purification", {}).get(role)
            if rule and verb == rule["action"]:
                unit.passes += 1
                if unit.passes >= rule["passes"]:
                    self._remove(role, unit)
                    self._add(rule["product"], temperature=unit.temperature)
                    self.produced[rule["product"]] += 1
                    return f"appears: {self.names[rule['product']]} 1"
        return "something shifts"

    def _apply(self, action):
        # Material feasibility is shared infrastructure, independent of the
        # selected milestone/quota mechanic. Do not invent a batch-completion
        # cause for a drop: only full explain describes an unnamed constraint.
        self._loss_mechanism = None
        feedback = self._perform(action)
        parts = action.split()
        event = (" ".join(parts) if ((len(parts) == 2 and parts[0] in ("heat", "cool", "drop")
                  and parts[1] in self.roles) or (len(parts) == 3 and parts[0] == "combine"
                  and all(n in self.roles for n in parts[1:]))) else "this move")
        expired = []
        if "unstable_item" in self.mechanics:
            for role, ttl in self.params.get("unstable", {}).items():
                before = len(self.items[role])
                self.items[role] = [unit for unit in self.items[role]
                                    if (self.params.get("unstable_fresh_only") and unit.born == 0)
                                    or self.moves_used + 1 - unit.born < ttl]
                if len(self.items[role]) < before:
                    expired.append(role)
        # Each reserve is a conserved amount of an indispensable ingredient,
        # including its recoverable equivalents in intermediate/final products.
        for reserve in self.params.get("reserves", []):
            total = sum(len(self.items[role]) * weight
                        for role, weight in reserve["weights"].items())
            if total < reserve["minimum"]:
                self.dead = True
                if self.explain:
                    lost = next((r for r in expired if r in reserve["weights"]), None)
                    reason = (f"{self.names[lost]} expired; too little processing material remains" if lost
                              else f"{event} left too little processing material")
                    mechanism = "unstable_item" if lost else self._loss_mechanism
                    if self.explains(mechanism):
                        return self.feedback("everything stops", reason, mechanism)
                return None if feedback is None else "everything stops"
        budget = self.params.get("processing_budget")
        if budget:
            work = sorted(cost for role, cost in budget["costs"].items()
                          for _ in self.items[role])[:budget["target"]]
            supply = sum((unit.charges if budget.get("resource") == "charges" else 1)
                         for role in budget["partners"] for unit in self.items[role])
            if len(work) < budget["target"] or supply < sum(work):
                self.dead = True
                if self.explain:
                    lost = next((r for r in expired if r in budget["partners"]), None)
                    reason = (f"{self.names[lost]} expired; too little processing supply remains" if lost
                              else f"{event} left too little processing supply")
                    mechanism = "unstable_item" if lost else self._loss_mechanism
                    if self.explains(mechanism):
                        return self.feedback("everything stops", reason, mechanism)
                return None if feedback is None else "everything stops"
        milestones = self.params.get("milestone_items", [])
        counts = (self.params.get("milestone_counts", [1] * len(milestones))
                  if "batch_completion" in self.mechanics else [1] * len(milestones))
        if self.stage < len(milestones) and self.produced[milestones[self.stage]] >= counts[self.stage]:
            if ("batch_completion" in self.mechanics and self.stage == 4
                    and len(self.items[milestones[4]]) < counts[4]):
                return feedback
            self.stage += 1
            if self.stage == 5:
                self.won = True
                return None if feedback is None else "all marks lit"
        return feedback

    def _progress(self):
        return min(self.stage, 4)

    def _state_text(self):
        lines = ["inventory (left to right):"]
        for role, name in self.names.items():
            states = []
            for unit in self.items[role]:
                state = unit.temperature
                if unit.wrapped:
                    state += "/wrapped"
                if role in self.params.get("purification", {}) and "purification" in self.mechanics:
                    state += f"/{unit.passes}"
                if role in self.params.get("cycles", {}) or role in self.params.get("annealing", {}):
                    state += f"/phase={unit.phase}"
                if role in self.params.get("charges", {}):
                    state += f"/charge={unit.charges}"
                if (role in self.params.get("unstable", {}) and "unstable_item" in self.mechanics
                        and not (self.params.get("unstable_fresh_only") and unit.born == 0)):
                    state += f"/{max(0, self.params['unstable'][role] - (self.moves_used - unit.born))}"
                states.append(state)
            # Run-length counts retain ordering without making long observations.
            runs = []
            for state in states:
                if runs and runs[-1][0] == state:
                    runs[-1][1] += 1
                else:
                    runs.append([state, 1])
            detail = ", ".join(f"{state} x{count}" for state, count in runs) or "-"
            lines.append(f"{name}: {len(states)} [{detail}]")
        if "capacity_limit" in self.mechanics:
            lines.append(f"space: {sum(map(len, self.items.values()))}/{self.params['capacity']}")
        return "\n".join(lines)

    def legal_actions(self):
        # Absent named items are well-formed operands too: they do nothing.
        names = list(self.roles)
        return ([f"combine {a} {b}" for a in names for b in names] +
                [f"{verb} {name}" for verb in ("heat", "cool", "drop") for name in names])


def make_instance(spec, seed):
    return Instance(spec, seed)


def solve(spec, seed):
    """Construct recipes from visible starting stock; no waiting or filler moves."""
    instance = make_instance(spec, seed)
    names = instance.names
    actions = []

    def act(verb, *roles):
        action = " ".join([verb] + [names[role] for role in roles])
        if instance.done:
            raise ValueError("solver attempted an action after the life ended")
        actions.append(action)
        instance.step(action)
        if instance.dead:
            raise ValueError("solver lost indispensable material")

    plan = instance.params["solution"]
    if plan["kind"] == "thermal_batches":
        for index in range(plan["batches"]):
            if instance.stage == 0 or not instance.items[plan["intermediate"]]:
                act("combine", plan["feed"], plan["partner"])
            temperature = "hot" if index % 2 == 0 else "cold"
            if instance.items[plan["intermediate"]][0].temperature != temperature:
                act("heat" if temperature == "hot" else "cool", plan["intermediate"])
            act("combine", plan["intermediate"], plan["catalyst"])
        for first, second, count in plan["finish"]:
            for _ in range(count):
                act("combine", first, second)
    elif plan["kind"] == "split_stock":
        for product in plan["products"]:
            role = next(role for role in plan["roles"] if instance.items[role])
            if product == plan["forward_product"]:
                act("combine", role, plan["partner"])
            else:
                act("combine", plan["partner"], role)
        for first, second, count in plan["finish"]:
            for _ in range(count):
                act("combine", first, second)
    elif plan["kind"] == "workpieces":
        roles, target = plan["roles"], plan["target"]
        if "unstable_item" in instance.mechanics and instance.params.get("unstable_fresh_only"):
            while instance.items[roles[1]]:
                act("combine", roles[1], plan["route"][1]["partner"])
        if plan.get("opening_drop"):
            act("drop", plan["opening_drop"])
        for index, rule in enumerate(plan["route"]):
            role = roles[index]
            while sum(len(instance.items[r]) for r in roles[index + 1:]) < target:
                if rule.get("verbs"):
                    for verb in rule["verbs"]:
                        act(verb, role)
                else:
                    partner = rule["partner"]
                    if rule.get("charged"):
                        partner = next((r for r in rule.get("partners", [partner])
                                        if any(u.charges for u in instance.items[r])), partner)
                        if not any(u.charges for u in instance.items[partner]):
                            act("cool", partner)
                    if rule.get("hot") and instance.items[role][0].temperature != "hot":
                        act("heat", role)
                    for _ in range(rule.get("contacts", 1)):
                        act("combine", role, partner)
                for waste in rule.get("clear", []):
                    while instance.items[waste]:
                        act("drop", waste)
                if rule.get("immediate"):
                    act("combine", roles[index + 1], rule["immediate"])
            if rule.get("clear_after"):
                for waste in rule["clear_after"]:
                    while instance.items[waste]:
                        act("drop", waste)
    else:
        raise ValueError("no constructive solution configured")
    if not instance.won:
        raise ValueError("solution did not light all marks")
    return actions
