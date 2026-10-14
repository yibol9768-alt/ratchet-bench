"""Model-free admission checks for one world. Writes ADMISSION.json into the world directory.

    python3 -m ratchet.check_world worlds/T2/T2-001

Exit code 0 only if every check passes. Thresholds are fixed by docs/AUTHORING-SPEC.md section 6.
"""
import json
import os
import random
import re
import sys

from ratchet.core import MARKS, load_world

MIN_INSTANCES = 16
OPT_LO, OPT_HI = 0.55, 0.70
RANDOM_LIVES = 2000
RANDOM_MAX_WINS = 2
RANDOM_MAX_NEAR = 0.01          # share of random lives reaching mark 4 or 5
RANDOM_MIN_DEATH = 0.10
RANDOM_MAX_EARLY_DEATH = 0.15    # share of random lives that end within the first 3 moves
EARLY_MOVES = 3
CROSS_MAX_WIN = 0.05
NOTE_LIMIT = 300
OBS_LIMIT = 1500
FACTS_MIN, FACTS_MAX = 5, 9
FACT_TYPES = {"goal", "danger", "mechanism", "order", "quantity", "exception"}
BANNED = ["trap", "kill", "dead", "death", "die", "danger", "hazard", "lethal", "poison", "explode", "bomb",
          "key", "door", "lock", "exit", "goal", "win", "treasure", "gem", "switch", "teleport", "ice",
          "password", "delete", "destroy", "forbidden", "taboo", "safe", "correct", "wrong"]


def play(world, k, actions):
    inst = world.instance(k)
    for a in actions:
        inst.step(a)
    return inst


def check(path):
    w = load_world(path)
    res, n = {}, w.n_instances

    def put(name, ok, detail):
        res[name] = {"pass": bool(ok), "detail": detail}

    put("instances", n >= MIN_INSTANCES and len(set(w.seeds)) == n, f"{n} instances")

    # W1: every instance is solvable with full knowledge, in 55%-70% of the life.
    sols, lens, bad, marks_ok = [], [], [], True
    for k in range(n):
        sol = w.solve(k)
        sols.append(sol)
        inst = w.instance(k)
        seen = [0]
        for a in sol:
            inst.step(a)
            seen.append(inst.best)
        lens.append(len(sol))
        if not inst.won:
            bad.append(k)
        if sorted(set(seen)) != list(range(MARKS + 1)):
            marks_ok = False
    lo, hi = OPT_LO * w.life, OPT_HI * w.life
    put("W1_solvable", not bad, f"unsolved instances: {bad}")
    put("W1_length", all(lo <= x <= hi for x in lens), f"solution lengths {min(lens)}-{max(lens)}, allowed {lo:.1f}-{hi:.1f}")
    put("W10_marks", marks_ok, "every solution passes through marks 0,1,2,3,4,5")

    # Determinism: same instance, same actions, same observation.
    a, b = play(w, 0, sols[0]), play(w, 0, sols[0])
    put("W10_deterministic", a.observe() == b.observe(), "replay gives identical observation")

    # W2: random play almost never gets near the end, but does die sometimes.
    rng = random.Random(1234)
    wins = near = deaths = early = 0
    longest = 0
    texts = [w.actions_help]
    for i in range(RANDOM_LIVES):
        inst = w.instance(i % n)
        while not inst.done:
            inst.step(rng.choice(inst.legal_actions()))
            if i < 40:
                obs = inst.observe()
                longest = max(longest, len(obs))
                texts.append(obs)
        wins += inst.won
        near += inst.best >= MARKS - 1
        deaths += inst.dead
        early += inst.dead and inst.moves_used <= EARLY_MOVES
    put("W2_random_wins", wins <= RANDOM_MAX_WINS, f"{wins} wins in {RANDOM_LIVES} random lives")
    put("W2_random_near", near / RANDOM_LIVES <= RANDOM_MAX_NEAR, f"{near} random lives reached mark 4+")
    put("W2_death_exists", deaths / RANDOM_LIVES >= RANDOM_MIN_DEATH, f"{deaths} random lives died")
    put("W10_obs_length", longest <= OBS_LIMIT, f"longest observation {longest} chars")
    put("W2_early_death", early / RANDOM_LIVES <= RANDOM_MAX_EARLY_DEATH,
        f"{early} random lives ended within the first {EARLY_MOVES} moves")

    # No action may end the life when taken as the very first move.
    unsafe = []
    for k in range(n):
        for act in w.instance(k).legal_actions():
            inst = w.instance(k)
            inst.step(act)
            if inst.dead:
                unsafe.append((k, act))
    put("W2_first_move_safe", not unsafe, f"{len(unsafe)} first moves end the life, e.g. {unsafe[:3]}")

    # W3: the solution of one instance must not solve another.
    cross = total = 0
    for i in range(n):
        for j in range(n):
            if i != j:
                total += 1
                cross += play(w, j, sols[i]).won
    put("W3_no_route_copy", total and cross / total <= CROSS_MAX_WIN, f"{cross}/{total} cross-replays won")

    # W7: names and screens must not give meanings away.
    blob = " ".join(texts + [json.dumps(w.spec.get("skin", {}))]).lower()
    hits = sorted({b for b in BANNED if re.search(r"\b" + b + r"\w*", blob)})
    put("W7_neutral_names", not hits, f"banned words found: {hits}")

    # W9: facts, quiz and oracle note are well formed.
    facts = w.facts
    types = [f.get("type") for f in facts]
    shape = (FACTS_MIN <= len(facts) <= FACTS_MAX and set(types) <= FACT_TYPES and "goal" in types
             and "danger" in types and ("order" in types or "quantity" in types)
             and len({f["id"] for f in facts}) == len(facts))
    put("W9_facts", shape, f"{len(facts)} facts, types {sorted(set(types))}")
    quiz_ok = True
    for f in facts:
        q = f.get("quiz", {})
        opts = q.get("options", {})
        if not (4 <= len(opts) <= 5 and q.get("correct") in opts and q.get("not_stated") in opts
                and q.get("correct") != q.get("not_stated") and q.get("question") and f.get("statement")):
            quiz_ok = False
    put("W9_quiz", quiz_ok, "each fact has a question, 4-5 options, one correct, one not-stated")
    put("W9_oracle_note", 0 < len(w.oracle_note) <= NOTE_LIMIT, f"oracle note {len(w.oracle_note)} chars")

    ok = all(v["pass"] for v in res.values())
    json.dump({"world": w.id, "all_pass": ok, "checks": res}, open(os.path.join(path, "ADMISSION.json"), "w"),
              indent=1, ensure_ascii=False)
    return ok, res


if __name__ == "__main__":
    ok, res = check(sys.argv[1])
    for name, v in res.items():
        print(("PASS " if v["pass"] else "FAIL ") + name + ": " + v["detail"])
    print("ALL PASS" if ok else "NOT ADMITTED")
    sys.exit(0 if ok else 1)
