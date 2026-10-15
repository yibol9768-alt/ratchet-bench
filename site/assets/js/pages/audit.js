// Human audit of the note grading (audit/README.md): audit.html?p=A. Questions only; the answer keys never reach the site.
// Answers live in this browser and download as quiz_<p>.csv and claims_<p>.csv, the format tools/human/audit_score.py reads.
import { data, fmt, qs, param, store } from "../shell.js";

const P = param("p") || "anon", A = await data("audit");
qs("#who").textContent = P;
const KEY = `audit.${P}`, S = store.get(KEY, { quiz: {}, claims: {}, i: { quiz: 0, claims: 0 } });
const save = () => store.set(KEY, S);
let T = null;

function open(t) { T = t; qs("#intro").hidden = true; qs("#task").hidden = false; draw(); }
function home() { qs("#intro").hidden = false; qs("#task").hidden = true; summary(); }
function summary() {
  const nq = Object.values(S.quiz).filter(Boolean).length, nc = Object.values(S.claims).filter(v => v && v.t !== "").length;
  qs("#dlall").textContent = `download my answers (${nq}/${A.quiz.length} quiz, ${nc}/${A.claims.length} claims)`;
}
function draw() {
  const list = A[T], i = S.i[T], x = list[i];
  qs("#ttag").textContent = T === "quiz" ? `task 1 · quiz · item ${i + 1} of ${list.length}` : `task 2 · claims · note ${i + 1} of ${list.length}`;
  if (T === "quiz") {
    const v = S.quiz[x.item] || "";
    qs("#body").innerHTML = `<p class="dim" style="margin:0">note</p><div class="note">${fmt.esc(x.note)}</div>
      <p style="margin:14px 0 6px"><b>${fmt.esc(x.question)}</b></p>` +
      x.options.map(o => `<label class="opt ${v === o.letter ? "on" : ""}"><input type="radio" name="q" value="${o.letter}" ${v === o.letter ? "checked" : ""}>${o.letter}. ${fmt.esc(o.text)}</label>`).join("");
    qs("#body").querySelectorAll("input").forEach(r => r.onchange = () => { S.quiz[x.item] = r.value; save(); draw(); });
  } else {
    const v = S.claims[x.item] || { t: "", f: "", s: "" };
    qs("#body").innerHTML = `<p class="dim" style="margin:0">true rules of this world</p><div class="rules">${fmt.esc(x.rules)}</div>
      <p class="dim" style="margin:14px 0 0">note</p><div class="note">${fmt.esc(x.note)}</div>
      <div class="shares"><label>general and true (%)<input type="number" min="0" max="100" data-k="t" value="${v.t}"></label>
      <label>false (%)<input type="number" min="0" max="100" data-k="f" value="${v.f}"></label>
      <label>one game only (%)<input type="number" min="0" max="100" data-k="s" value="${v.s}"></label></div><p class="prog" id="sum"></p>`;
    const sum = () => { const w = S.claims[x.item] || v; const n = ["t", "f", "s"].reduce((a, k) => a + (+w[k] || 0), 0); qs("#sum").textContent = `sum ${n}` + (Math.abs(n - 100) > 10 ? " — should be about 100" : ""); };
    qs("#body").querySelectorAll("input").forEach(e => e.oninput = () => { const w = S.claims[x.item] || { ...v }; w[e.dataset.k] = e.value; S.claims[x.item] = w; save(); sum(); });
    sum();
  }
  const done = T === "quiz" ? Object.values(S.quiz).filter(Boolean).length : Object.values(S.claims).filter(w => w && w.t !== "").length;
  qs("#prog").textContent = `${done} of ${list.length} answered`;
  qs("#prev").disabled = i === 0; qs("#nextq").textContent = i === list.length - 1 ? "back to overview ▸" : "next ▸";
}
const csvCell = v => /[",\n]/.test(String(v)) ? `"${String(v).replace(/"/g, '""')}"` : String(v);
function download(name, rows) {
  const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([rows.map(r => r.map(csvCell).join(",")).join("\n") + "\n"], { type: "text/csv" }));
  a.download = name; a.click();
}
qs("#dlall").onclick = () => {
  download(`quiz_${P}.csv`, [["item", "note", "question", "options", "your_answer_letter", "comment"],
    ...A.quiz.map(x => [x.item, x.note, x.question, x.options.map(o => `${o.letter}. ${o.text}`).join("  "), S.quiz[x.item] || "", ""])]);
  setTimeout(() => download(`claims_${P}.csv`, [["item", "true_rules", "note", "share_general_true_%", "share_false_%", "share_one_game_only_%", "comment"],
    ...A.claims.map(x => { const w = S.claims[x.item] || {}; return [x.item, x.rules, x.note, w.t ?? "", w.f ?? "", w.s ?? "", ""]; })]), 400);
};
qs("#intro").querySelectorAll("[data-t]").forEach(b => b.onclick = () => open(b.dataset.t));
qs("#prev").onclick = () => { S.i[T] = Math.max(0, S.i[T] - 1); save(); draw(); };
qs("#nextq").onclick = () => { if (S.i[T] >= A[T].length - 1) return home(); S.i[T]++; save(); draw(); };
qs("#home").onclick = home;
summary();
