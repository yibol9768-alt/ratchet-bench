import { shell, data, fmt, qs, param, store } from "../shell.js";
import { engine, screenHTML } from "../engine.js";
import { loadRenderer, drawScene, gridKeys } from "../scene.js";
shell("play");

const LIVES = 8, LIMIT = 300;
const worlds = await data("worlds"); const meta = await data("meta");
const byId = Object.fromEntries(worlds.map(w => [w.id, w]));
let W = byId[(param("w") || store.get("play.w", "T2-005")).toUpperCase()] || byId["T2-005"];
let mode = param("mode") || store.get("play.mode", "relay");
let S = null;               // game state for the current world: {mode, life, marks[], notes[], log[], history[]}
let eng = null, hist = [], hi = 0, parsedPrev = null;

// ---- world list ------------------------------------------------------------------------------------------------------------
const TN = { T1: "grid", T2: "machine", T3: "craft", T4: "tool", T5: "care", T6: "trade" };
const diff = w => { const v = Object.values(w.models).map(m => m.first_goal); return v.length ? Math.min(...v) : "?"; };
function list() {
  const groups = {};
  for (const w of worlds) (groups[w.split === "core" ? w.theme : "derived"] ||= []).push(w);
  qs("#wlist").innerHTML = Object.entries(groups).map(([g, ws]) => `<div class="grp">${g === "derived" ? "derived (waves 3–4)" : g + " " + TN[g]}</div>` +
    ws.map(w => `<a href="?w=${w.id}" data-w="${w.id}" class="${w.id === W.id ? "on" : ""}"><span>${w.id}${store.get("done." + w.id) ? " ✓" : ""}</span><span class="d">${diff(w)}</span></a>`).join("")).join("");
  qs("#wlist").querySelectorAll("a").forEach(a => a.onclick = e => { e.preventDefault(); pick(byId[a.dataset.w]); });
  qs("#wlist a.on")?.scrollIntoView({ block: "center" });
}
qs("#mode").querySelectorAll("button").forEach(b => {
  b.classList.toggle("on", b.dataset.v === mode);
  b.onclick = () => { if (S && S.log.length && !confirm("Switch mode and restart this world?")) return; mode = b.dataset.v; store.set("play.mode", mode);
    qs("#mode").querySelectorAll("button").forEach(x => x.classList.toggle("on", x === b)); fresh(); };
});

// ---- engine boot -----------------------------------------------------------------------------------------------------------
const boot = qs("#boot");
try { eng = await engine(msg => { boot.textContent = msg; }); await loadRenderer(); }
catch (e) { qs("#scene").innerHTML = `<span class="bad">${fmt.esc(e.message)}.</span>\n<span class="sys">The game runs the original Python engine in your browser via Pyodide, which needs one download from cdn.jsdelivr.net.</span>`; throw e; }

function pick(w) { W = w; store.set("play.w", W.id); history.replaceState(null, "", `?w=${W.id}`); list(); load(); }
function key() { return `game.${mode}.${W.id}`; }
function fresh() { S = { mode, life: 0, marks: [], notes: [], log: [], history: "" }; save(); begin(); }
function save() { store.set(key(), S); }
function load() {
  qs("#wtitle").textContent = W.id;
  const sh = param("note"); S = store.get(key(), null);
  if (!S || S.mode !== mode) { S = { mode, life: 0, marks: [], notes: [], log: [], history: "" }; }
  if (sh && S.life === 0 && !S.log.length) { try { S.shared = decodeURIComponent(escape(atob(sh))); } catch {} }
  info(); begin();
}

