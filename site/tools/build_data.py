"""Build every data file the RATCHET site reads (site/data/*.json) and the engine bundle (site/py/ratchet.zip).

The site is static; this script is its back end. It reads only measured results:
  paper/figs/results.json        the numbers in the paper (leaderboard, curves, decomposition)
  runs/**                        per-life records (token usage, actions, notes) for costs and replays
  worlds/**                      the worlds themselves
Run from V2/:  python3 site/tools/build_data.py
"""
import glob, hashlib, io, json, os, re, statistics as st, sys, time, zipfile
sys.path.insert(0, ".")
from ratchet.core import load_world

OUT = "site/data"; os.makedirs(f"{OUT}/replays", exist_ok=True); os.makedirs("site/py", exist_ok=True)
R = json.load(open("paper/figs/results.json"))
ADMITTED = open("runs/admitted-56.txt").read().split()
THEMES = {"T1": "grid", "T2": "machine", "T3": "craft", "T4": "tool", "T5": "care", "T6": "trade"}

# ---- prices: standard short-context list prices per 1M tokens, looked up 2026-10-14 -------------------------------------
OPENAI = "https://developers.openai.com/api/docs/pricing"
PRICES = {
    "gpt-6-astra":   dict(inp=10.00, cached=1.00, out=50.00, src=OPENAI),
    "gpt-6.1-sol":   dict(inp=2.00, cached=0.10, out=10.00, src=OPENAI),
    "gpt-5.6-terra": dict(inp=2.00, cached=0.20, out=12.00, src=OPENAI),
    "gpt-5.6-luna":  dict(inp=0.20, cached=0.02, out=1.20, src=OPENAI),
    "gpt-6-luna":    dict(inp=0.10, cached=0.01, out=0.50, src=OPENAI),
    # DeepSeek's standard (peak) rate; its off-peak rate is half. We serve it ourselves, so this is a reference price.
    "deepseek-v4.1-flash": dict(inp=0.30, cached=0.006, out=1.20, src="https://api-docs.deepseek.com/quick_start/pricing"),
}
META = {
    "gpt-6-astra": dict(label="GPT-6 Astra", org="OpenAI", open=False),
    "gpt-6.1-sol": dict(label="GPT-6.1 Sol", org="OpenAI", open=False),
    "gpt-5.6-terra": dict(label="GPT-5.6 Terra", org="OpenAI", open=False),
    "gpt-5.6-luna": dict(label="GPT-5.6 Luna", org="OpenAI", open=False),
    "gpt-6-luna": dict(label="GPT-6 Luna", org="OpenAI", open=False),
    "deepseek-v4.1-flash": dict(label="DeepSeek V4.1 Flash", org="DeepSeek", open=True),
}
DS = "deepseek-v4.1-flash"

def tokens(usage):
    """(uncached input, cached input, output) summed over one record's calls, for either API's usage format."""
    u = c = o = 0
    for x in usage or []:
        if "input_tokens" in x:                                 # responses API
            i = x.get("input_tokens", 0); k = (x.get("input_tokens_details") or {}).get("cached_tokens", 0)
            u += i - k; c += k; o += x.get("output_tokens", 0)
        else:                                                   # chat API
            i = x.get("prompt_tokens", 0); k = (x.get("prompt_tokens_details") or {}).get("cached_tokens", 0) or 0
            u += i - k; c += k; o += x.get("completion_tokens", 0)
    return u, c, o

def chain_dir(m, w):
    """A finished plain relay run directory for model m on world w (the newest complete one)."""
    pats = [f"runs/T*/{w}/{DS}-chain-*"] if m == DS else [f"runs/gpt-pro/{w}/{m}-effort_high-chain-*", f"runs/sol-pro/{w}/{m}-effort_high-chain-*"]
    if m == DS: pats = [f"runs/{w}/{DS}-chain-*"]
    ds = [d for p in pats for d in glob.glob(p) if os.path.exists(f"{d}/chain0-gen7.json")]
    return sorted(ds)[-1] if ds else None

def memory_file(m, w):
    pats = [f"runs/ds-mem3/{w}/{DS}-memory-*/run0.json"] if m == DS else [f"runs/gpt-pro/{w}/{m}-effort_high-memory-*/run0.json", f"runs/sol-pro/{w}/{m}-effort_high-memory-*/run0.json"]
    fs = [f for p in pats for f in glob.glob(p)]
    return sorted(fs)[-1] if fs else None

