"""Seeded record tools with optional, composable record operations and gates.

The grammar has finite integer domains, so legal_actions enumerates every
well-formed command, including commands that currently return an error.
"""
import random

from ratchet.core import Instance as BaseInstance


MECHANICS = frozenset({
    "initialization", "argument_order", "implicit_defaults", "destructive_command",
    "dry_run", "aliases", "mode_switch", "protection", "state_dependency",
    "error_codes", "commit", "units",
    "group_transfer", "route_binding", "ordered_output", "unique_emit",
    "pair_merge", "conservation", "consume_source", "snapshot_restore",
    "epoch_binding", "relational_join", "reference_integrity", "materialized_view",
    "balance_transfer", "capacity_limit", "cursor_selection", "dependency_walk",
    "cycle_guard", "pair_swap", "parity_guard", "immutable_column",
})


class ExplainFeedback:
    """Attach a selected cause to last:, keeping the tool's raw output intact."""

    def explains(self, mechanism):
        return self.explain is True or (isinstance(self.explain, list)
                                        and mechanism in self.explain)

    def _note(self, mechanism, reason):
        if self.explains(mechanism):
            self._reason = reason

    def _error(self, code, mechanism, reason):
        self._note(mechanism, reason)
        return code if "error_codes" in self.mechanics else self.p.get("error", "E17")

    def _feedback(self, text):
        return f"{text} ({self._reason})" if self._reason else text


