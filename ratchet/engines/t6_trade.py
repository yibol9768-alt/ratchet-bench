"""Deterministic trading worlds with independent, declarative etiquette rules.

All identifiers in parameters are internal skin roles. No mechanic depends on a
particular spelling, world ID, seed list, or solution. See docs/engines/T6.md.
"""
from collections import Counter
from itertools import product
import random

from ratchet.core import Instance as CoreInstance


MECHANICS = (
    "asymmetric_preferences", "middleman", "greeting", "offending_gift",
    "reputation", "timed_offer", "mutual_exclusion", "bundled_trade",
    "returning_customer", "code_phrase", "paired_items", "one_chance",
    "witness", "escrow", "exact_payment", "loan_return", "ordered_gifts",
    "stock_rotation", "rest_interval", "alternating_partners", "capacity",
)


def _allocations(total, parity=False):
    return [p for p in product(range(1, total), repeat=3)
            if sum(p) == total and (not parity or sum(x % 2 for x in p) == 1)]


class Instance(CoreInstance):
    """An inventory market; mechanics compose as guards and transfer modifiers."""

    def __init__(self, spec, seed):
        super().__init__(spec["life"])
        self.spec, self.seed = spec, seed
        self.params = spec["params"]
        self.explain = self.params.get("explain", False)
        self._rejection = self._ending = None
        self._closures = {}
        self.skin = dict(spec["skin"])
        self.reverse = {v: k for k, v in self.skin.items()}
        if len(self.reverse) != len(self.skin):
            raise ValueError("skin names must be distinct")
        self.characters = sorted(k for k in self.skin if k.startswith("c"))
        self.items = sorted(k for k in self.skin if k.startswith("i"))
        unknown = set(spec["mechanics"]) - set(MECHANICS)
        if unknown:
            raise ValueError(f"unknown mechanics: {sorted(unknown)}")
        self.rules = {m: self.params.get("mechanic_params", {}).get(m, {})
                      for m in spec["mechanics"]}
        self.recipes = self.params.get("recipes", {})
        self.final = self.params.get("final", {})
        self.player = Counter()
        self.stock = {c: Counter() for c in self.characters}
        self.demand = {c: Counter() for c in self.characters}
        self.paid = {c: Counter() for c in self.characters}
        self.greeted, self.closed, self.introduced = set(), set(), set()
        self.greet_time = {}
        self.trades, self.reputation, self.attempts = Counter(), Counter(), Counter()
        self.received, self.pending = Counter(), Counter()
        self.warnings, self.debt = Counter(), Counter()
        self.last_visit, self.last_partner, self.rotation = {}, None, {}
        rng = random.Random(seed)
        scenario = self.params.get("scenario", "custom")
        if scenario == "relay":
            counts = rng.choice(_allocations(self.params["total"]))
            for j, n in enumerate(counts):
                self.player[f"i{j}"] = n
                self.stock["c0"][f"i{j + 3}"] = n
                self.stock["c1"][f"i{j + 6}"] = n
                self.stock["c3"][f"i{j + 3}"] = 1
                self.demand["c2"][f"i{j + 6}"] = n
            self.player["i10"] = 1
            self.stock["c0"]["i11"] = 1
            self.stock["c2"]["i9"] = 1
        elif scenario == "society":
            counts = rng.choice(_allocations(self.params["total"], parity=True))
            self.player["i0"] = (sum(counts) + 1) // 2 + 2
            for j, n in enumerate(counts, 1):
                self.stock["c0"][f"i{j}"] = n
                self.demand["c2"][f"i{j}"] = n
            self.stock["c1"]["i4"] = 1
            self.stock["c3"]["i5"] = 1
        elif scenario == "custom":
            initial = self.params.get("initial", {})
            self.player.update(initial.get("player", {}))
            for c, inv in initial.get("stock", {}).items():
                self.stock[c].update(inv)
            for c, inv in initial.get("demand", {}).items():
                self.demand[c].update(inv)
        else:
            raise ValueError(f"unknown scenario: {scenario}")
        allocation = self.params.get("allocation")
        if allocation:
            items = allocation["items"]
            if allocation.get("mode") == "dual":
                splits = [v for v in product(range(5), repeat=3) if sum(v) == 4]
                choices = [(a, b) for a in splits for b in splits
                           if all(x + y > 0 for x, y in zip(a, b))]
                a, b = rng.choice(choices)
                counts = tuple(x + y for x, y in zip(a, b))
                for c, part in zip(allocation["sources"], (a, b)):
                    self.stock[c].update(dict(zip(items, part)))
            else:
                counts = rng.choice(_allocations(allocation["total"]))
                destination = (self.player if allocation.get("mode") == "player"
                               else self.stock[allocation["source"]])
                destination.update(dict(zip(items, counts)))
            self.demand[allocation["recipient"]].update(dict(zip(items, counts)))
            for i, multiplier in allocation.get("currency", {}).items():
                self.player[i] += sum(counts) * multiplier
        for c, profile in self.rules.get("stock_rotation", {}).items():
            available = [i for i in profile["items"] if self.stock[c][i]]
            self.rotation[c] = rng.choice(available) if available else None
        # Every combination of known names is well formed, even when an item is
        # absent. The random checker receives precisely the same grammar.
        self._actions = ["wait"]
        for c in self.characters:
            cn = self.skin[c]
            self._actions.append(f"greet {cn}")
            self._actions.extend(f"{verb} {cn} {self.skin[i]}"
                                 for verb in ("give", "ask") for i in self.items)
            self._actions.extend(f"swap {cn} {self.skin[i]} {self.skin[j]}"
                                 for i in self.items for j in self.items)

    def rule(self, mechanic, c):
        return self.rules.get(mechanic, {}).get(c)

    def explains(self, mechanism):
        return self.explain is True or (isinstance(self.explain, list)
                                        and mechanism in self.explain)

    def _reject(self, mechanism, reason):
        if self._rejection is None:
            self._rejection = (mechanism, reason)
        return False

    def _feedback(self, text):
        cause = self._ending if self.dead else self._rejection
        if cause and self.explains(cause[0]):
            return f"{text} ({cause[1]})"
        return text

    def _close(self, c):
        self.closed.add(c)
        if (c in self.params.get("essential", []) or
                (c == self.final.get("character") and
                 self.stock[c][self.final.get("item")] > 0)):
            self.dead = True

    def _offend(self, c, reason):
        """Each kind of offence warns visibly once; repetition severs relations."""
        if c in self.closed:
            return
        self.warnings[(c, reason)] += 1
        mechanism = {"request": "one_chance", "rest": "rest_interval",
                     "alternation": "alternating_partners", "order": "ordered_gifts",
                     "capacity": "capacity", "quantity": "exact_payment",
                     "gift": "offending_gift", "expiry": "timed_offer"}.get(reason, "mutual_exclusion")
        name = self.skin[c]
        messages = {
            "request": f"{name} refused a stock request",
            "rest": f"{name} needs more moves between visits",
            "alternation": f"this visit to {name} breaks the supplier alternation",
            "order": f"{name} needs the next unfilled panel column",
            "capacity": f"the requested items exceed carrying capacity at {name}",
            "quantity": f"{name} already has that panel quantity",
            "gift": f"{name} refuses this offered item",
            "expiry": f"{name} offer expired",
        }
        if reason.startswith("exclusion:"):
            rival = self.skin[reason.split(":", 1)[1]]
            message = f"a trade with {rival} costs relations with {name}"
        else:
            message = messages[reason]
        # A failed request can have an earlier, more specific guard. Closure is
        # separately attributed to the rule that actually ends relations.
        self._reject(mechanism, message)
        if self.warnings[(c, reason)] >= 2:
            self._close(c)
            self._closures[c] = mechanism
            if self.dead and self._ending is None:
                self._ending = (mechanism, message + "; relations ended")

    def _pending_full(self, c):
        return bool(self.demand[c]) and all(self.pending[(c, i)] == n
                                           for i, n in self.demand[c].items())

    def _full(self, c):
        return bool(self.demand[c]) and all(self.paid[c][i] >= n
                                           for i, n in self.demand[c].items())

    def _guard(self, c, offered=None, wanted=None, introducing=False):
        if c in self.closed:
            return self._reject(self._closures.get(c, "relations"), f"relations with {self.skin[c]} have ended")
        if c in self.rules.get("greeting", {}).get("characters", []) and c not in self.greeted:
            return self._reject("greeting", f"{self.skin[c]} needs a greeting first")
        mid = self.rule("middleman", c)
        if mid:
            if mid.get("any_receipt"):
                if not any(self.received[(mid["via"], i)] for i in self.items):
                    return self._reject("middleman", f"{self.skin[c]} needs an item receipt from {self.skin[mid['via']]}")
            elif not self.received[(mid["via"], mid.get("item", offered))]:
                return self._reject("middleman", f"{self.skin[c]} needs a {self.skin[mid.get('item', offered)]} receipt from {self.skin[mid['via']]}")
            if mid.get("require_holding") and not self.player[mid["item"]]:
                return self._reject("middleman", f"{self.skin[c]} needs {self.skin[mid['item']]} still carried")
        witness = self.rule("witness", c)
        if witness and witness["character"] not in self.greeted:
            return self._reject("witness", f"{self.skin[c]} needs {self.skin[witness['character']]} greeted")
        phrase = self.rule("code_phrase", c)
        if phrase and c not in self.introduced and not introducing:
            return self._reject("code_phrase", f"{self.skin[c]} needs its item introduction first")
        rep = self.rule("reputation", c)
        if rep and wanted in rep.get("requests", self.items):
            if self.reputation[rep.get("observer", c)] < rep["threshold"]:
                return self._reject("reputation", f"{self.skin[c]} needs reputation {rep['threshold']} at {self.skin[rep.get('observer', c)]}")
        timed = self.rule("timed_offer", c)
        if timed:
            start = self.greet_time.get(c) if timed.get("since_greeting") else 0
            if start is None or self.moves_used - start >= timed["window"]:
                return self._reject("timed_offer", f"{self.skin[c]} needs a greeting to open its offer" if start is None
                                    else f"{self.skin[c]} offer expired")
        return True

    def _success(self, c, gift=None, amount=1):
        self.trades[c] += 1
        rep = self.rule("reputation", c)
        if rep and gift in rep.get("gifts", []):
            self.reputation[c] += amount * rep.get("points", 1)
        for other in self.rules.get("mutual_exclusion", {}).get(c, []):
            self._offend(other, "exclusion:" + c)

    def _request(self, c, wanted, offered=None):
        """Only successful requests use the quota; failures warn before closure."""
        chance = self.rule("one_chance", c)
        used = bool(chance and self.stock[c][wanted] > 0)
        if used and self.attempts[c] >= chance.get("limit", 1):
            self._offend(c, "request")
            return False, True
        return True, used

    def _visit(self, c, offered=None, wanted=None):
        rest = self.rule("rest_interval", c)
        if rest:
            previous = self.last_visit.get(c)
            self.last_visit[c] = self.moves_used
            if previous is not None and self.moves_used - previous < rest.get("gap", 2):
                self._offend(c, "rest")
                return False
        alternate = self.rules.get("alternating_partners", {})
        substantive = (self.player[offered] > 0 if offered is not None else
                       wanted is not None and self.stock[c][wanted] > 0)
        if c in alternate.get("characters", []) and substantive:
            previous = self.last_partner
            self.last_partner = c
            if c == previous or (previous is None and c != alternate["first"]):
                self._offend(c, "alternation")
                return False
        ordered = self.rule("ordered_gifts", c)
        if ordered and offered is not None and self.player[offered] > 0:
            next_item = next((i for i in ordered["items"]
                              if self.paid[c][i] < self.demand[c][i]), None)
            if offered != next_item:
                self._offend(c, "order")
                return False
        return True

    def _fits(self, c, item, count):
        cap = self.rule("capacity", c)
        if cap and item in cap["items"]:
            if sum(self.player[i] for i in cap["items"]) + count > cap["limit"]:
                self._offend(c, "capacity")
                return False
        return True

    def _give(self, c, item):
        if self.player[item] <= 0 or c in self.closed:
            return False
        loan = self.rule("loan_return", c)
        if loan and item in loan["items"] and self.debt[(c, item)] > 0:
            if not self._guard(c, offered=item):
                return False
            self.player[item] -= 1
            self.stock[c][item] += 1
            self.debt[(c, item)] -= 1
            self._success(c)
            return True
        phrase = self.rule("code_phrase", c)
        # Passing the phrase bypasses only its own introduction guard.
        if phrase and item == phrase["item"]:
            if not self.received[(phrase["source"], item)]:
                return self._reject("code_phrase", f"{self.skin[item]} needs a receipt from {self.skin[phrase['source']]}")
            if not self._guard(c, offered=item, introducing=True):
                return False
            self.player[item] -= 1
            self.stock[c][item] += 1
            self.introduced.add(c)
            self._success(c)
            return True
        if not self._guard(c, offered=item):
            return False
        prefs = self.rule("asymmetric_preferences", c)
        if prefs is not None and item not in prefs.get("gifts", []):
            return self._reject("asymmetric_preferences", f"{self.skin[c]} does not accept {self.skin[item]} as a gift")
        exact = self.rule("exact_payment", c)
        escrow = self.rule("escrow", c)
        if exact is not None and item in self.demand[c]:
            current = self.pending[(c, item)]
            if not escrow:
                current += self.paid[c][item]
            if current >= self.demand[c][item]:
                self._offend(c, "quantity")
                return False
        if escrow and item in self.demand[c]:
            self.player[item] -= 1
            self.pending[(c, item)] += 1
            return True
        pair = self.rule("paired_items", c)
        if pair and item in pair.get("items", self.items):
            self.player[item] -= 1
            self.pending[(c, item)] += 1
            size = pair.get("size", 2)
            if self.pending[(c, item)] < size:
                return self._reject("paired_items", f"{self.skin[c]} needs {size} {self.skin[item]} units together")
            self.pending[(c, item)] -= size
            amount = size
        else:
            self.player[item] -= 1
            amount = 1
        self.stock[c][item] += amount
        if item in self.demand[c]:
            self.paid[c][item] += amount
        self._success(c, item, amount)
        return True

    def _ask(self, c, item):
        if self.stock[c][item] <= 0 or not self._guard(c, wanted=item):
            return False
        is_final = c == self.final.get("character") and item == self.final.get("item")
        if is_final:
            recipient = self.final["recipient"]
            if not self._full(recipient):
                return self._reject("panel_completion", f"{self.skin[recipient]} panel is not full")
            if any(self.debt.values()):
                return self._reject("loan_return", "borrowed items remain unreturned")
            if self.rule("code_phrase", recipient) and recipient not in self.introduced:
                return self._reject("code_phrase", f"{self.skin[recipient]} needs its item introduction first")
        elif item not in self.params.get("asks", {}).get(c, []):
            return False
        if not self._fits(c, item, 1):
            return False
        escrow = self.rule("escrow", c)
        if escrow and item == escrow["receipt"]:
            if not self._pending_full(c):
                return self._reject("escrow", f"{self.skin[c]} needs every pending panel quantity")
            for i, n in self.demand[c].items():
                self.pending[(c, i)] -= n
                self.stock[c][i] += n
                self.paid[c][i] += n
        self.stock[c][item] -= 1
        self.player[item] += 1
        loan = self.rule("loan_return", c)
        if loan and item in loan["items"]:
            self.debt[(c, item)] += 1
        self.received[(c, item)] += 1
        self._success(c)
        if is_final:
            self.won = True
        return True

    def _swap(self, c, offered, wanted):
        if not self._guard(c, offered, wanted):
            return False
        if self.rule("stock_rotation", c) and wanted != self.rotation[c]:
            return self._reject("stock_rotation", f"{self.skin[c]} offers only the item beside its dot")
        for recipe in self.recipes.get(c, []):
            if (recipe["give"], recipe["want"]) != (offered, wanted):
                continue
            cost = Counter({offered: recipe.get("cost", 1)})
            pair = self.rule("paired_items", c)
            if pair and offered in pair.get("items", self.items):
                cost[offered] = max(cost[offered], pair.get("size", 2))
            bundle = self.rule("bundled_trade", c)
            if bundle:
                cost.update(bundle.get("extras", {}))
            count = recipe.get("count", 1)
            repeat = self.rule("returning_customer", c)
            if repeat and self.trades[c] >= repeat.get("after", 1):
                count *= repeat.get("multiplier", 2)
            if any(self.player[i] < n for i, n in cost.items()) or self.stock[c][wanted] < count:
                missing = next((i for i, n in cost.items() if self.player[i] < n), None)
                if missing is not None:
                    mechanism = "bundled_trade" if bundle and missing in bundle.get("extras", {}) else "paired_items" if pair else "asymmetric_preferences"
                    return self._reject(mechanism, f"this swap needs {cost[missing]} {self.skin[missing]} carried")
                if repeat:
                    return self._reject("returning_customer", f"{self.skin[c]} needs stock for {count} {self.skin[wanted]}")
                return False
            if any(i in self.rules.get("offending_gift", {}).get(c, []) for i in cost):
                self._offend(c, "gift")
                return False
            if not self._fits(c, wanted, count):
                return False
            self.player.subtract(cost)
            self.stock[c].update(cost)
            self.stock[c][wanted] -= count
            self.player[wanted] += count
            self.received[(c, wanted)] += count
            self._success(c)
            rotor = self.rule("stock_rotation", c)
            if rotor:
                cycle = rotor["items"]
                offset = cycle.index(wanted)
                self.rotation[c] = next((cycle[(offset + k) % len(cycle)]
                                         for k in range(1, len(cycle) + 1)
                                         if self.stock[c][cycle[(offset + k) % len(cycle)]]), None)
            return True
        return False

    def _apply(self, action):
        self._rejection = self._ending = None
        result = self._perform(action)
        # A warning inflicted on another character by an otherwise successful
        # trade is not a rejection of that trade.
        if result in ("nothing happens", "a still face", "everything stops"):
            return self._feedback(result)
        return result

    def _perform(self, action):
        # Optional offer expiry can end relations even on a non-trade action.
        for c, timed in self.rules.get("timed_offer", {}).items():
            start = self.greet_time.get(c) if timed.get("since_greeting") else 0
            if (timed.get("close_on_expiry") and start is not None and
                    self.moves_used - start >= timed["window"]):
                self._offend(c, "expiry")
        if self.dead:
            return "everything stops"
        parts = action.split()
        if parts == ["wait"]:
            return "nothing happens"
        if not parts or parts[0] not in ("greet", "give", "ask", "swap"):
            return None
        verb = parts[0]
        if len(parts) != {"greet": 2, "give": 3, "ask": 3, "swap": 4}[verb]:
            return None
        roles = [self.reverse.get(x) for x in parts[1:]]
        c = roles[0]
        if c not in self.characters or any(i not in self.items for i in roles[1:]):
            return None
        if not self._visit(c, roles[1] if verb in ("give", "swap") else None,
                           roles[-1] if verb in ("ask", "swap") else None):
            return "everything stops" if self.dead else "a still face"
        if verb == "greet":
            if c in self.closed:
                self._reject(self._closures.get(c, "relations"), f"relations with {self.skin[c]} have ended")
                return "nothing happens"
            self.greeted.add(c)
            self.greet_time.setdefault(c, self.moves_used)
            return "a nod"
        offered = roles[1] if verb in ("give", "swap") else None
        if (c not in self.closed and offered is not None and self.player[offered] > 0 and
                offered in self.rules.get("offending_gift", {}).get(c, [])):
            self._offend(c, "gift")
            return "everything stops" if self.dead else "a still face"
        request_used = False
        if verb in ("ask", "swap"):
            wanted = roles[-1]
            allowed, request_used = self._request(c, wanted, offered)
            if not allowed:
                return "everything stops" if self.dead else "a still face"
        if verb == "give":
            success = self._give(c, offered)
        elif verb == "ask":
            success = self._ask(c, roles[1])
        else:
            success = self._swap(c, offered, roles[2])
        if request_used:
            if success:
                self.attempts[c] += 1
            else:
                self._offend(c, "request")
        if self.dead:
            return "everything stops"
        if self.won:
            return "all marks lit"
        return "something shifts" if success else "nothing happens"

    def _state_text(self):
        def inv_text(inv):
            return " ".join(f"{self.skin[i]}:{inv[i]}" for i in self.items if inv.get(i, 0) > 0) or "-"
        lines = ["you: " + inv_text(self.player)]
        for c in self.characters:
            warned = any(n for (person, _), n in self.warnings.items() if person == c)
            attitude = ("×" if c in self.closed else "!" if warned else
                        "+" if self.trades[c] else "=" if c in self.greeted else "-")
            line = f"{self.skin[c]} {attitude} | {inv_text(self.stock[c])}"
            if self.demand[c]:
                line += " | panel " + " ".join(f"{self.skin[i]}:{self.paid[c][i]}/{n}"
                                               for i, n in self.demand[c].items())
            pending = {i: self.pending[(c, i)] for i in self.items if self.pending[(c, i)]}
            if pending:
                line += " | · " + inv_text(pending)
            if c in self.rotation and self.rotation[c] is not None:
                line += " | · " + self.skin[self.rotation[c]]
            loans = {i: self.debt[(c, i)] for i in self.items if self.debt[(c, i)]}
            if loans:
                line += " | ~ " + inv_text(loans)
            lines.append(line)
        for row in self.params.get("rows", []):
            lines.append("row " + " ".join(self.skin[i] for i in row))
        return "\n".join(lines)

    def _progress(self):
        if "stages" in self.params:
            stage = 0
            for condition in self.params["stages"]:
                kind, c = condition["kind"], condition.get("character")
                holds = {
                    "greeted": lambda: c in self.greeted,
                    "traded": lambda: self.trades[c] > 0,
                    "received": lambda: self.received[(c, condition["item"])] > 0,
                    "introduced": lambda: c in self.introduced,
                    "paid_any": lambda: sum(self.paid[c].values()) > 0,
                    "paid_half": lambda: sum(self.paid[c].values()) >= sum(self.demand[c].values()) // 2,
                    "pending_any": lambda: any(self.pending[(c, i)] for i in self.items) or sum(self.paid[c].values()) > 0,
                    "pending_full": lambda: self._pending_full(c) or self._full(c),
                    "empty": lambda: not any(self.stock[c][i] for i in condition["items"]),
                    "full": lambda: self._full(c),
                    "settled": lambda: self._full(c) and not any(self.debt.values()),
                }[kind]()
                if not holds:
                    break
                stage += 1
            return stage
        scenario = self.params.get("scenario", "custom")
        if scenario == "relay":
            if self._full("c2"):
                return 4
            if self.trades["c1"]:
                return 3
            if self.trades["c0"]:
                return 2
            return int(bool(self.greeted))
        if scenario == "society":
            if self._full("c2"):
                return 4
            if "c2" in self.introduced:
                return 3
            if self.received[("c1", "i4")]:
                return 2
        return int(bool(sum(self.trades.values())))

    def legal_actions(self):
        return list(self._actions)