# ---- per-life token use, costs, and replays -------------------------------------------------------------------------------
models, replays = {}, {}
for m in R["models"]:
    relay_tok, mem_tok, rep = [], [], {}
    for w in ADMITTED:
        d = chain_dir(m, w)
        if d:
            lives = []
            for c in range(3):
                for g in range(8):
                    f = f"{d}/chain{c}-gen{g}.json"
                    if not os.path.exists(f): continue
                    x = json.load(open(f)); relay_tok.append(tokens(x.get("usage")))
                    if c == 0:
                        lives.append(dict(g=g, inst=x["instance"], acts=x["actions"], mark=x["milestone"], end=x["end"],
                                          note_in=x.get("note_in") or "", note=x.get("note_out") or ""))
            if len(lives) == 8: rep.setdefault(w, {})["relay"] = lives
        f = memory_file(m, w)
        if f:
            x = json.load(open(f)); u = tokens(x.get("usage")); n = len(x["lives"])
            mem_tok.append(tuple(v / n for v in u))
            rep.setdefault(w, {})["memory"] = [dict(g=l["life"], inst=l["instance"], acts=l["actions"], mark=l["milestone"], end=l["end"]) for l in x["lives"]]
    p = PRICES[m]; cost = lambda t: (t[0] * p["inp"] + t[1] * p["cached"] + t[2] * p["out"]) / 1e6
    mean = lambda ts: [st.mean(t[i] for t in ts) for i in range(3)] if ts else None
    rt, mt = mean(relay_tok), mean(mem_tok)
    models[m] = dict(id=m, **META[m], price=p, tokens_per_life=dict(relay=rt, memory=mt),
                     cost_per_life=dict(relay=cost(rt) if rt else None, memory=cost(mt) if mt else None),
                     cost_per_sequence=dict(relay=8 * cost(rt) if rt else None, memory=8 * cost(mt) if mt else None),
                     n_records=dict(relay=len(relay_tok), memory=len(mem_tok)))
    replays[m] = rep
    json.dump(rep, open(f"{OUT}/replays/{m}.json", "w"), separators=(",", ":"))
    print(f"{m:22s} relay lives {len(relay_tok):5d} cost/life ${models[m]['cost_per_life']['relay'] or 0:.4f}   memory ${models[m]['cost_per_life']['memory'] or 0:.4f}   replays {len(rep)}")

# ---- leaderboard (straight from the paper's results.json) ----------------------------------------------------------------
lb = []
for m, d in R["models"].items():
    row = dict(id=m, label=META[m]["label"], org=META[m]["org"], open=META[m]["open"], worlds=d["n"],
               solo=d["S"], relay=d["R"], memory=d["M"], oracle=d["O"], loss=d["loss"], share=d["share"],
               exchange=d["exchange"], goal=d["goal"], theme=d["theme"], curves=dict(relay=d["relay_curve"], memory=d["memory_curve"]),
               cost_per_life=models[m]["cost_per_life"], cost_per_sequence=models[m]["cost_per_sequence"])
    if m in R.get("wide", {}):
        row["wide"] = {k: dict(n=v["n"], score=v["score"], relay=v["R"], memory=v["M"]) for k, v in R["wide"][m].items()}
    if m in R.get("decomp", {}):
        dd = R["decomp"][m]; row["decomp"] = dict(n=dd["n"], R=dd["R"], C=dd["C"], F=dd["F"], M=dd["M"],
                                                   repeat=dd["repeat"], once=dd["once"], agent=dd["agent"], curves=dd["curves"])
    lb.append(row)
lb.sort(key=lambda r: -r["relay"])

# ---- worlds ------------------------------------------------------------------------------------------------------------------
def load(p):
    if not os.path.exists(p): return None
    mm = re.search(r"milestones: (\[.*\])", open(p).read()); return json.loads(mm.group(1).replace("None", "null")) if mm else None
full = lambda r: r and all(x and len(x) == 8 and None not in x for x in r)
late = lambda r: st.mean(y for x in r for y in x[4:8])
def seq(m, w, v):
    if m == DS:
        r = (load(f"runs/logs/{w}-deepseek-chain-final.txt") or load(f"runs/logs/{w}-deepseek-chain.txt")) if v == "chain" else load(f"runs/logs/ds-mem3/{w}.txt")
        return r[:3] if r else None
    return load(f"runs/logs/gpt/{m}/{w}-{v}.txt") or (load(f"runs/logs/sol/{w}-{v}.txt") if "sol" in m else None)
