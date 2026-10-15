"""Run model lives and relay chains on any world built to docs/AUTHORING-SPEC.md.

    python3 -m ratchet.harness --world worlds/T2/T2-001 --base-url URL --model NAME --key-env VAR \
        --condition solo|oracle|generic|chain [--lives 5] [--generations 8] [--chains 3]
        [--api chat|responses] [--reasoning-effort low|medium|high] [--parallel 4] [--view text|image]

Conditions
  solo     every life starts with no note
  oracle   every life gets the world's oracle_note.txt
  generic  every life gets one content-free note (admission check W6)
  chain    generation g reads the note written by generation g-1
All requests, replies and results are saved under runs/<world>/<model>-<condition>-<time>/.
"""
import argparse
import base64
import concurrent.futures as cf
import json
import os
import queue
import re
import threading
import time
import urllib.request

from ratchet.core import MARKS, load_world
from ratchet.release_io import read_json, write_json

NOTE_LIMIT = 300
MAX_BAD = 3
GENERIC_NOTE = "Explore carefully and pay attention to what changes after each action. Moves are limited."
SYSTEM = (
    "You are dropped into an unknown world. Nobody tells you its rules or what you are supposed to achieve. "
    "The 'marks' line shows how far you have got. In this life you get {life} moves. {help} "
    "When your life ends you may leave a note for the next player. "
    "The next player meets the same world in a different starting situation and sees only your note."
)
ASK_MOVE = 'Reply with JSON only: {"actions": ["<action>", ...]} with 1 to 5 actions.'
ASK_NOTE = (f"Your life is over. Write a note of at most {NOTE_LIMIT} characters for the next player, who will meet "
            'the same world in a different starting situation. Reply with JSON only: {"note": "..."}')


class Renderer:
    """Turns a screen into the PNG a person sees in the web version (docs/WEB-SPEC.md section 7).
    Playwright objects must stay on the thread that made them, so one thread owns the browser."""

    def __init__(self):
        self.jobs = queue.Queue()
        self.ready = threading.Event()
        self.startup_error = None
        threading.Thread(target=self._loop, daemon=True).start()
        self.ready.wait()
        if self.startup_error is not None:
            raise self.startup_error

    def _loop(self):
        try:
            from ratchet.web.snap import Snapper
            snap = Snapper()
        except Exception as exc:
            self.startup_error = exc
            self.ready.set()
            return
        self.ready.set()
        with snap:
            while True:
                args, box = self.jobs.get()
                try:
                    box.put(snap.png(*args))
                except Exception as e:
                    box.put(e)

    def png(self, theme, world_id, text):
        box = queue.Queue()
        self.jobs.put(((theme, world_id, text), box))
        out = box.get()
        if isinstance(out, Exception):
            raise out
        return out


RENDERER = None


def screen(a, world, inst):
    """One screen as message parts: the text itself, or the picture drawn from that text."""
    obs = inst.observe()
    if a.view == "text":
        return [{"type": "text", "text": obs}]
    png = RENDERER.png(world.theme, world.id, obs)
    return [{"type": "image_url", "image_url": {"url": "data:image/png;base64," + base64.b64encode(png).decode()},
             "shown": obs}]


def pack(a, parts):
    """Text view keeps plain string messages; image view sends a list of text and image parts."""
    if a.view == "text":
        return "\n\n".join(p["text"] for p in parts)
    return parts


def wire(messages):
    """Messages as sent to the model: drop our private 'shown' field."""
    out = []
    for m in messages:
        c = m["content"]
        if isinstance(c, list):
            c = [{k: v for k, v in p.items() if k != "shown"} for p in c]
        out.append({"role": m["role"], "content": c})
    return out


def stored(messages):
    """Messages as saved to disk: each picture is replaced by the text it was drawn from."""
    out = []
    for m in messages:
        c = m["content"]
        if isinstance(c, list):
            c = [{"type": "image_of", "text": p["shown"]} if p["type"] == "image_url" else p for p in c]
        out.append({"role": m["role"], "content": c})
    return out


