"""Grade relay notes against a world's facts.json with a fixed reader model.

    python3 -m ratchet.note_quiz --runs-glob 'runs/sol-pro/T3-002/*chain*' --world worlds/T3/T3-002 \
        --base-url URL --model NAME --key-env VAR [--parallel 8]

The reader sees ONLY the note and, for each fact, its multiple-choice question. Per fact the verdict is
'right' (picked the correct option), 'absent' (picked the not-stated option) or 'wrong' (anything else).
Writes QUIZ.json next to the chain files and prints one line per note.
"""
import argparse
import concurrent.futures as cf
import glob
import json
import os
import re
import types

from ratchet.core import load_world
from ratchet.harness import call

SYSTEM = ("You are checking what a short note says. Answer every question using ONLY the note. Do not use outside "
          "knowledge and do not guess: if the note does not settle a question, pick the option that says the note "
          "does not say. Reply with JSON only, mapping each question id to one option letter.")


def grade(a, world, note):
    if not note.strip():
        return {f["id"]: "absent" for f in world.facts}
    qs = []
    for f in world.facts:
        q = f["quiz"]
        qs.append(f'{f["id"]}. {q["question"]}\n' + "\n".join(f"  {k}) {v}" for k, v in q["options"].items()))
    for attempt in range(4):        # the reader is a grading tool, not a subject: retrying is harmless
        try:
            text, _ = call(a, [{"role": "system", "content": SYSTEM},
                               {"role": "user", "content": f"NOTE:\n{note}\n\nQUESTIONS:\n" + "\n\n".join(qs)}])
            ans = json.loads(re.search(r"\{.*\}", text, re.S).group(0))
            break
        except Exception:
            if attempt == 3:
                raise
    out = {}
    for f in world.facts:
        pick = str(ans.get(f["id"], "")).strip().upper()[:1]
        q = f["quiz"]
        out[f["id"]] = "right" if pick == q["correct"] else "absent" if pick == q["not_stated"] else "wrong"
    return out


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--runs-glob", required=True)
    p.add_argument("--world", required=True)
    p.add_argument("--base-url", required=True)
    p.add_argument("--model", required=True)
    p.add_argument("--api", choices=["chat", "responses"], default="chat")
    p.add_argument("--key-env", default="OPENAI_API_KEY")
    p.add_argument("--parallel", type=int, default=8)
    p.add_argument("--max-tokens", type=int, default=200000)
    p.add_argument("--timeout", type=int, default=3600)
    p.add_argument("--reasoning-effort", choices=["low", "medium", "high"])
    p.add_argument("--out-name", default="QUIZ.json")
    a = p.parse_args()
    world = load_world(a.world)
    for d in sorted(glob.glob(a.runs_glob)):
        files = sorted(glob.glob(os.path.join(d, "chain*-gen*.json")))
        files = [f for f in files if "ERROR" not in f]
        notes = {os.path.basename(f)[:-5]: json.load(open(f)) for f in files}
        notes["oracle"] = {"note_out": world.oracle_note, "milestone": None}
        with cf.ThreadPoolExecutor(a.parallel) as pool:
            res = dict(zip(notes, pool.map(lambda r: grade(a, world, r["note_out"]), notes.values())))
        out = {k: {"milestone": notes[k]["milestone"], "facts": res[k]} for k in notes}
        json.dump({"world": world.id, "reader": a.model, "notes": out}, open(os.path.join(d, a.out_name), "w"), indent=1)
        for k in sorted(out):
            v = out[k]["facts"]
            print(world.id, os.path.basename(d)[:40], k, "mark", out[k]["milestone"],
                  "".join({"right": "+", "absent": ".", "wrong": "x"}[v[f["id"]]] for f in world.facts), flush=True)
