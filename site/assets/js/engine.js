// The game engine in the browser: Pyodide runs the same Python engines the models were evaluated on (site/py/ratchet.zip).
// Nothing about the rules is re-implemented in JavaScript.
const PYODIDE = "https://cdn.jsdelivr.net/pyodide/v0.26.4/full/";
let ready = null;

const BRIDGE = `
import json, zipfile, io, os, sys
from ratchet.core import load_world
_worlds, _live = {}, {}
def _world(wid):
    if wid not in _worlds:
        _worlds[wid] = load_world(f"worlds/{wid[:2]}/{wid}")
    return _worlds[wid]
def start(key, wid, k):
    w = _world(wid); inst = w.instance(int(k) % w.n_instances); _live[key] = inst
    return json.dumps(dict(screen=inst.observe(), life=w.life, help=w.actions_help, n=w.n_instances, k=int(k) % w.n_instances))
def step(key, action):
    inst = _live[key]; inst.step(action)
    return json.dumps(dict(screen=inst.observe(), done=inst.done, won=inst.won, dead=inst.dead, best=inst.best, used=inst.moves_used, last=inst.last))
def replay(wid, k, actions):
    w = _world(wid); inst = w.instance(int(k) % w.n_instances); out = [inst.observe()]
    for a in json.loads(actions):
        if inst.done: break
        inst.step(a); out.append(inst.observe())
    return json.dumps(out)
def info(wid):
    w = _world(wid)
    return json.dumps(dict(id=w.id, life=w.life, help=w.actions_help, n=w.n_instances, note=w.oracle_note))
`;

export function engine(onStatus = () => {}) {
  if (ready) return ready;
  ready = (async () => {
    onStatus("loading python runtime (pyodide, ~10 MB, cached after the first visit)");
    if (!window.loadPyodide) await new Promise((res, rej) => { const s = document.createElement("script"); s.src = PYODIDE + "pyodide.js"; s.onload = res; s.onerror = () => rej(new Error("could not load Pyodide from the CDN")); document.head.append(s); });
    const py = await window.loadPyodide({ indexURL: PYODIDE });
    onStatus("unpacking engines and worlds");
    const buf = await (await fetch("py/ratchet.zip")).arrayBuffer();
    py.unpackArchive(buf, "zip", { extractDir: "/ratchet" });
    py.runPython("import os, sys; os.chdir('/ratchet'); sys.path.insert(0, '/ratchet')");
    py.runPython(BRIDGE);
    const f = n => py.globals.get(n);
    const [start, step, replay, info] = ["start", "step", "replay", "info"].map(f);
    onStatus("ready");
    return {
      start: (key, wid, k) => JSON.parse(start(key, wid, k)),
      step: (key, a) => JSON.parse(step(key, a)),
      replay: (wid, k, acts) => JSON.parse(replay(wid, k, JSON.stringify(acts))),
      info: wid => JSON.parse(info(wid)),
    };
  })();
  return ready;
}

// Render one observe() text as HTML: same characters, only typographic emphasis (WEB-SPEC principle 1).
export function screenHTML(text) {
  const esc = s => s.replace(/[&<>]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" }[c]));
  return esc(text).split("\n").map(l => {
    if (l.startsWith("marks:")) return l.replace(/([●○]+)/, '<span class="mk">$1</span>');
    if (l.startsWith("last:")) return `<span class="sys">${l}</span>`;
    return l;
  }).join("\n");
}