// ---- one life ------------------------------------------------------------------------------------------------------------------
let cur = null;
function begin() {
  qs("#writer").hidden = true; qs("#next").hidden = true; qs("#cmd").disabled = false;
  if (S.life >= LIVES) return finish();
  const r = eng.start("human", W.id, S.life); cur = { acts: [], screen: r.screen };
  const sys = meta.system_prompt.replace("{life}", r.life).replace("{help}", r.help);
  const prev = S.life === 0 ? (S.shared || "") : S.notes[S.life - 1] || "";
  let head = `<span class="sys">${fmt.esc(sys)}</span>\n\n`;
  if (mode === "relay") {
    head += prev ? `<span class="act">note from the previous player›</span> ${fmt.esc(prev)}\n\n` : (S.life ? `<span class="sys">(the previous player left no note)</span>\n\n` : "");
  } else if (S.history) head += `<span class="sys">── your earlier lives ──</span>\n${S.history}\n<span class="sys">── life ${S.life + 1} ──</span>\n`;
  qs("#screen").innerHTML = head + screenHTML(r.screen);
  qs("#result").innerHTML = "";
  parsedPrev = drawScene(qs("#scene"), qs("#scene-controls"), W.theme, W.id, r.screen, W.actions_help, act, null);
  qs("#gstatus").innerHTML = mode === "relay" && prev_note() ? `<span class="dim">life ${S.life + 1} of 8 · read the note on the right</span>` : `<span class="dim">life ${S.life + 1} of 8</span>`;
  qs("#tbar").textContent = `${W.id} · life ${S.life + 1}/8 · instance ${r.k} · ${r.life} moves`;
  qs("#lifeno").textContent = S.life + 1;
  const n = qs("#notein"); n.hidden = !(mode === "relay" && prev); n.innerHTML = prev ? `<span class="dim">note you received:</span>\n${fmt.esc(prev)}` : "";
  chips(r.screen); drawLog(); qs("#cmd").focus(); scroll();
}
function prev_note() { return S.life === 0 ? (S.shared || "") : S.notes[S.life - 1] || ""; }
function scroll() { const s = qs("#screen"); s.scrollTop = s.scrollHeight; }
function act(a) {
  if (!a || qs("#cmd").disabled) return;
  const r = eng.step("human", a); cur.acts.push(a); hist.push(a); hi = hist.length;
  qs("#screen").innerHTML += `\n\n<span class="act">&gt; ${fmt.esc(a)}</span>\n${screenHTML(r.screen)}`;
  cur.screen = r.screen; chips(r.screen); scroll();
  parsedPrev = drawScene(qs("#scene"), qs("#scene-controls"), W.theme, W.id, r.screen, W.actions_help, r.done ? null : act, parsedPrev);
  if (r.done) end(r);
}
function end(r) {
  qs("#cmd").disabled = true;
  const how = r.won ? "all marks lit" : r.dead ? "a rule ended your life" : "out of moves";
  qs("#screen").innerHTML += `\n\n<span class="${r.won ? "good" : "bad"}">── life ${S.life + 1} over: ${how} · ${r.best}/5 marks ──</span>`;
  qs("#gstatus").innerHTML = `<span class="${r.won ? "good" : "bad"}">life ${S.life + 1} over: ${how} · ${r.best}/5 marks</span>`;
  S.marks[S.life] = r.best; S.log[S.life] = { inst: S.life, acts: cur.acts, mark: r.best, end: how };
  if (mode === "memory") S.history += `${qs("#screen").innerText.split("\n").filter(l => l.startsWith("> ") || l.startsWith("marks")).slice(-12).join("\n")}\n`;
  save(); drawLog(); scroll();
  if (mode === "relay" && S.life < LIVES - 1) { qs("#writer").hidden = false; qs("#notetxt").value = ""; count(); qs("#notetxt").focus(); }
  else qs("#next").hidden = false;
  qs("#next").textContent = S.life < LIVES - 1 ? "next life ▸" : "see the result ▸";
}
qs("#pass").onclick = () => { const t = qs("#notetxt").value; S.notes[S.life] = t.slice(0, LIMIT); S.life++; save(); begin(); };
qs("#next").onclick = () => { S.life++; save(); begin(); };
function count() { const n = qs("#notetxt").value.length; const c = qs("#count"); c.textContent = `${n} / ${LIMIT}${n > LIMIT ? " — the rest will be cut" : ""}`; c.classList.toggle("over", n > LIMIT); }
qs("#notetxt").addEventListener("input", count);

