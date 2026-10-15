// Human study session: one participant, one assignment, no spoilers. Everything is set by the link:
//   study.html?p=A&w=T2-005&cond=memory&k=0            eight lives in a row, one agent (instances (5k+g) mod n, g = 0..7)
//   study.html?p=B&w=T2-005&cond=relay&k=0&g=1&note=…   one life of a relay chain, then a note for generation g+1 (note = base64 UTF-8)
//   study.html?p=C&w=T2-005&cond=solo&k=3               one life, no note (instance k, as the model's i-th solo life)
//   study.html?p=C&w=T2-005&cond=oracle&k=3             one life with the designer's note
//   study.html?p=A&w=T1-001&cond=practice               practice: one life with the designer's note, not scored
// Participants play the picture (drawn item by item from the text the models read); they never see the text screen.
// The record (every action with its time) is kept in this browser until the participant downloads it.
import { data, fmt, qs, param, store } from "../shell.js";
import { engine } from "../engine.js";
import { loadRenderer, drawScene, filmstrip, gridKeys } from "../scene.js";

const LIMIT = 300, VERSION = "study-0.1";
const P = { p: param("p") || "anon", w: (param("w") || "").toUpperCase(), cond: param("cond") || "", k: +(param("k") || 0), g: +(param("g") || 0) };
const worlds = await data("worlds"), meta = await data("meta");
const W = worlds.find(x => x.id === P.w);
const COND = { memory: 8, relay: 1, solo: 1, oracle: 1, practice: 1 };
if (!W || !(P.cond in COND)) { qs("#introtxt").innerHTML = `<p class="bad">This link is incomplete (world or condition missing). Please ask the organiser for your link.</p>`; throw new Error("bad link"); }
const LIVES = COND[P.cond];
let noteIn = "";
if (P.cond === "relay" && param("note")) { try { noteIn = decodeURIComponent(escape(atob(param("note")))); } catch { noteIn = ""; } }
if (P.cond === "oracle" || P.cond === "practice") noteIn = W.oracle_note;
const KEY = `study.${P.p}.${P.w}.${P.cond}.${P.k}.${P.g}`;
qs("#sid").textContent = `${P.p} · ${P.w} · ${P.cond}${P.cond === "memory" ? ` run ${P.k}` : P.cond === "practice" ? "" : ` chain ${P.k} gen ${P.g}`}`;

// ---- state: resumes after a reload ---------------------------------------------------------------------------------------------
let R = store.get(KEY, null);
if (!R) R = { version: VERSION, participant: P.p, world: W.id, cond: P.cond, k: P.k, g: P.g, note_in: noteIn, lives: [], note_out: null,
              started: null, finished: null, reloads: 0, ua: navigator.userAgent };
const save = () => store.set(KEY, R);
// screens of each life, for the earlier-lives viewer (kept apart from the record, which needs only the actions)
const FR = KEY + ".frames"; let frames = store.get(FR, []); const saveFrames = () => store.set(FR, frames);
const inst = i => P.cond === "memory" ? 5 * P.k + i : P.cond === "relay" ? 5 * P.k + P.g : P.k;   // same rule as the model protocol

// ---- intro ---------------------------------------------------------------------------------------------------------------------
const sysFor = r => meta.system_prompt.replace("{life}", r.life).replace("{help}", r.help);
qs("#introtxt").innerHTML = `
  <p>You will play an unknown world${LIVES > 1 ? ` for <b>${LIVES} lives in a row</b>` : " for <b>one life</b>"}. Nobody tells you its rules or its goal.
  The <span class="amber">marks</span> line shows how far you have got (five marks = done). Each life has a fixed number of moves.</p>
  ${P.cond === "relay" && P.g < 7 ? `<p>When your life ends you write a <b>note of at most 300 characters</b> for the next player. They meet the same world
     in a different starting situation and see only your note.</p>` : ""}
  ${P.cond === "memory" ? `<p>Between lives you keep everything: the screens of your earlier lives stay visible above the game. Each life starts
     from a different situation.</p>` : ""}
  ${noteIn ? `<p>You will receive a note${P.cond === "relay" ? " from the previous player" : ""}.</p>` : ""}
  ${P.cond === "practice" ? `<p class="cyan">This is a practice world: the note you receive states its rules. It is not scored.</p>` : ""}
  <p>You play by clicking and dragging in the picture, and with the buttons under it${W.theme === "T1" ? " (or the arrow keys / W A S D)" : ""}.
  Every name and number you need is written in the picture.</p>
  <p class="dim">Please: no pen and paper, no screenshots, no other tabs of this site. Take your time; we record how long each move takes.
  If the page reloads, it resumes where you were.</p>`;

