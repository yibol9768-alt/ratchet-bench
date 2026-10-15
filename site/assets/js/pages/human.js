// Human study hub: human.html?p=A. One place per participant: the task list with progress, relay hand-off codes, the
// closing questions, and one download with everything (study records, audit answers, answers to the questions).
// Everything lives in this browser's localStorage (keys "ratchet:study.<p>.…", "ratchet:audit.<p>", "ratchet:hq.<p>").
import { data, fmt, qs, param, store } from "../shell.js";

const plan = await data("human_plan"), audit = await data("audit");
let P = (param("p") || store.get("human.p", "") || "").trim().toUpperCase();
const link = (w, cond, k = 0, g = 0, note = null) => `study.html?p=${encodeURIComponent(P)}&w=${w}&cond=${cond}&k=${k}` +
  (cond === "relay" ? `&g=${g}` : "") + (note !== null ? `&note=${encodeURIComponent(note)}` : "");
const rec = (w, cond, k = 0, g = 0) => store.get(`study.${P}.${w}.${cond}.${k}.${g}`, null);
const handoffCode = note => btoa(unescape(encodeURIComponent(note || "")));   // what the study page shows at the end of a relay life

function enter(code) {
  P = code.trim().toUpperCase(); if (!P) return;
  store.set("human.p", P); history.replaceState(null, "", `?p=${encodeURIComponent(P)}`);
  qs("#who").textContent = P; qs("#login").hidden = true; qs("#hub").hidden = false; draw();
}
qs("#enter").onclick = () => enter(qs("#pid").value);
qs("#pid").addEventListener("keydown", e => { if (e.key === "Enter") enter(qs("#pid").value); });

function status(r) { return !r ? ["todo", "○", "not started"] : r.finished ? ["done", "●", `done · marks ${r.lives.map(l => l.mark).join(" ")}`] : ["todo", "◐", "in progress"]; }
function row(st, what, action) { return `<div class="task"><span class="st ${st[0]}">${st[1]}</span><div class="what">${what}<small>${st[2]}</small></div><div>${action}</div></div>`; }

function draw() {
  const mem = plan.memory[P] || [];
  const chains = plan.chains.map(c => ({ ...c, g: c.order.indexOf(P) })).filter(c => c.g >= 0);
  if (!mem.length && !chains.length) {
    qs("#tasks").innerHTML = `<p class="bad">No tasks are assigned to code “${fmt.esc(P)}”. Check the code with the organiser.</p>`; return;
  }
  let h = `<h3 style="margin:4px 0 6px">0 · practice <span class="dim" style="font-size:13px">(about 10 minutes, not scored)</span></h3>`;
  const pr = rec(plan.practice, "practice"); h += row(status(pr), `${plan.practice} — learn the controls; the note you get states the rules`, `<a class="btn" href="${link(plan.practice, "practice")}">${pr?.finished ? "open" : "start"} ▸</a>`);
  h += `<h3 style="margin:18px 0 6px">1 · memory <span class="dim" style="font-size:13px">(${mem.length} worlds, eight lives each in one sitting, about 40 minutes per world)</span></h3>`;
  for (const w of mem) { const r = rec(w, "memory"); h += row(status(r), `${w} — eight lives in a row; you keep everything you saw`, `<a class="btn" href="${link(w, "memory")}">${r?.finished ? "open" : "start"} ▸</a>`); }
  h += `<h3 style="margin:18px 0 6px">2 · relay <span class="dim" style="font-size:13px">(${chains.length} lives, about 10 minutes each; one life, then a note for the next player)</span></h3>`;
  for (const c of chains) {
    const r = rec(c.world, "relay", 0, c.g), prev = c.g > 0 ? c.order[c.g - 1] : null, next = c.g + 1 < c.order.length ? c.order[c.g + 1] : null;
    let action, extra = "";
    if (c.g === 0 || r) action = `<a class="btn" href="${link(c.world, "relay", 0, c.g, r ? null : (c.g === 0 ? null : ""))}">${r?.finished ? "open" : r ? "continue" : "start"} ▸</a>`;
    else {
      action = `<span class="dim" style="font-size:12.5px">waiting for ${prev}</span>`;
      extra = `<div class="handoff"><input placeholder="paste the hand-off code from ${prev}" data-w="${c.world}" data-g="${c.g}"><button class="btn" data-go="${c.world}">start ▸</button></div>`;
    }
    let after = "";
    if (r?.finished && next) after = `<div class="handoff"><input readonly value="${handoffCode(r.note_out)}"><button class="btn" data-copy="1">copy</button></div><small>send this hand-off code to <b>${next}</b> (it carries your note)</small>`;
    h += `<div class="task"><span class="st ${status(r)[0]}">${status(r)[1]}</span><div class="what">${c.world} — generation ${c.g + 1} of ${c.order.length} (chain ${c.order.join(" → ")})<small>${status(r)[2]}</small>${extra}${after}</div><div>${action}</div></div>`;
  }
  const a = store.get(`audit.${P}`, { quiz: {}, claims: {} });
  const nq = Object.values(a.quiz || {}).filter(Boolean).length, nc = Object.values(a.claims || {}).filter(v => v && v.t !== "").length;
  h += `<h3 style="margin:18px 0 6px">3 · check how notes were graded <span class="dim" style="font-size:13px">(about 1 hour)</span></h3>`;
  h += row(nq === audit.quiz.length && nc === audit.claims.length ? ["done", "●", "done"] : [nq + nc ? "todo" : "todo", nq + nc ? "◐" : "○", `${nq}/${audit.quiz.length} quiz items, ${nc}/${audit.claims.length} notes`],
    "two short tasks on notes that models wrote", `<a class="btn" href="audit.html?p=${encodeURIComponent(P)}">${nq + nc ? "continue" : "start"} ▸</a>`);
  qs("#tasks").innerHTML = h;
  qs("#tasks").querySelectorAll("[data-go]").forEach(b => b.onclick = () => {
    const inp = b.previousElementSibling, code = inp.value.trim();
    let note; try { note = decodeURIComponent(escape(atob(code))); } catch { alert("That code is not valid. Ask the previous player to copy it again."); return; }
    location.href = link(inp.dataset.w, "relay", 0, +inp.dataset.g, code);
    void note;
  });
  qs("#tasks").querySelectorAll("[data-copy]").forEach(b => b.onclick = async () => { const v = b.previousElementSibling.value; try { await navigator.clipboard.writeText(v); b.textContent = "copied"; } catch { b.previousElementSibling.select(); } });
  questions(); summary();
}