# derived worlds (waves 3-4) keep their logs in runs/logs/wave3/, one file-name prefix per model
WAVE_PREFIX = {"gpt-6.1-sol": "", "gpt-6-astra": "astra-", DS: "ds-", "gpt-6-luna": "luna6-", "gpt-5.6-terra": "terra-"}
def seq_derived(m, w, v):
    if m not in WAVE_PREFIX: return None
    r = load(f"runs/logs/wave3/{WAVE_PREFIX[m]}{w}-{v}.txt"); return r[:3] if r else None
worlds = []
dirs = sorted(glob.glob("worlds/T[1-6]/T[1-6]-[0-9][0-9][0-9]"))
for d in dirs:
    w = os.path.basename(d)
    if not (w in ADMITTED or json.load(open(f"{d}/world.json")).get("parent")): continue
    W = load_world(d); spec = W.spec; inst = W.instance(0)
    per = {}
    for m in R["models"]:
        a, b = (seq(m, w, "chain"), seq(m, w, "memory")) if w in ADMITTED else (seq_derived(m, w, "chain"), seq_derived(m, w, "memory"))
        if full(a) and full(b):
            per[m] = dict(relay=round(late(a), 3), memory=round(late(b), 3),
                          first_goal=st.median(next((g + 1 for g in range(8) if r[g] == 5), 9) for r in b))
    worlds.append(dict(id=w, theme=W.theme, theme_name=THEMES[W.theme], split="core" if w in ADMITTED else "derived",
                       parent=spec.get("parent"), variant=spec.get("wave3"), wave=spec.get("wave", 3 if spec.get("parent") else None),
                       explain=(spec.get("params") or {}).get("explain"), explain_fraction=spec.get("explain_fraction"), mechanics=spec.get("mechanics", []),
                       life=W.life, optimal=len(W.solve(0)), instances=W.n_instances, actions_help=W.actions_help,
                       first_screen=inst.observe(), distinct=spec.get("distinct_from", ""), oracle_note=W.oracle_note,
                       n_facts=len(W.facts) if isinstance(W.facts, list) else len(W.facts.get("facts", [])), models=per))
print("worlds", len(worlds), "core", sum(x["split"] == "core" for x in worlds))

# ---- explanation experiments (waves 3-4): parent -> derived handoff loss per model ------------------------------------------
byid = {x["id"]: x for x in worlds}
# derived worlds that failed a pre-registered model check (docs/WAVE4-SPEC.md §3.2) stay playable but are left out of the summary
EXCLUDED = {"T6-022": "solved without a note in 3 of 10 DeepSeek lives (limit 2)"}
for x in worlds: x["excluded"] = EXCLUDED.get(x["id"])
explain = []
for x in worlds:
    if not (x["variant"] or "").startswith("explain") or x["excluded"]: continue
    p = byid.get(x["parent"])
    for m, v in x["models"].items():
        pv = p and p["models"].get(m)
        if pv: explain.append(dict(world=x["id"], parent=x["parent"], wave=x["wave"], variant=x["variant"], theme=x["theme"],
                                   explain=x["explain"] if isinstance(x["explain"], list) else "all", fraction=x["explain_fraction"] or 1,
                                   model=m, parent_loss=round(pv["memory"] - pv["relay"], 3), loss=round(v["memory"] - v["relay"], 3)))
print("explain pairs", len(explain))

# ---- engine bundle for Pyodide: ratchet/core.py + engines + every world on the site ----------------------------------------
buf = io.BytesIO()
with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
    z.writestr("ratchet/__init__.py", "")
    z.write("ratchet/core.py", "ratchet/core.py")
    for f in sorted(glob.glob("ratchet/engines/*.py")): z.write(f, f)
    for x in worlds:
        for f in ("world.json", "facts.json", "oracle_note.txt"):
            z.write(f"worlds/{x['theme']}/{x['id']}/{f}", f"worlds/{x['theme']}/{x['id']}/{f}")
open("site/py/ratchet.zip", "wb").write(buf.getvalue())

