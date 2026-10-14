"""Seeded grid adventures with nineteen independently configurable mechanics.

Terrain is immutable; actor, crates, collected cells and changed terrain live in
an immutable state shared by the player and the breadth-first shortest solver.
See docs/engines/T1.md for the configuration and composition rules.
"""
from collections import deque
from dataclasses import dataclass, replace
import random

from ratchet.core import Instance as BaseInstance


DIRS = {"U": (-1, 0), "D": (1, 0), "L": (0, -1), "R": (0, 1)}
MECHANICS = (
    "lethal_tile", "slide_tile", "teleport_pair", "ordered_switches",
    "one_way", "push_box", "pickup_barrier", "pressure_plate", "timed_gate",
    "mirror_zone", "crumbling_floor", "carry_limit",
    "toggle_gate", "guarded_tile", "conveyor_tile", "item_transform",
    "visit_limit", "directional_fatal", "paired_delivery",
)


def _generate(spec, seed):
    p, s = spec["params"], spec["skin"]
    if "layout" in p:
        return p["layout"]
    rng = random.Random(seed)
    if p["generator"] == "workshop":
        grid = [list(row) for row in p["template"]]
        start = next((r, c) for r, row in enumerate(grid) for c, tile in enumerate(row) if tile == "@")
        grid[start[0]][start[1]] = s["floor"]
        for group in p.get("scatter", []):
            cells = [tuple(cell) for cell in group["cells"]]
            rng.shuffle(cells)
            for symbol in group["symbols"]:
                r, c = cells.pop()
                grid[r][c] = symbol
        return {"grid": ["".join(row) for row in grid], "start": list(start)}
    size = p.get("size", 11)
    g = [[s["wall"] if r in (0, size - 1) or c in (0, size - 1)
          else s["floor"] for c in range(size)] for r in range(size)]
    if p["generator"] == "prototype":
        rr, rc = rng.randint(2, size - 5), rng.randint(2, size - 5)
        for r in range(rr, rr + 3):
            for c in range(rc, rc + 3):
                g[r][c] = s["wall"]
        g[rr + 1][rc + 1] = s["item"]
        dr, dc = rng.choice([(0, 1), (2, 1), (1, 0), (1, 2)])
        g[rr + dr][rc + dc] = s["bar"]
        reserved = {(r, c) for r in range(rr - 1, rr + 4)
                    for c in range(rc - 1, rc + 4)}
        free = [(r, c) for r in range(1, size - 1)
                for c in range(1, size - 1) if (r, c) not in reserved]
        rng.shuffle(free)
        def put(symbol, n=1):
            for _ in range(n):
                r, c = free.pop()
                g[r][c] = symbol
        start = free.pop()
        # The starting neighbourhood remains ordinary ground. Danger is
        # placed farther away, rather than disabled for an initial grace time.
        def put_distant(symbol, n, radius):
            candidates = [pos for pos in free if sum(abs(a-b) for a, b in zip(pos, start)) > radius]
            rng.shuffle(candidates)
            for r, c in candidates[:n]:
                free.remove((r, c))
                g[r][c] = symbol
        put(s["wall"], p.get("interior_walls", 6))
        put_distant(s["hurt"], p.get("hurt_count", 6), 3)
        put_distant(s["glide"], p.get("glide_count", 7), 3)
        put_distant(s["pair"], 2, 3)
        for role in ("a", "b", "c", "end"):
            put(s[role])
    elif p["generator"] == "crate_chamber":
        # A partition puts the crate and plate beyond the item barrier. A
        # small sealed room holds the second item behind the plate barrier.
        mid = size // 2
        for r in range(1, size - 1):
            g[r][mid] = s["wall"]
        entrance = rng.randint(2, size - 3)
        g[entrance][mid] = s["bar"]
        rr, rc = rng.randint(1, size - 4), size - 4
        for r in range(rr, rr + 3):
            for c in range(rc, rc + 3):
                g[r][c] = s["wall"]
        g[rr + 1][rc + 1] = s["item"]
        dr, dc = rng.choice([(0, 1), (2, 1), (1, 0)])
        g[rr + dr][rc + dc] = s["bar2"]
        left = [(r, c) for r in range(1, size - 1)
                for c in range(1, mid) if g[r][c] == s["floor"]]
        right = [(r, c) for r in range(1, size - 1)
                 for c in range(mid + 1, size - 1)
                 if g[r][c] == s["floor"]]
        rng.shuffle(left)
        rng.shuffle(right)
        start = left.pop()
        for role in ("token", "end"):
            r, c = left.pop()
            g[r][c] = s[role]
        for role in ("box", "plate"):
            r, c = right.pop()
            g[r][c] = s[role]
        for free, count in ((left, p.get("left_hurt", 3)),
                            (right, p.get("right_hurt", 2))):
            distant = [pos for pos in free if sum(abs(a-b) for a, b in zip(pos, start)) > 3]
            for r, c in distant[-count:] if count else []:
                g[r][c] = s["hurt"]
    else:
        raise ValueError("Unknown T1 layout generator")
    # Reflections/rotations give the chamber no fixed compass orientation.
    turns, reflected = rng.randrange(4), rng.randrange(2)
    if reflected:
        g = [row[::-1] for row in g]
        start = (start[0], size - 1 - start[1])
    for _ in range(turns):
        g = [list(row) for row in zip(*g[::-1])]
        start = (start[1], size - 1 - start[0])
    return {"grid": ["".join(row) for row in g], "start": list(start)}