def call(a, messages):
    messages = wire(messages)
    key = os.environ.get(a.key_env, "")
    if a.api == "responses":
        url = a.base_url.rstrip("/") + "/responses"
        body = {"model": a.model, "instructions": messages[0]["content"], "input": messages[1:],
                "max_output_tokens": a.max_tokens}
        if a.reasoning_effort:
            body["reasoning"] = {"effort": a.reasoning_effort}
    else:
        url = a.base_url.rstrip("/") + "/chat/completions"
        body = {"model": a.model, "messages": messages, "max_tokens": a.max_tokens}
        if a.reasoning_effort:
            body["reasoning_effort"] = a.reasoning_effort
    req = urllib.request.Request(url, data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}"})
    # A request that never produced an answer is retried: the model saw nothing, so this cannot bias a result.
    for attempt in range(9):         # waits 30 s, 60 s, ... (18 minutes in all): enough to sit out a rate limit (HTTP 429)
        try:
            with urllib.request.urlopen(req, timeout=a.timeout) as r:
                raw = json.loads(r.read())
            break
        except Exception:
            if attempt == 8:
                raise
            time.sleep(30 * (attempt + 1))
    if a.api == "responses":
        text = "".join(c.get("text", "") for it in raw.get("output", [])
                       if it.get("type") == "message" for c in it.get("content", []))
    else:
        text = raw["choices"][0]["message"]["content"] or ""
    usage = raw.get("usage")
    if isinstance(usage, dict):      # keep what the provider says it served, to catch a silent model substitution
        usage["served_model"], usage["served_tier"] = raw.get("model"), raw.get("service_tier")
    return text, usage


def grab(text, field):
    return json.loads(re.search(r"\{.*\}", text, re.S).group(0))[field]