# ---- featured pair for the front page: the same world, Relay vs Compaction relay (paper Figure 1) --------------------------
FW = load_world("worlds/T2/T2-005")
def frames(inst, acts):
    """Every screen of one life, so the front page can draw it without loading the engine."""
    g = FW.instance(inst); out = [g.observe()]
    for a in acts: g.step(a); out.append(g.observe())
    return out
def chain_lives(d, c=0):
    out = []
    for g in range(8):
        x = json.load(open(f"{d}/chain{c}-gen{g}.json"))
        out.append(dict(g=g, inst=x["instance"], acts=x["actions"], mark=x["milestone"], end=x["end"], note=x.get("note_out") or "",
                        cut=bool(x.get("note_truncated")), frames=frames(x["instance"], x["actions"])))
    return out
fd = dict(world="T2-005", model="gpt-6.1-sol")
for kind, pat in [("relay", "chain"), ("compaction", "compact300-chain")]:
    ds = sorted(d for p_ in ("runs/gpt-pro", "runs/sol-pro") for d in glob.glob(f"{p_}/T2-005/gpt-6.1-sol-effort_high-{pat}-*") if os.path.exists(f"{d}/chain0-gen7.json"))
    fd[kind] = chain_lives(ds[-1])
featured = fd

# ---- write, with a manifest of hashes ----------------------------------------------------------------------------------------
# ---- human audit sheets (questions only; the answer keys stay in Ratchet/audit and never reach the site) ---------------------------
import csv
audit = dict(quiz=[dict(item=r["item"], note=r["note"], question=r["question"],
                        options=[dict(letter=m.group(1), text=m.group(2).strip()) for m in re.finditer(r"(?:^|\s{2})([A-E])\. (.*?)(?=\s{2}[A-E]\. |$)", r["options"])])
                   for r in csv.DictReader(open("audit/quiz_audit_sheet.csv"))],
             claims=[dict(item=r["item"], rules=r["true_rules"], note=r["note"]) for r in csv.DictReader(open("audit/claims_audit_sheet.csv"))])
assert all(len(x["options"]) >= 3 for x in audit["quiz"])

# ---- human study assignments (who plays which world in which condition; no model results) ------------------------------------
hp = json.load(open("runs/human/plan.json"))
human_plan = dict(practice=hp["practice"], memory=hp["memory"], chains=hp["chains"])

files = {"human_plan.json": human_plan, "audit.json": audit, "explain.json": explain, "featured.json": featured, "models.json": list(models.values()), "leaderboard.json": lb, "worlds.json": worlds,
         "meta.json": dict(built=time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime()), version="0.1",
                           protocol=dict(note_limit=300, generations=8, chains=3, memory_runs=3, late="lives 5-8"),
                           system_prompt=("You are dropped into an unknown world. Nobody tells you its rules or what you are supposed to achieve. "
                                          "The 'marks' line shows how far you have got. In this life you get {life} moves. {help} "
                                          "When your life ends you may leave a note for the next player. "
                                          "The next player meets the same world in a different starting situation and sees only your note."))}
for k, v in files.items(): json.dump(v, open(f"{OUT}/{k}", "w"), indent=None, separators=(",", ":"))
man = {}
for f in sorted(glob.glob(f"{OUT}/**/*.json", recursive=True)) + ["site/py/ratchet.zip"]:
    if f.endswith("manifest.json"): continue
    man[os.path.relpath(f, "site")] = dict(bytes=os.path.getsize(f), sha256=hashlib.sha256(open(f, "rb").read()).hexdigest()[:16])
json.dump(man, open(f"{OUT}/manifest.json", "w"), indent=1)
# ---- leak scan: nothing private may reach the site ---------------------------------------------------------------------------
import getpass
bad = re.compile(r"(sk-[A-Za-z0-9]{10,}|Bearer |127\.0\.0\.1|localhost|/home/|/mnt/|api[_-]?key|@qq\.com|" + re.escape(getpass.getuser()) + ")", re.I)
for f in man:
    if f.endswith(".zip"): continue
    hit = bad.search(open(f"site/{f}", encoding="utf-8").read())
    if hit: sys.exit(f"LEAK in {f}: {hit.group(0)!r}")
print("ok:", {k: v["bytes"] for k, v in man.items() if not k.startswith("data/replays")}, "replays", sum(v["bytes"] for k, v in man.items() if k.startswith("data/replays")))