function finish() {
  qs("#cmd").disabled = true; store.set("done." + W.id, true);
  const late = S.marks.slice(4).reduce((a, b) => a + b, 0) / 4;
  const rows = Object.entries(W.models).map(([m, v]) => `<tr><td class="l">${m}</td><td>${fmt.n(v.relay)}</td><td>${fmt.n(v.memory)}</td></tr>`).join("");
  qs("#scene-controls").replaceChildren(); qs("#scene").classList.add("inactive");
  qs("#gstatus").innerHTML = `<span class="good">eight lives done</span>`;
  qs("#screen").innerHTML = `<span class="good">── eight lives done ──</span>\n\nmarks per life: ${S.marks.map(m => `<span class="mk">${m}</span>`).join("  ")}\n` +
    `your score (lives 5–8): <span class="mk">${fmt.n(late)}</span> / 5   <span class="sys">(${mode})</span>\n\n<span class="sys">how the models did on ${W.id} (lives 5–8):</span>`;
  qs("#screen").insertAdjacentHTML("afterend", "");
  const tb = document.createElement("table"); tb.className = "tbl"; tb.style.width = "100%";
  tb.innerHTML = `<tr><th class="l">model</th><th>relay</th><th>memory</th></tr>${rows}`;
  qs("#result").innerHTML = `<section class="panel"><span class="tag">result</span><p>marks per life: ${S.marks.map(m => `<b class="amber">${m}</b>`).join(" ")} · your score (lives 5–8): <b class="amber">${fmt.n(late)}</b> / 5 <span class="dim">(${mode})</span></p><p class="dim">how the models did on ${W.id} (lives 5–8):</p></section>`;
  qs("#result section").append(tb);
  qs("#next").hidden = true; drawLog();
}
function drawLog() {
  qs("#log").innerHTML = Array.from({ length: LIVES }, (_, i) => {
    const m = S.marks[i]; return `<div class="row"><span class="${i === S.life ? "amber" : "dim"}">life ${i + 1}</span><span>${m === undefined ? "<span class='faint'>·····</span>" : `<span class="amber">${"●".repeat(m)}</span><span class="faint">${"○".repeat(5 - m)}</span>`}</span></div>`;
  }).join("");
}
function info() {
  const best = Object.entries(W.models);
  qs("#winfo").innerHTML = `${W.theme} ${W.theme_name} · ${W.life} moves a life · shortest win ${W.optimal} moves · ${W.instances} starting situations` +
    (W.parent ? `<br>derived from ${W.parent} (${W.variant})` : "") +
    (best.length ? `<br>model loss here: ${best.map(([m, v]) => `${m.replace("gpt-", "").replace("deepseek-v4.1-flash", "deepseek")} ${fmt.n(v.memory - v.relay)}`).join(" · ")}` : "");
  const o = qs("#oracle"); o.hidden = true; o.classList.remove("shown"); o.textContent = W.oracle_note;
}
qs("#reveal").onclick = () => { const o = qs("#oracle"); if (o.hidden) { o.hidden = false; } else o.classList.toggle("shown"); if (!o.classList.contains("shown")) qs("#reveal").textContent = "click the blur to read it"; };
qs("#oracle").onclick = () => qs("#oracle").classList.add("shown");
qs("#restart").onclick = () => { if (confirm("Start this world again from life 1?")) fresh(); };
qs("#export").onclick = () => {
  const blob = new Blob([JSON.stringify({ world: W.id, mode, ...S, exported: new Date().toISOString() }, null, 1)], { type: "application/json" });
  const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = `ratchet-${W.id}-${mode}.json`; a.click();
};
qs("#share").onclick = async () => {
  const last = S.notes.filter(Boolean).slice(-1)[0] || "";
  const url = `${location.origin}${location.pathname}?w=${W.id}${last ? "&note=" + btoa(unescape(encodeURIComponent(last))) : ""}`;
  try { await navigator.clipboard.writeText(url); qs("#share").textContent = "link copied"; } catch { prompt("Share this link (it carries your last note):", url); }
};

// ---- input: history, tab completion, action chips -------------------------------------------------------------------------
const cmd = qs("#cmd");
cmd.addEventListener("keydown", e => {
  if (e.key === "Enter") { e.preventDefault(); const v = cmd.value.trim(); cmd.value = ""; act(v); }
  else if (e.key === "ArrowUp") { hi = Math.max(0, hi - 1); cmd.value = hist[hi] || ""; e.preventDefault(); }
  else if (e.key === "ArrowDown") { hi = Math.min(hist.length, hi + 1); cmd.value = hist[hi] || ""; e.preventDefault(); }
  else if (e.key === "Tab") {
    e.preventDefault(); const parts = cmd.value.split(" "); const last = parts.pop();
    const words = [...new Set((W.actions_help + " " + cur.screen).match(/[a-z][a-z0-9_]{1,}/gi) || [])];
    const hit = words.filter(w => w.startsWith(last)); if (hit.length) { parts.push(hit[0]); cmd.value = parts.join(" ") + " "; }
  }
});
function chips(screen) {
  const verbs = [...new Set((W.actions_help.replace(/^Actions:\s*/, "").split("|").map(s => s.trim().split(/\s+/)[0])))].filter(Boolean);
  qs("#chips").innerHTML = verbs.map(v => `<button class="btn" data-v="${fmt.esc(v)}">${fmt.esc(v)}</button>`).join("") +
    `<span class="faint" style="font-size:12px;align-self:center;margin-left:6px">${fmt.esc(W.actions_help)}</span>`;
  qs("#chips").querySelectorAll("button").forEach(b => b.onclick = () => {
    const v = b.dataset.v; const simple = !/[<]/.test((W.actions_help.split("|").find(s => s.trim().startsWith(v)) || ""));
    if (simple) act(v); else { cmd.value = v + " "; cmd.focus(); }
  });
}

gridKeys(() => W.theme, a => act(a));
list(); load();