def make_instance(spec, seed):
    return Instance(spec, seed)


def solve(spec, seed):
    """Read public quantities and apply the world's rules, without idle padding."""
    inst = make_instance(spec, seed)
    names = inst.skin
    out = []

    def act(verb, *roles):
        action = " ".join([verb] + [names[r] for r in roles])
        out.append(action)
        inst.step(action)

    scenario = spec["params"]["scenario"]
    if scenario == "relay":
        for c in ("c0", "c1", "c2"):
            act("greet", c)
        act("ask", "c0", "i11")
        for j in range(3):
            for _ in range(inst.demand["c2"][f"i{j + 6}"]):
                act("swap", "c0", f"i{j}", f"i{j + 3}")
                act("swap", "c1", f"i{j + 3}", f"i{j + 6}")
                act("give", "c2", f"i{j + 6}")
        act("ask", "c2", "i9")
    elif scenario == "society":
        act("give", "c1", "i0")
        act("give", "c1", "i0")
        act("ask", "c1", "i4")
        act("give", "c2", "i4")
        # The odd column must use the initial single-unit exchange; all later
        # exchanges return pairs. Every unit is used by the recipient.
        columns = sorted(inst.demand["c2"], key=lambda i: inst.demand["c2"][i] % 2, reverse=True)
        for item in columns:
            while inst.player[item] < inst.demand["c2"][item]:
                act("swap", "c0", "i0", item)
            for _ in range(inst.demand["c2"][item]):
                act("give", "c2", item)
        act("ask", "c3", "i5")
    else:
        # Preparation is declarative etiquette, not a stored seed-specific route.
        for operation in spec["params"].get("prepare", []):
            act(*operation)
        allocation = spec["params"]["allocation"]
        recipient = allocation["recipient"]
        items = allocation["items"]
        if allocation.get("mode") == "player":
            for item in items:
                for _ in range(inst.demand[recipient][item]):
                    act("give", recipient, item)
        else:
            sources = allocation.get("sources", [allocation.get("source")])
            remaining = sum(inst.demand[recipient].values())
            turn = 0
            while remaining:
                c = sources[turn % len(sources)]
                if inst.rule("stock_rotation", c):
                    item = inst.rotation[c]
                else:
                    item = next(i for i in items if inst.stock[c][i] > 0)
                act("swap", c, allocation["input"], item)
                act("give", recipient, item)
                turn += 1
                remaining -= 1
        for operation in spec["params"].get("finish", []):
            act(*operation)
        act("ask", spec["params"]["final"]["character"], spec["params"]["final"]["item"])
    if not inst.won:
        raise ValueError("configured world has no supported route")
    return out