@dataclass(frozen=True)
class State:
    pos: tuple
    sequence: int = 0
    inventory: tuple = ()
    collected: frozenset = frozenset()
    opened: frozenset = frozenset()
    boxes: tuple = ()
    fallen: frozenset = frozenset()
    phase: int = 0
    toggled: frozenset = frozenset()
    visits: tuple = ()
    delivered: frozenset = frozenset()
    visited: frozenset = frozenset()


class Instance(BaseInstance):
    def __init__(self, spec, seed):
        super().__init__(spec["life"])
        self.spec, self.seed = spec, seed
        self.skin, self.params = spec["skin"], spec["params"]
        self.enabled = frozenset(spec["mechanics"])
        unknown = self.enabled.difference(MECHANICS)
        if unknown:
            raise ValueError(f"Unknown T1 mechanics: {sorted(unknown)}")
        self.rules = self.params.get("rules", {})
        layout = _generate(spec, seed)
        grid = [list(row) for row in layout["grid"]]
        self.height, self.width = len(grid), len(grid[0])
        if any(len(row) != self.width for row in grid):
            raise ValueError("Grid must be rectangular")
        boxes = {tuple(pos) for pos in layout.get("boxes", [])}
        if "push_box" in self.enabled:
            box_symbol = self.rules["push_box"]["symbol"]
            for r, row in enumerate(grid):
                for c, tile in enumerate(row):
                    if tile == box_symbol:
                        boxes.add((r, c))
                        row[c] = self.skin["floor"]
        self.grid = tuple(tuple(row) for row in grid)
        self.state = State(tuple(layout["start"]), boxes=tuple(sorted(boxes)))
        self.locations = {}
        for r, row in enumerate(self.grid):
            for c, tile in enumerate(row):
                self.locations.setdefault(tile, []).append((r, c))
        self.pairs = {}
        if "teleport_pair" in self.enabled:
            for pair in self.rules["teleport_pair"]["pairs"]:
                points = [tuple(x) for x in pair.get("cells", [])]
                if not points:
                    points = self.locations.get(pair["symbol"], [])
                if len(points) != 2:
                    raise ValueError("Each pair must have exactly two cells")
                a, b = points
                self.pairs.update({a: b, b: a})
        self.period = 1
        if "timed_gate" in self.enabled:
            from math import lcm
            for rule in self.rules["timed_gate"]["gates"]:
                self.period = lcm(self.period, 2 * rule["interval"])
        self.state = replace(self.state, phase=self.params.get("initial_phase", 0) % self.period)

    def _tile(self, pos):
        r, c = pos
        if not (0 <= r < self.height and 0 <= c < self.width):
            return self.skin["wall"]
        return self.grid[r][c]

    def _symbols(self, mechanic):
        return self.rules.get(mechanic, {}).get("symbols", [])

    def _plate_active(self, st, symbol):
        for plate in self.rules.get("pressure_plate", {}).get("plates", []):
            if plate["symbol"] != symbol:
                continue
            mode = plate.get("occupants", "either")
            occupants = set(st.boxes) if mode != "player" else set()
            if mode != "box":
                occupants.add(st.pos)
            return any(pos in occupants for pos in self.locations.get(symbol, []))
        return False

    def _bar_active(self, st, symbol):
        if "pressure_plate" not in self.enabled:
            return False
        for gate in self.rules["pressure_plate"].get("gates", []):
            if gate["symbol"] == symbol:
                active = [self._plate_active(st, x) for x in gate["plates"]]
                return all(active) if gate.get("all", True) else any(active)
        return False

    def _can_leave(self, pos, direction):
        if "one_way" not in self.enabled:
            return True
        return not any(self._tile(pos) == rule["symbol"]
                       and rule.get("mode", "entry") in ("exit", "both")
                       and direction != DIRS[rule["direction"]]
                       for rule in self.rules["one_way"]["lanes"])

    def _passable(self, st, pos, direction, actor=True):
        """Return passability and any inventory/opened changes on entry."""
        tile = self._tile(pos)
        if tile == self.skin["wall"] or pos in st.fallen:
            return False, st
        if "one_way" in self.enabled:
            for rule in self.rules["one_way"]["lanes"]:
                if tile == rule["symbol"] and rule.get("mode", "entry") in ("entry", "both"):
                    if direction != DIRS[rule["direction"]]:
                        return False, st
        if "ordered_switches" in self.enabled:
            rule = self.rules["ordered_switches"]
            if tile in rule.get("bars", []) and st.sequence < len(rule["order"]):
                return False, st
        if "pressure_plate" in self.enabled:
            for rule in self.rules["pressure_plate"].get("gates", []):
                if tile == rule["symbol"] and not self._bar_active(st, tile):
                    return False, st
        if "timed_gate" in self.enabled:
            for rule in self.rules["timed_gate"]["gates"]:
                if tile == rule["symbol"]:
                    phase = (st.phase + rule.get("offset", 0)) % (2 * rule["interval"])
                    if phase >= rule.get("open_for", rule["interval"]):
                        return False, st
        if "toggle_gate" in self.enabled:
            for group in self.rules["toggle_gate"]["groups"]:
                for gate in group["gates"]:
                    if tile == gate["symbol"] and ((group["trigger"] in st.toggled) != gate.get("on", True)):
                        return False, st
        if "pickup_barrier" in self.enabled:
            for rule in self.rules["pickup_barrier"]["barriers"]:
                if tile == rule["symbol"] and tile not in st.opened:
                    if not actor or st.inventory.count(rule["item"]) < rule.get("count", 1):
                        return False, st
                    inventory = list(st.inventory)
                    if rule.get("consume", True):
                        for _ in range(rule.get("count", 1)):
                            inventory.remove(rule["item"])
                    st = replace(st, inventory=tuple(inventory), opened=st.opened | {tile})
        if actor and "carry_limit" in self.enabled and pos not in st.collected:
            for item in self.params.get("items", []):
                if tile == item["symbol"]:
                    if len(st.inventory) + item.get("count", 1) > self.rules["carry_limit"]["capacity"]:
                        return False, st
        return True, st

    def _advance(self, st, action):
        """Pure move transition, also used verbatim by the shortest solver."""
        dr, dc = DIRS[action]
        if "mirror_zone" in self.enabled:
            for zone in self.rules["mirror_zone"]["zones"]:
                if self._tile(st.pos) == zone["symbol"] or st.pos in [tuple(p) for p in zone.get("cells", [])]:
                    axes = zone.get("axes", "both")
                    dr = -dr if axes in ("both", "vertical") else dr
                    dc = -dc if axes in ("both", "horizontal") else dc
        outcome = "nothing happens"
        forced_seen = set()
        while True:
            signature = (st, dr, dc)
            if signature in forced_seen:
                break
            forced_seen.add(signature)
            if not self._can_leave(st.pos, (dr, dc)):
                break
            dest = (st.pos[0] + dr, st.pos[1] + dc)
            allowed, candidate = self._passable(st, dest, (dr, dc))
            if not allowed:
                break
            if dest in st.boxes:
                if not self._can_leave(dest, (dr, dc)):
                    break
                beyond = (dest[0] + dr, dest[1] + dc)
                allowed, _ = self._passable(st, beyond, (dr, dc), actor=False)
                if not allowed or beyond in st.boxes:
                    break
                candidate = replace(candidate, boxes=tuple(sorted(
                    (set(st.boxes) - {dest}) | {beyond})))
            if "crumbling_floor" in self.enabled and self._tile(st.pos) in self._symbols("crumbling_floor"):
                candidate = replace(candidate, fallen=candidate.fallen | {st.pos})
            st = replace(candidate, pos=dest)
            outcome = "something shifts"
            tile = self._tile(dest)
            tracked = {pred["symbol"] for pred in self.params.get("progress", []) + self.params.get("completion", [])
                       if pred["kind"] == "visited"}
            if tile in tracked:
                st = replace(st, visited=st.visited | {tile})
            if "lethal_tile" in self.enabled and tile in self._symbols("lethal_tile"):
                outcome = "everything stops"
                break
            if "guarded_tile" in self.enabled:
                if any(tile == rule["symbol"] and rule["item"] not in st.inventory
                       for rule in self.rules["guarded_tile"]["tiles"]):
                    outcome = "everything stops"
                    break
            if "directional_fatal" in self.enabled:
                if any(tile == rule["symbol"] and (dr, dc) != DIRS[rule["direction"]]
                       for rule in self.rules["directional_fatal"]["tiles"]):
                    outcome = "everything stops"
                    break
            if "visit_limit" in self.enabled:
                visits = dict(st.visits)
                for rule in self.rules["visit_limit"]["tiles"]:
                    if tile == rule["symbol"]:
                        visits[dest] = min(visits.get(dest, 0) + 1, rule["limit"] + 1)
                        if visits[dest] > rule["limit"]:
                            outcome = "everything stops"
                st = replace(st, visits=tuple(sorted(visits.items())))
                if outcome == "everything stops":
                    break
            if dest in self.pairs:
                st = replace(st, pos=self.pairs[dest])
                break
            if "ordered_switches" in self.enabled:
                order = self.rules["ordered_switches"]["order"]
                if tile in order and st.sequence < len(order):
                    index = order.index(tile)
                    if index >= st.sequence:
                        st = replace(st, sequence=st.sequence + 1 if index == st.sequence else 0)
            if "toggle_gate" in self.enabled:
                for group in self.rules["toggle_gate"]["groups"]:
                    if tile == group["trigger"]:
                        st = replace(st, toggled=st.toggled ^ {tile})
            if dest not in st.collected:
                for item in self.params.get("items", []):
                    if tile == item["symbol"]:
                        st = replace(st, inventory=tuple(sorted(st.inventory +
                            (tile,) * item.get("count", 1))), collected=st.collected | {dest})
                        break
            if "item_transform" in self.enabled:
                for rule in self.rules["item_transform"]["tiles"]:
                    if tile == rule["symbol"] and st.inventory.count(rule["input"]) >= rule.get("count", 1):
                        inventory = list(st.inventory)
                        for _ in range(rule.get("count", 1)):
                            inventory.remove(rule["input"])
                        inventory.append(rule["output"])
                        st = replace(st, inventory=tuple(sorted(inventory)))
                        break
            if "paired_delivery" in self.enabled:
                for rule in self.rules["paired_delivery"]["pads"]:
                    if (tile == rule["symbol"] and tile not in st.delivered and rule["item"] in st.inventory
                            and (not rule.get("after") or rule["after"] in st.delivered)):
                        inventory = list(st.inventory)
                        inventory.remove(rule["item"])
                        st = replace(st, inventory=tuple(inventory), delivered=st.delivered | {tile})
            if self._is_complete(st):
                outcome = "all marks lit"
                break
            conveyors = self.rules.get("conveyor_tile", {}).get("tiles", []) if "conveyor_tile" in self.enabled else []
            conveyor = next((rule for rule in conveyors if rule["symbol"] == tile), None)
            if conveyor:
                dr, dc = DIRS[conveyor["direction"]]
            elif "slide_tile" not in self.enabled or tile not in self._symbols("slide_tile"):
                break
        return replace(st, phase=(st.phase + 1) % self.period), outcome

    def _predicate(self, st, pred):
        kind = pred["kind"]
        if kind == "sequence":
            return st.sequence >= pred["count"]
        if kind == "collected":
            return any(self._tile(pos) == pred["symbol"] for pos in st.collected)
        if kind == "holding":
            return st.inventory.count(pred["symbol"]) >= pred.get("count", 1)
        if kind == "opened":
            return pred["symbol"] in st.opened
        if kind == "toggled":
            return (pred["symbol"] in st.toggled) == pred.get("on", True)
        if kind == "delivered":
            return pred["symbol"] in st.delivered
        if kind == "visited":
            return pred["symbol"] in st.visited
        if kind == "plate":
            return self._plate_active(st, pred["symbol"])
        if kind == "at":
            return self._tile(st.pos) == pred["symbol"]
        raise ValueError(f"Unknown progress predicate: {kind}")

    def _stage(self, st):
        stage = 0
        for pred in self.params.get("progress", []):
            if not self._predicate(st, pred):
                break
            stage += 1
        return min(stage, 4)

    def _is_complete(self, st):
        conditions = self.params.get("completion", [])
        return bool(conditions) and self._stage(st) == len(self.params.get("progress", [])) \
            and all(self._predicate(st, pred) for pred in conditions)

    def _apply(self, action):
        if action not in DIRS:
            # Ill-formed actions still advance the periodic terrain's clock.
            self.state = replace(self.state, phase=(self.state.phase + 1) % self.period)
            return None
        self.state, feedback = self._advance(self.state, action)
        self.dead = feedback == "everything stops"
        self.won = feedback == "all marks lit"
        return feedback

    def _progress(self):
        return self._stage(self.state)

    def legal_actions(self):
        return list(DIRS)

    def _state_text(self):
        st = self.state
        rows = []
        for r, row in enumerate(self.grid):
            chars = []
            for c, tile in enumerate(row):
                pos = (r, c)
                if pos in st.fallen:
                    tile = self.skin["wall"]
                elif pos in st.collected or tile in st.opened or tile in st.delivered or self._bar_active(st, tile):
                    tile = self.skin["floor"]
                elif "ordered_switches" in self.enabled:
                    rule = self.rules["ordered_switches"]
                    if tile in rule.get("bars", []) and st.sequence == len(rule["order"]):
                        tile = self.skin["floor"]
                    elif tile in rule["order"] and rule["order"].index(tile) < st.sequence:
                        tile = tile.upper()
                if pos in st.boxes:
                    tile = self.rules["push_box"]["symbol"]
                if pos == st.pos:
                    tile = "@"
                chars.append(tile)
            rows.append("".join(chars))
        rows.append("holding: " + ("".join(st.inventory) or "-"))
        if "timed_gate" in self.enabled:
            rows.append(f"phase: {st.phase}")
        if "toggle_gate" in self.enabled:
            rows.append("levels: " + " ".join(f"{g['trigger']}:{int(g['trigger'] in st.toggled)}"
                        for g in self.rules["toggle_gate"]["groups"]))
        if "visit_limit" in self.enabled:
            rows.append("counts: " + " ".join(f"{r},{c}:{n}" for (r, c), n in st.visits))
        if "paired_delivery" in self.enabled:
            rows.append("placed: " + ("".join(sorted(st.delivered)) or "-"))
        return "\n".join(rows)


def make_instance(spec, seed):
    return Instance(spec, seed)


def solve(spec, seed):
    """Breadth-first search over rule state; every returned action is needed."""
    inst = make_instance(spec, seed)
    initial = inst.state
    parents = {initial: None}
    queue = deque([initial])
    while queue:
        st = queue.popleft()
        for action in DIRS:
            nxt, outcome = inst._advance(st, action)
            if outcome == "everything stops":
                continue
            if outcome == "all marks lit":
                actions = [action]
                while parents[st] is not None:
                    st, previous = parents[st]
                    actions.append(previous)
                return actions[::-1]
            if nxt not in parents:
                parents[nxt] = (st, action)
                queue.append(nxt)
    raise ValueError(f"T1 instance {seed} has no solution")