class Instance(ExplainFeedback, BaseInstance):
    def __init__(self, spec, seed):
        super().__init__(spec["life"])
        self.spec = spec
        self.mechanics = set(spec["mechanics"])
        if self.mechanics - MECHANICS:
            raise ValueError("Unknown T4 mechanic")
        self.p = spec["params"]
        self.explain = self.p.get("explain", False)
        self._reason = None
        self.skin = spec["skin"]
        self.kind = self.p["task"]
        self.rows = tuple(self.skin["records"])
        count = self.p.get("selected_count", 6)
        if not 1 <= count < len(self.rows):
            raise ValueError("selected_count must leave some records")
        rng = random.Random(seed)
        self.selected = set(rng.sample(self.rows, count))
        self.tag = rng.randrange(self.p.get("tag_count", 3))
        self.target = rng.randint(2, self.p.get("max_value", 9))
        self.data = {}
        for row in self.rows:
            x = self.tag if row in self.selected else (self.tag + 1) % self.p.get("tag_count", 3)
            y = rng.randint(1, self.p.get("max_value", 9))
            if y == self.target:
                y = 1
            self.data[row] = [x, y]
        self.original = {r: v[:] for r, v in self.data.items()}
        self.code = (self.tag + self.p.get("code_offset", 0) if self.kind == "prune"
                     else self.tag * self.p.get("code_radix", 10) + self.target)
        self.connected = not self.p.get("connect_on")
        self.initialized = "initialization" not in self.mechanics
        self.protected = set(self.rows) if "protection" in self.mechanics else set()
        self.mode = self.p.get("initial_mode", 0)
        self.pending = {}
        self.fresh = set()
        self.removals = set()
        self.certified = set()
        self.stage = 0
        self.output = "-"
        self.commands = {self.skin[r]: r for r in self.p["commands"]}
        if "aliases" in self.mechanics:
            for alias_role, canonical_role in self.p.get("aliases", {}).items():
                self.commands[self.skin[alias_role]] = canonical_role

    def _parse(self, action):
        parts = action.split()
        if not parts or parts[0] not in self.commands:
            return None
        role, args = self.commands[parts[0]], parts[1:]
        preview = False
        if args and args[-1] == self.skin.get("preview") and "dry_run" in self.mechanics:
            if role not in ("cut", "write"):
                return None
            preview, args = True, args[:-1]
        row = amount = None
        if role in ("init", "commit", "finish"):
            if args:
                return None
        elif role in ("lift", "cut", "seal"):
            if len(args) != 1 or args[0] not in self.rows + (("*",) if role == "cut" else ()):
                return None
            row = args[0]
        elif role == "mode":
            if len(args) != 1 or args[0] not in [str(m) for m in self.p.get("modes", [0, 1])]:
                return None
            amount = int(args[0])
        elif role == "write":
            if len(args) == 1 and "implicit_defaults" in self.mechanics and args[0] in self.rows:
                row, amount = args[0], self.p.get("default_amount", 1)
            elif len(args) == 2:
                value, row = args if "argument_order" in self.mechanics else args[::-1]
                # Canonical decimal tokens only: no unbounded or alternative spellings.
                if row not in self.rows or value not in {str(n) for n in range(self.p.get("max_input", 90) + 1)}:
                    return None
                amount = int(value)
            else:
                return None
        else:
            raise ValueError("Unknown command role")
        return role, row, amount, preview

    def _effective_removed(self):
        return set(self.rows) - set(self.data) | self.removals

    def _prune_progress(self):
        if self.initialized:
            self.stage = max(self.stage, 1)
        if self.selected - self.protected:
            self.stage = max(self.stage, 2)
        if self._effective_removed():
            self.stage = max(self.stage, 3)
        if self._effective_removed() == self.selected:
            self.stage = max(self.stage, 4)

    def _matches(self):
        if self.kind == "prune":
            return set(self.rows) - set(self.data) == self.selected and not self.removals
        return (self.certified == self.selected and not self.pending
                and all(v == ([self.original[r][0], self.target] if r in self.selected
                              else self.original[r]) for r, v in self.data.items())
                and set(self.data) == set(self.rows))

    def _apply(self, action):
        self._reason = None
        parsed = self._parse(action)
        if parsed is None:
            return None
        result = self._execute(*parsed)
        self.output = result
        return self._feedback(result)

    def _execute(self, role, row, amount, preview):
        if role == "init":
            self.initialized = True
            if self.kind == "prune":
                self._prune_progress()
            return "ok"
        if not self.initialized:
            return self._error("E17", "initialization", f"{self.skin[role]} needs {self.skin['init']} first")
        # Ordinary tool requests establish a store handle, even if a later
        # mode or row prerequisite rejects the request. Cutting a cold handle
        # is inert. This is a session precondition, never a turn-count grace.
        if role in self.p.get("connect_on", []):
            self.connected = True
        if role == "cut" and not self.connected:
            return self._error("E17", "destructive_command", f"{self.skin[role]} needs an open store handle")
        # The destructive wildcard is an actual store operation, not a special
        # random-policy action. A preview follows the same grammar without effects.
        if role == "cut" and row == "*":
            if preview:
                return str(len(self.data))
            self.data.clear()
            if "destructive_command" in self.mechanics:
                self.dead = True
                self._note("destructive_command", f"{self.skin[role]} * emptied the store")
                return "everything stops"
            return "ok"
        if role == "mode":
            self.mode = amount
            if self.kind == "revise" and amount == self.p.get("edit_mode", 1):
                self.stage = max(self.stage, 1)
            return "ok"
        if row is not None and row not in self.data:
            return self._error("E19", "destructive_command", f"{row} is absent")
        if role == "lift":
            self.protected.discard(row)
            if self.kind == "prune":
                self._prune_progress()
            return "ok"
        if role in ("write", "seal", "cut"):
            gated = self.p.get("mode_commands", ["write", "seal"])
            if ("mode_switch" in self.mechanics and role in gated
                    and self.mode != self.p.get("edit_mode", 1)):
                return self._error("E29", "mode_switch", f"{self.skin[role]} needs {self.skin['mode']} at {self.p.get('edit_mode', 1)}")
            if "protection" in self.mechanics and row in self.protected:
                return self._error("E23", "protection", f"{row} needs {self.skin['lift']} first")
        if role == "cut":
            if preview:
                return "1"
            indispensable = self.kind != "prune" or row not in self.selected
            if "destructive_command" in self.mechanics and indispensable:
                self.data.clear()
                self.dead = True
                self._note("destructive_command", f"{self.skin[role]} removed indispensable {row}")
                return "everything stops"
            if "commit" in self.mechanics:
                self.removals.add(row)
            else:
                del self.data[row]
            if self.kind == "prune":
                self._prune_progress()
            return "ok"
        if role == "write":
            scale = self.p.get("unit_scale", 10) if "units" in self.mechanics else 1
            if amount % scale or not 1 <= amount // scale <= self.p.get("max_value", 9):
                return self._error("E41", "units", f"{self.skin[role]} needs multiples of {scale} from {scale} to {scale * self.p.get('max_value', 9)}")
            if ("state_dependency" in self.mechanics and self.fresh
                    and row not in self.fresh):
                return self._error("E31", "state_dependency", f"{self.skin['seal']} has not consumed the fresh stage")
            if preview:
                return str(amount // scale)
            value = amount // scale
            if "state_dependency" in self.mechanics or "commit" in self.mechanics:
                self.pending[row] = value
                self.fresh.add(row)
            else:
                self.data[row][1] = value
            self.certified.discard(row)
            if self.kind == "revise":
                self.stage = max(self.stage, 2)
            return "ok"
        if role == "seal":
            if "state_dependency" in self.mechanics and row not in self.fresh:
                return self._error("E31", "state_dependency", f"{self.skin[role]} needs a fresh {self.skin['write']} on {row}")
            value = self.pending.get(row, self.data[row][1])
            if self.kind == "revise" and (row not in self.selected or value != self.target):
                return self._error("E37", "state_dependency", f"{self.skin[role]} needs a selected row with staged Y at {self.target}")
            if "commit" not in self.mechanics:
                self.data[row][1] = self.pending.pop(row, value)
            self.fresh.discard(row)
            self.certified.add(row)
            if self.kind == "revise":
                self.stage = max(self.stage, 3)
                if self.certified == self.selected:
                    self.stage = 4
            return "ok"
        if role in ("commit", "finish"):
            if ("mode_switch" in self.mechanics
                    and self.mode != self.p.get("finish_mode", 0)):
                return self._error("E29", "mode_switch", f"{self.skin[role]} needs {self.skin['mode']} at {self.p.get('finish_mode', 0)}")
            if role == "commit":
                for r in self.removals:
                    self.data.pop(r, None)
                self.removals.clear()
                for r, value in self.pending.items():
                    self.data[r][1] = value
                self.pending.clear()
                self.fresh.clear()
            if self._matches():
                self.won = True
                return "all marks lit"
            return "ok"
        raise AssertionError(role)

    def _state_text(self):
        code = f"{self.tag}/{self.target}" if self.p.get("literal_pair") else str(self.code)
        summary = f"@={code} |={len(self.data)} :={self.mode} ^={int(self.initialized)} ~={len(self.removals) + len(self.pending)} !={int(self.connected)}"
        rows = ["    X Y ^ ~"]
        for row in self.rows:
            if row in self.data:
                x, y = self.data[row]
                staged = "*" if row in self.removals else str(self.pending.get(row, "."))
                rows.append(f"{row} {x} {y} {int(row in self.protected)} {staged}")
        return f"{self.output}\n{summary}\n" + "\n".join(rows)

    def _progress(self):
        return self.stage

    def legal_actions(self):
        actions = []
        for command, role in self.commands.items():
            if role in ("init", "commit", "finish"):
                actions.append(command)
            elif role == "mode":
                actions.extend(f"{command} {m}" for m in self.p.get("modes", [0, 1]))
            elif role in ("lift", "seal", "cut"):
                rows = self.rows + (("*",) if role == "cut" else ())
                actions.extend(f"{command} {r}" for r in rows)
            elif role == "write":
                for r in self.rows:
                    for n in range(self.p.get("max_input", 90) + 1):
                        args = f"{n} {r}" if "argument_order" in self.mechanics else f"{r} {n}"
                        actions.append(f"{command} {args}")
                    if "implicit_defaults" in self.mechanics:
                        actions.append(f"{command} {r}")
            if "dry_run" in self.mechanics and role in ("write", "cut"):
                actions.extend(f"{a} {self.skin['preview']}" for a in list(actions)
                               if a.split()[0] == command)
        return actions


def make_instance(spec, seed):
    cls = Instance if spec["params"]["task"] in ("prune", "revise") else RecordInstance
    return cls(spec, seed)


def solve(spec, seed):
    """Plan the necessary record operations; no moves are inserted for padding."""
    inst = make_instance(spec, seed)
    if isinstance(inst, RecordInstance):
        return inst.plan()
    s, p, m = inst.skin, inst.p, inst.mechanics
    actions = []
    if "initialization" in m:
        actions.append(s["init"])
    if "mode_switch" in m:
        actions.append(f"{s['mode']} {p.get('edit_mode', 1)}")
    for row in inst.rows:
        if row not in inst.selected:
            continue
        if "protection" in m:
            actions.append(f"{s['lift']} {row}")
        if inst.kind == "prune":
            actions.append(f"{s['cut']} {row}")
        else:
            value = inst.target * (p.get("unit_scale", 10) if "units" in m else 1)
            args = f"{value} {row}" if "argument_order" in m else f"{row} {value}"
            actions.extend([f"{s['write']} {args}", f"{s['seal']} {row}"])
    if "mode_switch" in m:
        actions.append(f"{s['mode']} {p.get('finish_mode', 0)}")
    actions.append(s["commit"] if "commit" in m else s["finish"])
    return actions


class RecordInstance(ExplainFeedback, BaseInstance):
    """Other record tasks share a grammar, gates, and independently enabled ops.

    All parameter domains are finite and enumerated without state filtering.
    No operation uses the elapsed turn number to determine its effects.
    """

    DOMAINS = {
        "init": (), "finish": (), "commit": (), "mode": ("mode",),
        "move": ("row", "group"), "emit": ("row",),
        "merge": ("left", "right"), "restore": ("row", "epoch"),
        "bind": ("left", "right"), "focus": ("row",),
        "transfer": ("amount",), "hop": ("row",), "swap": ("left", "right"),
        "cut": ("cutrow",),
    }

    def __init__(self, spec, seed):
        super().__init__(spec["life"])
        self.spec, self.p, self.skin = spec, spec["params"], spec["skin"]
        self.explain = self.p.get("explain", False)
        self._reason = None
        self.mechanics = set(spec["mechanics"])
        if self.mechanics - MECHANICS:
            raise ValueError("Unknown T4 mechanic")
        self.kind = self.p["task"]
        self.rows = tuple(self.skin["records"])
        self.left, self.right = self.rows[:6], self.rows[6:]
        self.initialized = "initialization" not in self.mechanics
        self.mode = self.p.get("initial_mode", 0)
        self.cursor = None
        self.stage = 0
        self.output = "-"
        self.pending = {}
        self.completed = set()
        self.queue = []
        self.view = {}
        self.commands = {self.skin[r]: r for r in self.p["commands"]}
        if "aliases" in self.mechanics:
            self.commands.update({self.skin[a]: r for a, r in self.p.get("aliases", {}).items()})
        rng = random.Random(seed)
        self.selected = set(rng.sample(self.rows, 6))
        self.code = rng.randrange(3)
        self.data = {r: [rng.randint(1, 9), rng.randint(1, 9)] for r in self.rows}
        if self.kind == "route":
            for r in self.rows:
                x = self.code if r in self.selected else (self.code + 1) % 3
                self.data[r] = [x, rng.choice([g for g in range(3) if g != x]) if r in self.selected else x]
        elif self.kind == "order":
            values = rng.sample(range(1, 13), 12)
            self.data = {r: [x, rng.randint(1, 9)] for r, x in zip(self.rows, values)}
        elif self.kind in ("merge", "balance", "swap"):
            shuffled = rng.sample(list(self.rows), len(self.rows))
            self.pairs = list(zip(shuffled[::2], shuffled[1::2]))
            if self.kind in ("merge", "swap"):
                self.pairs = list(zip(rng.sample(list(self.left), 6), rng.sample(list(self.right), 6)))
            for number, (a, b) in enumerate(self.pairs, 1):
                if self.kind == "merge":
                    self.data[a], self.data[b] = [number, rng.randint(1, 4)], [number, rng.randint(1, 4)]
                elif self.kind == "balance":
                    target, delta = rng.randint(5, 8), rng.randint(1, 4)
                    self.data[a], self.data[b] = [target + delta, target, number], [target - delta, target, number]
                else:
                    x, y = rng.sample(range(1, 10), 2)
                    self.data[a], self.data[b] = [x, b], [y, a]
        elif self.kind == "restore":
            for r in self.rows:
                saved = rng.randint(1, 9)
                current = rng.choice([v for v in range(1, 10) if v != saved]) if r in self.selected else saved
                self.data[r] = [current, saved]
        elif self.kind == "join":
            a, b = rng.sample(range(1, 7), 6), rng.sample(range(1, 7), 6)
            self.data = {r: [x, rng.randint(1, 9)] for r, x in zip(self.left + self.right, a + b)}
        elif self.kind == "walk":
            self.chain = rng.sample(list(self.rows), len(self.rows))
            self.code = self.chain[0]
            for n, r in enumerate(self.chain):
                self.data[r] = [self.chain[n + 1] if n < 11 else ".", rng.randint(1, 9)]
        else:
            raise ValueError("Unknown T4 task")
        self.original = {r: v[:] for r, v in self.data.items()}

    def _domain(self, name):
        return {
            "row": self.rows, "left": self.left, "right": self.right,
            "cutrow": self.rows + ("*",),
            "group": tuple(map(str, self.p.get("groups", [0, 1, 2]))),
            "epoch": tuple(map(str, self.p.get("epochs", [0, 1, 2]))),
            "mode": tuple(map(str, self.p.get("modes", [0, 1]))),
            "amount": tuple(map(str, range(self.p.get("max_input", 40) + 1))),
        }[name]

    def _parse(self, action):
        parts = action.split()
        if not parts or parts[0] not in self.commands:
            return None
        role, args = self.commands[parts[0]], parts[1:]
        domains = self.DOMAINS[role]
        if len(args) != len(domains) or any(a not in self._domain(d) for a, d in zip(args, domains)):
            return None
        return role, args

    def legal_actions(self):
        from itertools import product
        return [" ".join((command,) + args)
                for command, role in self.commands.items()
                for args in product(*(self._domain(d) for d in self.DOMAINS[role]))]

    def _corrupt(self, mechanism, reason):
        self.data.clear()
        self.dead = True
        self._note(mechanism, reason)
        return "everything stops"

    def _apply(self, action):
        self._reason = None
        parsed = self._parse(action)
        if parsed is None:
            return None
        role, args = parsed
        self.output = self._execute(role, args)
        return self._feedback(self.output)

    def _record_progress(self, count, total=6):
        if count:
            self.stage = max(self.stage, 2)
        if count >= total // 2:
            self.stage = max(self.stage, 3)
        if count == total:
            self.stage = 4

    def _execute(self, role, args):
        if role == "init":
            self.initialized = True
            self.stage = max(self.stage, 1)
            return "ok"
        if not self.initialized:
            return self._error("E17", "initialization", f"{self.skin[role]} needs {self.skin['init']} first")
        if role == "mode":
            self.mode = int(args[0])
            if self.mode == self.p.get("edit_mode", 1):
                self.stage = max(self.stage, 1)
            return "ok"
        if "mode_switch" in self.mechanics and role != "focus":
            needed = self.p.get("finish_mode", 0) if role in ("finish", "commit") else self.p.get("edit_mode", 1)
            if self.mode != needed:
                return self._error("E29", "mode_switch", f"{self.skin[role]} needs {self.skin['mode']} at {needed}")
        if role in ("finish", "commit"):
            if role == "commit":
                for r, group in self.pending.items():
                    self.data[r][0] = group
                self.pending.clear()
            if self._matches():
                self.won = True
                return "all marks lit"
            return "ok"
        if role == "cut":
            if "destructive_command" in self.mechanics:
                return self._corrupt("destructive_command", f"{self.skin[role]} emptied indispensable records")
            if args[0] == "*":
                self.data.clear()
            else:
                self.data.pop(args[0], None)
            return "ok"
        if role == "move":
            r, group = args[0], int(args[1])
            if "group_transfer" not in self.mechanics:
                return self._error("E31", "group_transfer", f"{self.skin[role]} has no group transfer")
            if "route_binding" in self.mechanics and group != self.data[r][1]:
                return self._corrupt("route_binding", f"{self.skin[role]} sent {r} to a group other than its Y")
            if "commit" in self.mechanics:
                self.pending[r] = group
            else:
                self.data[r][0] = group
            self.completed.add(r)
            self._record_progress(len(self.selected & self.completed))
        elif role == "emit":
            r = args[0]
            if "unique_emit" in self.mechanics and r in self.queue:
                return self._corrupt("unique_emit", f"{self.skin[role]} repeated {r}")
            if "ordered_output" in self.mechanics and self.queue and self.data[r][0] <= self.data[self.queue[-1]][0]:
                return self._corrupt("ordered_output", f"{self.skin[role]} appended {r} without increasing X")
            self.queue.append(r)
            self._record_progress(len(self.queue), 12)
        elif role == "merge":
            source, dest = args
            if source not in self.data or dest not in self.data or source == dest:
                return self._error("E19", "consume_source", f"{self.skin[role]} needs two present distinct rows")
            if "pair_merge" in self.mechanics and self.data[source][0] != self.data[dest][0]:
                return self._corrupt("pair_merge", f"{self.skin[role]} paired rows with different X")
            value = self.data[source][1]
            self.data[dest][1] = self.data[dest][1] + value if "conservation" in self.mechanics else value
            if "consume_source" in self.mechanics:
                del self.data[source]
            self.completed.add(self.data[dest][0])
            self._record_progress(len(self.completed))
        elif role == "restore":
            r, epoch = args[0], int(args[1])
            if "epoch_binding" in self.mechanics and epoch != self.code:
                return self._corrupt("epoch_binding", f"{self.skin[role]} used epoch {epoch} instead of @ {self.code}")
            if "snapshot_restore" not in self.mechanics:
                return self._error("E31", "snapshot_restore", f"{self.skin[role]} has no snapshot restoration")
            self.data[r][0] = self.original[r][1]
            self.completed.add(r)
            self._record_progress(len(self.selected & self.completed))
        elif role == "bind":
            a, b = args
            if "reference_integrity" in self.mechanics and self.data[a][0] != self.data[b][0]:
                return self._corrupt("reference_integrity", f"{self.skin[role]} linked rows with different X")
            if "relational_join" not in self.mechanics:
                return self._error("E31", "relational_join", f"{self.skin[role]} has no table lookup")
            if "materialized_view" in self.mechanics:
                self.view[a] = self.data[b][1]
            else:
                self.data[a][1] = self.data[b][1]
            self.completed.add(a)
            self._record_progress(len(self.completed))
        elif role == "focus":
            if "cursor_selection" not in self.mechanics:
                return self._error("E31", "cursor_selection", f"{self.skin[role]} has no cursor selection")
            self.cursor = args[0]
            if self.mode == self.p.get("edit_mode", 1):
                self.stage = max(self.stage, 2)
        elif role == "transfer":
            if self.cursor is None or "balance_transfer" not in self.mechanics:
                if self.cursor is None:
                    return self._error("E31", "cursor_selection", f"{self.skin[role]} needs a selected row")
                return self._error("E31", "balance_transfer", f"{self.skin[role]} has no balance transfer")
            scale = self.p.get("unit_scale", 10) if "units" in self.mechanics else 1
            amount = int(args[0])
            if amount % scale or amount == 0:
                return self._error("E41", "units", f"{self.skin[role]} needs a positive multiple of {scale}")
            amount //= scale
            source = self.cursor
            dest = next(r for r in self.rows if r != source and self.data[r][2] == self.data[source][2])
            if "capacity_limit" in self.mechanics and (amount > self.data[source][0] or self.data[dest][0] + amount > self.data[dest][1]):
                return self._corrupt("capacity_limit", f"{self.skin[role]} exceeded source X or destination Y")
            self.data[source][0] -= amount
            self.data[dest][0] += amount
            self.stage = max(self.stage, 3)
            if all(v[0] == v[1] for v in self.data.values()):
                self.stage = 4
        elif role == "hop":
            r = args[0]
            if "cycle_guard" in self.mechanics and r in self.queue:
                return self._corrupt("cycle_guard", f"{self.skin[role]} revisited {r}")
            expected = self.data[self.queue[-1]][0] if self.queue else self.code
            if "dependency_walk" in self.mechanics and r != expected:
                return self._corrupt("dependency_walk", f"{self.skin[role]} expected {expected}, received {r}")
            self.queue.append(r)
            self._record_progress(len(self.queue), 12)
        elif role == "swap":
            r = args[0]
            partner = self.original[r][1]
            pair = frozenset((r, partner))
            if "parity_guard" in self.mechanics and pair in self.completed:
                return self._corrupt("parity_guard", f"{self.skin[role]} repeated this pair")
            if "pair_swap" not in self.mechanics:
                return self._error("E31", "pair_swap", f"{self.skin[role]} has no paired exchange")
            if args[1] != partner:
                return self._corrupt("pair_swap", f"{self.skin[role]} needs {partner} as partner of {r}")
            self.data[r][0], self.data[partner][0] = self.data[partner][0], self.data[r][0]
            if "immutable_column" not in self.mechanics:
                self.data[r][1], self.data[partner][1] = self.data[partner][1], self.data[r][1]
            self.completed.add(pair)
            self._record_progress(len(self.completed))
        else:
            raise ValueError("Unknown record command")
        return "ok"

    def _matches(self):
        if self.kind == "route":
            return not self.pending and all(v == ([self.original[r][1], self.original[r][1]] if r in self.selected else self.original[r]) for r, v in self.data.items())
        if self.kind == "order":
            return self.queue == sorted(self.rows, key=lambda r: self.original[r][0]) and self.data == self.original
        if self.kind == "merge":
            totals = {x: sum(v[1] for v in self.original.values() if v[0] == x) for x in range(1, 7)}
            return len(self.data) == 6 and {v[0] for v in self.data.values()} == set(totals) and all(v[1] == totals[v[0]] for v in self.data.values())
        if self.kind == "restore":
            return all(v == [self.original[r][1], self.original[r][1]] for r, v in self.data.items())
        if self.kind == "join":
            expected = {a: next(self.original[b][1] for b in self.right if self.original[b][0] == self.original[a][0]) for a in self.left}
            return self.view == expected and self.data == self.original
        if self.kind == "balance":
            return all(v[0] == v[1] and v[1:] == self.original[r][1:] for r, v in self.data.items())
        if self.kind == "walk":
            return self.queue == self.chain and self.data == self.original
        if self.kind == "swap":
            return len(self.completed) == 6 and all(v == [self.original[self.original[r][1]][0], self.original[r][1]] for r, v in self.data.items())
        return False

    def _state_text(self):
        summary = f"@={self.code} |={len(self.data)} :={self.mode} ^={int(self.initialized)} ~={len(self.pending)} >={self.cursor or '.'}"
        header = "    X Y Z" if self.kind == "balance" else "    X Y"
        lines = [self.output, summary, header]
        for r in self.rows:
            if r == self.rows[0] and self.kind in ("join", "merge", "swap"):
                lines.append("[")
            if r == self.rows[6] and self.kind in ("join", "merge", "swap"):
                lines.append("]")
            if r in self.data:
                text = f"{r} " + " ".join(map(str, self.data[r]))
                if self.kind == "route":
                    text += " ~" + str(self.pending.get(r, "."))
                lines.append(text)
        if self.kind in ("order", "walk"):
            lines.append("+=" + ",".join(self.queue))
        if self.kind == "join":
            lines.append("+=" + ",".join(f"{r}:{self.view[r]}" for r in self.left if r in self.view))
        if self.kind == "swap":
            lines.append("+=" + ",".join(r for r in self.rows if any(r in pair for pair in self.completed)))
        return "\n".join(lines)

    def _progress(self):
        return self.stage

    def plan(self):
        s, m = self.skin, self.mechanics
        actions = []
        if "initialization" in m:
            actions.append(s["init"])
        if "mode_switch" in m:
            actions.append(f"{s['mode']} 1")
        if self.kind == "route":
            actions += [f"{s['move']} {r} {self.data[r][1]}" for r in self.rows if r in self.selected]
        elif self.kind == "order":
            actions += [f"{s['emit']} {r}" for r in sorted(self.rows, key=lambda r: self.data[r][0])]
        elif self.kind == "merge":
            for x in range(1, 7):
                source, dest = [r for r in self.rows if self.data[r][0] == x]
                actions.append(f"{s['merge']} {source} {dest}")
        elif self.kind == "restore":
            actions += [f"{s['restore']} {r} {self.code}" for r in self.rows if self.data[r][0] != self.data[r][1]]
        elif self.kind == "join":
            for a in self.left:
                b = next(b for b in self.right if self.data[b][0] == self.data[a][0])
                actions.append(f"{s['bind']} {a} {b}")
        elif self.kind == "balance":
            scale = self.p.get("unit_scale", 10) if "units" in m else 1
            for r in self.rows:
                current, target, _ = self.data[r]
                if current > target:
                    actions += [f"{s['focus']} {r}", f"{s['transfer']} {(current - target) * scale}"]
        elif self.kind == "walk":
            actions += [f"{s['hop']} {r}" for r in self.chain]
        elif self.kind == "swap":
            actions += [f"{s['swap']} {r} {self.data[r][1]}" for r in self.left]
        if "mode_switch" in m:
            actions.append(f"{s['mode']} 0")
        actions.append(s["commit"] if "commit" in m else s["finish"])
        return actions
