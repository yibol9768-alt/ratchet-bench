"""Offline checks for the RATCHET site before any deploy. No network, no browser.
Run from V2/ (development tree) or from the repository root:  python3 site/tools/check_site.py [SITE_DIR]
Checks:
  1. every data file parses and matches the sha256 in data/manifest.json
  2. no private strings (keys, hostnames, local paths, the local user name) in any text file
  3. every relative href/src in the HTML points to a file that exists
  4. the leaderboard agrees with paper/figs/results.json (development tree only)
  5. every replayed life reaches the recorded marks on the bundled engine (py/ratchet.zip)
Exit status 0 only if all checks pass."""
import getpass, glob, hashlib, io, json, os, re, sys, zipfile
SITE = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else "site")
fail = []
def bad(msg): fail.append(msg); print("FAIL", msg)

# 1 manifest
man = json.load(open(f"{SITE}/data/manifest.json"))
for rel, v in man.items():
    p = f"{SITE}/{rel}"
    if not os.path.exists(p): bad(f"missing {rel}"); continue
    if hashlib.sha256(open(p, "rb").read()).hexdigest()[:16] != v["sha256"]: bad(f"hash mismatch {rel} (rebuild with build_data.py)")
    if rel.endswith(".json"): json.load(open(p))
print("1 manifest:", len(man), "files")

# 2 private strings (the scanning rules in build_data.py are exempt)
priv = re.compile(r"(sk-[A-Za-z0-9]{10,}|Bearer [A-Za-z0-9]|127\.0\.0\.1|/home/|/mnt/|@qq\.com|" + re.escape(getpass.getuser()) + r")", re.I)
n = 0
for p in glob.glob(f"{SITE}/**/*", recursive=True):
    if os.path.isdir(p) or p.endswith((".zip", ".png", ".svg")) or "/tools/" in p: continue
    t = open(p, encoding="utf-8", errors="ignore").read(); n += 1
    h = priv.search(t)
    if h and not p.endswith("README.md"): bad(f"private string {h.group(0)!r} in {os.path.relpath(p, SITE)}")
print("2 privacy:", n, "text files scanned")

# 3 relative links
for h in glob.glob(f"{SITE}/*.html"):
    for ref in re.findall(r'(?:href|src)="([^"#?]+)', open(h).read()):
        if re.match(r"(https?:|data:|mailto:)", ref): continue
        if not os.path.exists(os.path.join(SITE, ref)): bad(f"{os.path.basename(h)} links to missing {ref}")
print("3 links: ok" if not any("links to" in f for f in fail) else "3 links: see failures")

# 4 leaderboard vs paper numbers
lb = json.load(open(f"{SITE}/data/leaderboard.json"))
res = os.path.join(SITE, "..", "paper", "figs", "results.json")
if os.path.exists(res):
    R = json.load(open(res))["models"]
    for r in lb:
        d = R[r["id"]]
        for k, K in (("solo", "S"), ("relay", "R"), ("memory", "M"), ("oracle", "O")):
            if abs(r[k] - d[K]) > 1e-9: bad(f"{r['id']} {k} {r[k]} != paper {d[K]}")
    print("4 leaderboard = paper/figs/results.json for", len(lb), "models")
else: print("4 skipped (no paper/figs/results.json here)")

# 5 replays on the bundled engine
tmp = os.path.join(SITE, "..", ".site-check-engine"); import shutil; shutil.rmtree(tmp, ignore_errors=True)
zipfile.ZipFile(f"{SITE}/py/ratchet.zip").extractall(tmp)
sys.path.insert(0, tmp); cwd = os.getcwd(); os.chdir(tmp)
from ratchet.core import load_world
W, tot, mis = {}, 0, 0
for f in sorted(glob.glob(f"{SITE}/data/replays/*.json")):
    for wid, r in json.load(open(f)).items():
        w = W.setdefault(wid, load_world(f"worlds/{wid[:2]}/{wid}"))
        for kind, lives in r.items():
            for L in lives:
                inst = w.instance(L["inst"] % w.n_instances)
                for a in L["acts"]:
                    if inst.done: break
                    inst.step(a)
                tot += 1; mis += inst.best != L["mark"]
os.chdir(cwd); shutil.rmtree(tmp, ignore_errors=True)
if mis: bad(f"{mis} of {tot} replayed lives do not reach their recorded marks")
print("5 replays:", tot, "lives,", mis, "mismatches")
print("ALL CHECKS PASSED" if not fail else f"{len(fail)} FAILURES"); sys.exit(1 if fail else 0)