const eng = await engine(() => {}); await loadRenderer();
let cur = null, parsedPrev = null;
qs("#go").disabled = false; qs("#go").textContent = R.started ? "resume ▸" : "start ▸";
qs("#go").onclick = () => {
  if (!R.started) R.started = new Date().toISOString(); else R.reloads++;
  save(); qs("#intro").hidden = true; qs("#game").hidden = false;
  if (R.finished) return finish();
  begin(true);
};

// ---- one life ------------------------------------------------------------------------------------------------------------------
function showNote(i) {
  const n = i === 0 && noteIn ? noteIn : "";
  qs("#notep").hidden = !(n || (i === 0 && P.cond === "relay" && P.g > 0));
  qs("#notein").textContent = n || "(the previous player left no note)";
  qs("#notep .tag").textContent = P.cond === "relay" ? "note from the previous player" : "note";
}
function begin(resume = false) {
  qs("#writer").hidden = true; qs("#next").hidden = true;
  const i = R.lives.length ? R.lives.length - (R.lives.at(-1).end ? 0 : 1) : 0;
  if (i >= LIVES) return P.cond === "relay" && P.g < 7 && R.note_out === null ? writeNote() : finish();
  const r = eng.start("human", W.id, inst(i));
  if (!R.lives[i]) { R.lives[i] = { life: i, inst: r.k, acts: [], t0: Date.now(), mark: 0, end: null }; save(); }
  const L = R.lives[i]; frames[i] = [r.screen];
  let s1 = r.screen;
  for (const a of L.acts) { s1 = eng.step("human", a.a).screen; frames[i].push(s1); }
  saveFrames(); cur = { L, screen: s1 };
  parsedPrev = drawScene(qs("#scene"), qs("#scene-controls"), W.theme, W.id, s1, W.actions_help, act, null);
  qs("#tbar").textContent = `${W.id} · life ${i + 1} of ${LIVES} · ${r.life} moves`;
  qs("#gstatus").innerHTML = `<span class="dim">life ${i + 1} of ${LIVES}</span>`;
  showNote(i); earlier();
}
function act(a) {
  if (!a || !cur || cur.L.end) return;
  const L = cur.L, r = eng.step("human", a);
  L.acts.push({ a, t: Date.now() - L.t0 }); frames[L.life].push(r.screen); saveFrames();
  cur.screen = r.screen; L.mark = r.best ?? L.mark;
  parsedPrev = drawScene(qs("#scene"), qs("#scene-controls"), W.theme, W.id, r.screen, W.actions_help, r.done ? null : act, parsedPrev);
  if (r.done) {
    L.end = r.won ? "won" : r.dead ? "died" : "out_of_moves"; L.t1 = Date.now();
    qs("#gstatus").innerHTML = `<span class="${r.won ? "good" : "bad"}">life ${L.life + 1} over: ${r.won ? "all marks lit" : r.dead ? "a rule ended your life" : "out of moves"} · ${L.mark}/5 marks</span>`;
    if (L.life + 1 < LIVES) { qs("#next").hidden = false; qs("#next").focus(); }
    else if (P.cond === "relay" && P.g < 7) writeNote();
    else { qs("#next").textContent = "finish ▸"; qs("#next").hidden = false; }
  }
  save();
}
qs("#next").onclick = () => { if (R.lives.length >= LIVES) finish(); else begin(); };
function earlier() {
  const done = R.lives.filter(l => l && l.end && P.cond === "memory");
  qs("#earlierp").hidden = !done.length;
  qs("#earlier").innerHTML = done.map(l => `<details ${l.life === done.length - 1 ? "open" : ""} data-l="${l.life}"><summary>life ${l.life + 1}: ${l.mark}/5 marks, ${l.end.replace(/_/g, " ")}</summary><div class="fs"></div></details>`).join("");
  qs("#earlier").querySelectorAll("details").forEach(d => {
    const go = () => { const l = +d.dataset.l, fr = frames[l] || []; if (fr.length && !d.dataset.drawn) { d.dataset.drawn = 1;
      filmstrip(d.querySelector(".fs"), W.theme, W.id, fr, fr.map((_, j) => j === 0 ? "start" : `after move ${j}: ${R.lives[l].acts[j - 1].a}`)); } };
    d.addEventListener("toggle", go); if (d.open) go();
  });
}
function writeNote() {
  qs("#writer").hidden = false; R.t_note0 = R.t_note0 || Date.now(); save();
  const t = qs("#notetxt"); t.value = R.note_draft || ""; count(); t.focus();
}
function count() { const n = qs("#notetxt").value.length; qs("#count").textContent = `${n} / ${LIMIT}`; R.note_draft = qs("#notetxt").value; save(); }
qs("#notetxt").addEventListener("input", count);
qs("#pass").onclick = () => { R.note_out = qs("#notetxt").value.slice(0, LIMIT); R.t_note = Date.now() - R.t_note0; delete R.note_draft; save(); finish(); };

