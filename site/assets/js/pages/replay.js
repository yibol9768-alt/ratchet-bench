import { shell, data, fmt, qs, param, store, MODEL_SHORT } from "../shell.js";
import { engine, screenHTML } from "../engine.js";
import { loadRenderer, drawScene } from "../scene.js";
shell("replay");

const [lb, worlds] = await Promise.all([data("leaderboard"), data("worlds")]);
let M = MODEL_SHORT[param("m")] || param("m") || "gpt-6.1-sol"; if (!lb.find(r => r.id === M)) M = "gpt-6.1-sol";
let Wid = (param("w") || "T2-005").toUpperCase();
qs("#msel").innerHTML = lb.map(r => `<option value="${r.id}" ${r.id === M ? "selected" : ""}>${r.label}</option>`).join("");

let rep = null, life = 0, step = 0, timer = null, track = { relay: [], memory: [] };
const eng = await engine(msg => { qs("#rscr").innerHTML = `<span class="loading">${fmt.esc(msg)}</span>`; });

async function loadModel() {
  rep = await data(`replays/${M}`);
  const ids = Object.keys(rep).sort(); if (!rep[Wid]) Wid = ids.includes("T2-005") ? "T2-005" : ids[0];
  qs("#wsel").innerHTML = ids.map(w => `<option ${w === Wid ? "selected" : ""}>${w}</option>`).join("");
  loadWorld();
}
function loadWorld() {
  history.replaceState(null, "", `?m=${M}&w=${Wid}`); qs("#title").textContent = `${M} ${Wid}`;
  const r = rep[Wid]; track = { relay: [], memory: [] };
  for (const kind of ["relay", "memory"]) for (const L of (r[kind] || [])) track[kind].push({ ...L, screens: eng.replay(Wid, L.inst, L.acts) });
  life = 0; setLife(0);
}
function setLife(i) {
  const n = Math.max(track.relay.length, track.memory.length) || 1; life = (i + n) % n;
  const len = Math.max(...["relay", "memory"].map(k => (track[k][life]?.screens.length || 1)));
  qs("#slider").max = len - 1; step = 0; draw();
}
let view = store.get("replay.view", "picture");
function pane(kind, scr, bar) {
  const pic = scr === "#rscr" ? "#rpic" : "#mpic";
  qs(scr).hidden = view !== "text"; qs(pic).hidden = view === "text";
  const L = track[kind][life];
  if (!L) { qs(scr).innerHTML = `<span class="sys">no ${kind} record for this world</span>`; qs(bar).textContent = kind; return; }
  const k = Math.min(step, L.screens.length - 1);
  const acts = L.acts.slice(0, k).slice(-4).map(a => `<span class="act">&gt; ${fmt.esc(a)}</span>`).join("\n");
  if (view !== "text" && window.RatchetRender) drawScene(qs(pic), null, Wid.slice(0, 2), Wid, L.screens[k]);
  qs(scr).innerHTML = (acts ? acts + "\n\n" : "") + screenHTML(L.screens[k]) + (k === L.screens.length - 1 ? `\n\n<span class="${L.mark === 5 ? "good" : "bad"}">── ${L.end} · ${L.mark}/5 ──</span>` : "");
  qs(bar).textContent = `${kind} · life ${life + 1}/8 · instance ${L.inst} · move ${k}/${L.acts.length}` + (k ? ` · last action: ${L.acts[k - 1]}` : "") + (k === L.screens.length - 1 ? ` · ${L.end}, ${L.mark}/5` : "");
}
function draw() {
  qs("#slider").value = step; pane("relay", "#rscr", "#rbar"); pane("memory", "#mscr", "#mbar");
  qs("#pos").textContent = `life ${life + 1} · step ${step}/${qs("#slider").max}`;
  const R = track.relay[life];
  qs("#rnote").innerHTML = R ? `<span class="dim">note received:</span> ${fmt.esc(R.note_in || "(none: first life)")}\n\n<span class="dim">note written:</span> ${fmt.esc(R.note || "(none)")}` : "";
  qs("#mtrack").innerHTML = `<div class="row"><span class="dim">life</span><span class="dim">relay · memory</span></div>` + Array.from({ length: 8 }, (_, i) => {
    const a = track.relay[i]?.mark, b = track.memory[i]?.mark; const d = v => v === undefined ? "·····" : "●".repeat(v) + "○".repeat(5 - v);
    return `<div class="row" style="cursor:pointer" data-i="${i}"><span class="${i === life ? "amber" : "dim"}">${i + 1}</span><span><span class="amber">${d(a)}</span>  <span>${d(b)}</span></span></div>`;
  }).join("");
  qs("#mtrack").querySelectorAll(".row[data-i]").forEach(r => r.onclick = () => setLife(+r.dataset.i));
}
const move = d => { step = Math.max(0, Math.min(+qs("#slider").max, step + d)); draw(); };
const toggle = () => { if (timer) { clearInterval(timer); timer = null; qs("#playb").textContent = "▶ play"; } else { timer = setInterval(() => { if (step >= +qs("#slider").max) { if (life < 7) setLife(life + 1); else toggle(); } else move(1); }, 450); qs("#playb").textContent = "❚❚ pause"; } };
qs("#prev").onclick = () => move(-1); qs("#next").onclick = () => move(1); qs("#playb").onclick = toggle;
qs("#prevL").onclick = () => setLife(life - 1); qs("#nextL").onclick = () => setLife(life + 1);
qs("#slider").oninput = e => { step = +e.target.value; draw(); };
qs("#msel").onchange = e => { M = e.target.value; loadModel(); };
qs("#wsel").onchange = e => { Wid = e.target.value; loadWorld(); };
document.addEventListener("keydown", e => {
  if (e.target.closest("input, select, textarea") || document.querySelector(".palette.open")) return;
  if (e.key === "h") move(-1); else if (e.key === "l") move(1); else if (e.key === "[") setLife(life - 1); else if (e.key === "]") setLife(life + 1);
  else if (e.key === " ") { e.preventDefault(); toggle(); }
});
qs("#view").querySelectorAll("button").forEach(b => { b.classList.toggle("on", b.dataset.v === view); b.onclick = () => { view = b.dataset.v; store.set("replay.view", view); qs("#view").querySelectorAll("button").forEach(x => x.classList.toggle("on", x === b)); draw(); }; });
await loadRenderer();
loadModel();