// ---- closing questions -------------------------------------------------------------------------------------------------------
const Q = [
  ["aids", "Did you use pen and paper, screenshots or any notes outside the game?", ["no", "yes, a little", "yes, a lot"]],
  ["controls", "Were the controls clear?", ["clear", "mostly clear", "confusing"]],
  ["effort", "How hard did you try to work the worlds out?", ["very hard", "reasonably", "not much"]],
  ["hardest", "Which worlds felt hardest or unfair, and why?", null],
  ["notes", "How did you decide what to put in your notes?", null],
  ["problems", "Anything that did not work, or that we should know?", null]];
function questions() {
  const v = store.get(`hq.${P}`, {});
  qs("#questions").innerHTML = Q.map(([k, q, opts]) => `<label>${q}</label>` + (opts ? `<select data-k="${k}"><option value=""></option>${opts.map(o => `<option ${v[k] === o ? "selected" : ""}>${o}</option>`).join("")}</select>`
    : `<textarea data-k="${k}">${fmt.esc(v[k] || "")}</textarea>`)).join("");
  qs("#questions").querySelectorAll("[data-k]").forEach(e => e.oninput = e.onchange = () => { const w = store.get(`hq.${P}`, {}); w[e.dataset.k] = e.value; store.set(`hq.${P}`, w); summary(); });
}

// ---- one file with everything -------------------------------------------------------------------------------------------------
function collect() {
  const records = [];
  for (let i = 0; i < localStorage.length; i++) {
    const k = localStorage.key(i);
    if (k.startsWith(`ratchet:study.${P}.`) && !k.endsWith(".frames")) { try { records.push(JSON.parse(localStorage.getItem(k))); } catch {} }
  }
  return { kind: "ratchet-human-bundle", version: 1, participant: P, exported: new Date().toISOString(), records,
           audit: store.get(`audit.${P}`, null), questions: store.get(`hq.${P}`, {}), ua: navigator.userAgent };
}
function summary() {
  const b = collect(); qs("#bsum").textContent = `${b.records.filter(r => r.finished).length} finished sessions · ${Object.keys(b.questions).length} answers`;
}
qs("#bundle").onclick = () => {
  const b = collect(), a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([JSON.stringify(b, null, 1)], { type: "application/json" }));
  a.download = `ratchet-human-${P}-${new Date().toISOString().slice(0, 10)}.json`; a.click();
};
if (P) enter(P);
