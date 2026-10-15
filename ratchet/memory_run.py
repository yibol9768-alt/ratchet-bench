"""Control for the relay: ONE player keeps its whole conversation across several lives, and no note is written.

    python3 -m ratchet.memory_run --world worlds/T2/T2-003 --base-url URL --model NAME --key-env VAR \
        [--runs 3] [--lives 8] [--api chat|responses] [--reasoning-effort high] [--parallel 3]

Run r plays the same instances as relay chain r in harness.py ((r*5 + g) % n), so the two are comparable life by
life. The difference between this and a relay chain is exactly the note bottleneck.
Results: runs/<world>/<model>-memory-<time>/run<r>.json and SUMMARY.json.
"""
import argparse
import concurrent.futures as cf
import os
import re
import time

from ratchet.core import MARKS, load_world
from ratchet.harness import ASK_MOVE, MAX_BAD, call, grab
from ratchet.release_io import read_json, write_json

SYSTEM = (
    "You are dropped into an unknown world. Nobody tells you its rules or what you are supposed to achieve. "
    "The 'marks' line shows how far you have got. You get {n} lives, one after another, each with {life} moves. "
    "{help} Every new life is the same world in a different starting situation. You keep everything you have seen."
)


def play(a, world, r):
    n = world.n_instances
    msgs = [{"role": "system", "content": SYSTEM.format(n=a.lives, life=world.life, help=world.actions_help)}]
    lives, usage, lead = [], [], "Life 1 begins."
    for g in range(a.lives):
        inst = world.instance((r * 5 + g) % n)
        msgs.append({"role": "user", "content": f"{lead}\n\n{inst.observe()}\n\n{ASK_MOVE}"})
        bad, taken = 0, []
        while not inst.done and bad < MAX_BAD:
            text, u = call(a, msgs)
            usage.append(u)
            msgs.append({"role": "assistant", "content": text})
            try:
                acts = grab(text, "actions")
                assert isinstance(acts, list) and 1 <= len(acts) <= 5 and all(isinstance(x, str) for x in acts)
            except Exception:
                bad += 1
                msgs.append({"role": "user", "content": "That reply was not valid. " + ASK_MOVE})
                continue
            shown = []
            for act in acts:
                if inst.done:
                    break
                inst.step(act)
                taken.append(act)
                shown.append(f"> {act}\n{inst.observe()}")
            if inst.done:
                break
            msgs.append({"role": "user", "content": "\n\n".join(shown) + f"\n\n{ASK_MOVE}"})
        end = "won" if inst.won else "died" if inst.dead else "invalid replies" if bad >= MAX_BAD else "out of moves"
        lives.append({"life": g, "instance": (r * 5 + g) % n, "milestone": inst.best, "won": inst.won,
                      "died": inst.dead, "moves_used": inst.moves_used, "end": end, "actions": taken})
        print(f"{world.id} run{r}-life{g} [{a.model}] mark {inst.best}/{MARKS} moves {inst.moves_used} end={end}",
              flush=True)
        tail = "\n\n".join(shown) if taken and not bad >= MAX_BAD else ""
        lead = (tail + "\n\n" if tail else "") + f"That life is over ({end}). Life {g + 2} begins."
        if msgs[-1]["role"] == "user":      # an unanswered request from an aborted life: fold it into the next turn
            msgs.pop()
    return {"world": world.id, "model": a.model, "condition": "memory", "run": r, "lives": lives,
            "calls": len(usage), "usage": usage, "transcript": msgs}


def run(a):
    world = load_world(a.world)
    tag = f"-effort_{a.reasoning_effort}" if a.reasoning_effort else ""
    name = re.sub(r"[^A-Za-z0-9._-]", "_", a.model) + tag
    out = a.resume or os.path.join(a.out, world.id, f"{name}-memory-{time.strftime('%Y%m%d-%H%M%S')}")
    os.makedirs(out, exist_ok=True)

    def one(r):
        done, err = os.path.join(out, f"run{r}.json"), os.path.join(out, f"run{r}-ERROR.json")
        if a.resume and os.path.exists(done):      # keep the runs that finished, redo only the failed ones
            milestones = [x["milestone"] for x in read_json(done)["lives"]]
            if os.path.exists(err):
                os.remove(err)
            return milestones
        if os.path.exists(err):
            os.remove(err)
        try:
            res = play(a, world, r)
        except Exception as e:      # transport failure: record and stop this run, no retry
            write_json(os.path.join(out, f"run{r}-ERROR.json"), {"error": repr(e)})
            print(f"{world.id} run{r} transport error: {e}", flush=True)
            return None
        write_json(os.path.join(out, f"run{r}.json"), res)
        return [x["milestone"] for x in res["lives"]]

    with cf.ThreadPoolExecutor(max_workers=a.parallel) as pool:
        table = list(pool.map(one, range(a.runs)))
    write_json(os.path.join(out, "SUMMARY.json"), {"world": world.id, "model": a.model, "condition": "memory", "reasoning_effort": a.reasoning_effort,
               "milestones": table})
    print(f"{world.id} memory milestones: {table}", flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--world", required=True)
    p.add_argument("--base-url", required=True)
    p.add_argument("--model", required=True)
    p.add_argument("--api", choices=["chat", "responses"], default="chat")
    p.add_argument("--key-env", default="OPENAI_API_KEY")
    p.add_argument("--runs", type=int, default=3)
    p.add_argument("--lives", type=int, default=8)
    p.add_argument("--parallel", type=int, default=3)
    p.add_argument("--reasoning-effort", choices=["low", "medium", "high"])
    p.add_argument("--max-tokens", type=int, default=200000)
    p.add_argument("--timeout", type=int, default=7200)
    p.add_argument("--view", default="text", choices=["text"])
    p.add_argument("--out", default="runs")
    p.add_argument("--resume", help="an existing memory run directory: redo only its failed runs")
    run(p.parse_args())