// ---- finish: completion code and the record ---------------------------------------------------------------------------------------
async function finish() {
  if (!R.finished) { R.finished = new Date().toISOString(); save(); }
  qs("#game").hidden = true; qs("#earlierp").hidden = true; qs("#done").hidden = false;
  const body = JSON.stringify(R, null, 1);
  const h = [...new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(body)))].map(b => b.toString(16).padStart(2, "0")).join("");
  const code = h.slice(0, 8).toUpperCase(), name = `ratchet-study-${P.p}-${W.id}-${P.cond}-k${P.k}-g${P.g}.json`;
  const hand = P.cond === "relay" && R.note_out !== null ? btoa(unescape(encodeURIComponent(R.note_out))) : "";
  qs("#donetxt").innerHTML = `<p>Thank you. Your completion code:</p><p class="amber code-big">${code}</p>
    <p><a class="btn primary" href="human.html?p=${encodeURIComponent(P.p)}">◂ back to your task list</a></p>
    ${hand ? `<p>Hand-off code for the next player in this chain (it carries your note; your task list shows it too):</p>
      <p style="display:flex;gap:6px"><input readonly value="${hand}" style="flex:1;font:inherit;font-size:12px;padding:4px 6px;background:var(--panel);color:var(--fg);border:1px solid var(--line2)">
      <button class="btn" id="cph">copy</button></p>` : ""}
    <p class="dim" style="font-size:13px">Your record is saved in this browser and included when you download your results from the task list.
      You can also download this one session on its own:</p>
    <p style="display:flex;gap:8px;flex-wrap:wrap"><button class="btn primary" id="dl">download record</button><button class="btn" id="cp">copy record to clipboard</button></p>
    <p class="dim" style="font-size:13px">marks per life: ${R.lives.map(l => l.mark).join(" ")}</p>`;
  qs("#dl").onclick = () => { const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([body], { type: "application/json" })); a.download = name; a.click(); };
  if (hand) qs("#cph").onclick = async () => { try { await navigator.clipboard.writeText(hand); qs("#cph").textContent = "copied"; } catch {} };
  qs("#cp").onclick = async () => { try { await navigator.clipboard.writeText(body); qs("#cp").textContent = "copied"; } catch { prompt("Copy the record:", body); } };
}

// ---- input: the picture's own controls; arrow keys for grid worlds ---------------------------------------------------------------
gridKeys(() => W.theme, a => act(a));
if (param("test") === "1") window.__studyAct = act;      // automated end-to-end tests only