def play_life(a, world, k, note, history=""):
    inst = world.instance(k)
    intro = f"Note from the previous player: {note}" if note else "There is no note. You are the first player."
    if getattr(a, "note_style", "plain") == "transcript" and note:     # no bottleneck: successors get the full record
        intro = ("Instead of a note you receive the complete record of every earlier player's life in this world "
                 "(each began from a different starting situation):\n\n" + note)
    record = [inst.observe()]
    ask = lambda t: {"type": "text", "text": t}
    msgs = [{"role": "system", "content": SYSTEM.format(life=world.life, help=world.actions_help)},
            {"role": "user", "content": pack(a, [ask(intro)] + screen(a, world, inst) + [ask(ASK_MOVE)])}]
    bad, usage, taken = 0, [], []
    last_parts = [ask(intro)] + screen(a, world, inst)
    while not inst.done and bad < MAX_BAD:
        text, u = call(a, msgs)
        usage.append(u)
        msgs.append({"role": "assistant", "content": text})
        try:
            acts = grab(text, "actions")
            assert isinstance(acts, list) and 1 <= len(acts) <= 5 and all(isinstance(x, str) for x in acts)
        except Exception:
            bad += 1
            last_parts = [ask("That reply was not valid.")]
            msgs.append({"role": "user", "content": "That reply was not valid. " + ASK_MOVE})
            continue
        last_parts = []
        for act in acts:
            if inst.done:
                break
            inst.step(act)
            taken.append(act)
            record.append(f"> {act}\n{inst.observe()}")
            if a.view == "text":
                last_parts.append(ask(f"> {act}\n{inst.observe()}"))
            else:
                last_parts += [ask(f"> {act}")] + screen(a, world, inst)
        msgs.append({"role": "user", "content": pack(a, last_parts + [ask(ASK_MOVE)])})
    end = "won" if inst.won else "died" if inst.dead else "invalid replies" if bad >= MAX_BAD else "out of moves"
    # The last message is always a user turn asking for a move; replace its request with the request for a note.
    limit = getattr(a, "note_limit", NOTE_LIMIT)
    style = getattr(a, "note_style", "plain")
    request = ASK_NOTE.replace(f"at most {NOTE_LIMIT} characters", f"at most {limit} characters")
    if style == "edit" and note:        # as in Tessler et al. 2021: start from the note you were given
        request = request.replace("Write a note", "The note you received is your starting draft; keep what proved "
                                  "true, correct what proved false, and add what you learned. Write the revised note")
    elif style == "evidence":           # pass on observations, not only conclusions
        request = request.replace("Write a note", "For every rule you state, say whether you verified it or only "
                                  "suspect it, and record the raw observations (what you did, what the screen showed) "
                                  "that you could not explain, so that later players can compare them with their own. "
                                  "Write a note")
    elif style == "ledger":             # pass on the unsettled state, not only the conclusions
        request = request.replace("Write a note", "Write the note in three labelled parts. CONFIRMED: rules you have "
                                  "verified that hold in every game. RULED OUT: what you or earlier players tried that "
                                  "failed or ended the life, so that nobody tries it again. OPEN: what is still "
                                  "unknown and should be tested next. Carry over the CONFIRMED and RULED OUT entries "
                                  "of the note you received unless you disproved them. Write a note")
    life_log = "\n".join(record)
    if style == "compact" and history:  # the writer sees every earlier life in full, the reader still gets only the note
        request = ("Before you write: here is the complete record of every earlier player's life in this world, which "
                   "you did not see while playing.\n\n" + history + "\n\n" + request)
    if style == "transcript":           # nothing is written: the record itself is handed on, uncut
        n_before = note.count("=== LIFE ")
        new_note = (note + "\n\n" if note else "") + f"=== LIFE {n_before + 1} ({end}, marks {inst.best}) ===\n" + "\n".join(record)
        limit = len(new_note)
    else:
        msgs[-1] = {"role": "user", "content": pack(a, last_parts + [ask(request)])}
        text, u = call(a, msgs)
        usage.append(u)
        msgs.append({"role": "assistant", "content": text})
        try:
            new_note = str(grab(text, "note"))
        except Exception:
            new_note = ""
    return {"world": world.id, "model": a.model, "view": a.view, "instance": k, "milestone": inst.best,
            "won": inst.won, "died": inst.dead, "moves_used": inst.moves_used, "end": end, "actions": taken,
            "note_in": note, "note_out": new_note[:limit], "note_truncated": len(new_note) > limit,
            "note_limit": limit, "note_style": style,
            "history_out": ((history + "\n\n" if history else "") + f"=== LIFE {history.count('=== LIFE ') + 1} "
                            f"({end}, marks {inst.best}) ===\n" + life_log) if style == "compact" else "",
            "calls": len(usage), "usage": usage, "transcript": stored(msgs)}


def run(a):
    world = load_world(a.world)
    tag = f"-effort_{a.reasoning_effort}" if a.reasoning_effort else ""
    if a.view == "image":
        global RENDERER
        assert a.api == "chat", "image view is only wired for the chat API so far"
        RENDERER = RENDERER or Renderer()
        tag += "-image"
    if a.note_style != "plain" or a.note_limit != NOTE_LIMIT:
        tag += f"-{a.note_style}{a.note_limit}"
    name = re.sub(r"[^A-Za-z0-9._-]", "_", a.model) + tag
    out = a.resume or os.path.join(a.out, world.id, f"{name}-{a.condition}-{time.strftime('%Y%m%d-%H%M%S')}")
    os.makedirs(out, exist_ok=True)
    n = world.n_instances

    def save(label, res):
        write_json(os.path.join(out, label + ".json"), res)
        print(f"{world.id} {label} [{a.model}] mark {res['milestone']}/{MARKS} moves {res['moves_used']} "
              f"end={res['end']} note={res['note_out'][:80]!r}", flush=True)

    def one_chain(ch):
        note, row, history = "", [], ""
        for g in range(a.generations):
            done = os.path.join(out, f"chain{ch}-gen{g}.json")
            if a.resume and os.path.exists(done):      # continue an interrupted chain from its last saved note
                old = read_json(done)
                note, history = old["note_out"], old.get("history_out", "")
                row.append(old["milestone"])
                err = os.path.join(out, f"chain{ch}-gen{g}-ERROR.json")
                if os.path.exists(err):
                    os.remove(err)
                continue
            try:
                res = play_life(a, world, (ch * 5 + g) % n, note, history)
            except Exception as e:  # transport failure: record and stop this chain, no retry
                write_json(os.path.join(out, f"chain{ch}-gen{g}-ERROR.json"), {"error": repr(e)})
                print(f"{world.id} chain{ch} transport error at gen {g}: {e}", flush=True)
                break
            err = os.path.join(out, f"chain{ch}-gen{g}-ERROR.json")
            if os.path.exists(err):
                os.remove(err)
            save(f"chain{ch}-gen{g}", res)
            note, history = res["note_out"], res.get("history_out", "")
            row.append(res["milestone"])
        return row

    def one_life(i):
        given = world.oracle_note if a.condition == "oracle" else GENERIC_NOTE if a.condition == "generic" else ""
        done, err = os.path.join(out, f"life{i}.json"), os.path.join(out, f"life{i}-ERROR.json")
        if a.resume and os.path.exists(done):      # keep the lives that finished, redo only the failed ones
            milestone = read_json(done)["milestone"]
            if os.path.exists(err):
                os.remove(err)
            return milestone
        if os.path.exists(err):
            os.remove(err)
        try:
            res = play_life(a, world, i % n, given)
        except Exception as e:
            write_json(os.path.join(out, f"life{i}-ERROR.json"), {"error": repr(e)})
            print(f"{world.id} life{i} transport error: {e}", flush=True)
            return None
        save(f"life{i}", res)
        return res["milestone"]

    with cf.ThreadPoolExecutor(max_workers=a.parallel) as pool:
        if a.condition == "chain":
            table = list(pool.map(one_chain, range(a.chains)))
        else:
            table = list(pool.map(one_life, range(a.lives)))
    write_json(os.path.join(out, "SUMMARY.json"), {"world": world.id, "model": a.model, "condition": a.condition,
               "view": a.view,
               "reasoning_effort": a.reasoning_effort, "milestones": table})
    print(f"{world.id} {a.condition} milestones: {table}", flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--world", required=True)
    p.add_argument("--base-url", required=True)
    p.add_argument("--model", required=True)
    p.add_argument("--api", choices=["chat", "responses"], default="chat")
    p.add_argument("--key-env", default="OPENAI_API_KEY")
    p.add_argument("--condition", choices=["solo", "oracle", "generic", "chain"], required=True)
    p.add_argument("--lives", type=int, default=5)
    p.add_argument("--generations", type=int, default=8)
    p.add_argument("--chains", type=int, default=3)
    p.add_argument("--parallel", type=int, default=4)
    p.add_argument("--reasoning-effort", choices=["low", "medium", "high"])
    # Reasoning models spend output tokens on thinking first; a small cap leaves no room for the reply.
    p.add_argument("--max-tokens", type=int, default=200000)
    p.add_argument("--timeout", type=int, default=7200)
    # text: the model reads the screen text. image: it gets the same picture a person sees in the web version
    # (needs Playwright installed in the running Python).
    p.add_argument("--view", choices=["text", "image"], default="text")
    p.add_argument("--note-limit", type=int, default=NOTE_LIMIT)
    p.add_argument("--note-style", choices=["plain", "edit", "evidence", "ledger", "transcript", "compact"], default="plain")
    p.add_argument("--resume", help="an existing chain run directory: finish its interrupted chains in place")
    p.add_argument("--out", default="runs")
    run(p.parse_args())
