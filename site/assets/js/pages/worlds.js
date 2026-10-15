import { shell, data, fmt, qs, param, rowKeys, MODEL_SHORT } from "../shell.js";
import { screenHTML } from "../engine.js";
import { loadRenderer, drawScene } from "../scene.js";
loadRenderer().catch(() => {});
shell("worlds");
const [worlds, lb] = await Promise.all([data("worlds"), data("leaderboard")]);
const TN = { T1: "grid", T2: "machine", T3: "craft", T4: "tool", T5: "care", T6: "trade" };
let theme = param("t") || "all", sort = "id", M = MODEL_SHORT[param("m")] || param("m") || "all", q = "";
qs("#msel").innerHTML = `<option value="all">all models</option>` + lb.map(r => `<option value="${r.id}" ${r.id === M ? "selected" : ""}>${r.label}</option>`).join("");
const short = m => m.replace("gpt-", "").replace("deepseek-v4.1-flash", "deepseek");
const loss = (w, m) => { const v = m === "all" ? Object.values(w.models) : [w.models[m]].filter(Boolean); return v.length ? v.reduce((a, x) => a + x.memory - x.relay, 0) / v.length : -9; };
const hard = w => { const v = Object.values(w.models).map(x => x.first_goal); return v.length ? Math.min(...v) : 0; };

function filters() {
  const opts = [["all", "all"], ...Object.entries(TN).map(([k, n]) => [k, `${k} ${n}`]), ["derived", "derived"]];
  qs("#filters").innerHTML = opts.map(([k, n]) => `<span class="pill ${k === theme ? "on" : ""}" data-k="${k}">${n}</span>`).join("");
  qs("#filters").querySelectorAll(".pill").forEach(p => p.onclick = () => { theme = p.dataset.k; filters(); draw(); });
}
function draw() {
  let ws = worlds.filter(w => theme === "all" ? true : theme === "derived" ? w.split === "derived" : (w.theme === theme && w.split === "core"));
  if (q) ws = ws.filter(w => (w.id + " " + w.mechanics.join(" ") + " " + (w.variant || "")).toLowerCase().includes(q));
  ws.sort(sort === "id" ? (a, b) => a.id.localeCompare(b.id) : sort === "loss" ? (a, b) => loss(b, M) - loss(a, M) : (a, b) => hard(b) - hard(a));
  qs("#count").textContent = `# ${ws.length} shown`;
  qs("#cards").innerHTML = ws.map(w => {
    const ms = Object.entries(w.models).filter(([m]) => M === "all" || m === M);
    return `<div class="card" data-w="${w.id}"><span class="th">${w.theme_name}${w.split === "derived" ? " · derived" : ""}</span><span class="id">${w.id}</span>
      <div class="mech">${w.mechanics.join(" · ")}${w.parent ? `<br><span class="cyan">↳ wave ${w.wave} · from ${w.parent}: ${w.variant}${Array.isArray(w.explain) ? ` [${w.explain.join(", ")}]` : ""}</span>` : ""}${w.excluded ? `<br><span class="bad">excluded from analysis: ${w.excluded}</span>` : ""}</div>
      ${ms.map(([m, v]) => { const L = v.memory - v.relay; return `<div class="lossrow"><span>${short(m)}</span><span class="lb"><b style="width:${Math.max(0, Math.min(100, L / 4 * 100))}%"></b></span><span class="num">${fmt.n(L)}</span></div>`; }).join("") || '<div class="faint" style="font-size:12px">no model runs yet</div>'}
    </div>`;
  }).join("");
  qs("#cards").querySelectorAll(".card").forEach(c => c.onclick = () => detail(c.dataset.w));
}
function detail(id) {
  const w = worlds.find(x => x.id === id); const d = qs("#detail"); d.hidden = false;
  qs("#dtag").innerHTML = `${w.id} <span class="dim">— ${w.theme_name}</span>`;
  const P = w.parent && worlds.find(x => x.id === w.parent);
  const rows = Object.entries(w.models).map(([m, v]) => `<tr><td class="l">${m}</td><td class="amber">${fmt.n(v.relay)}</td><td>${fmt.n(v.memory)}</td><td>${fmt.n(v.memory - v.relay)}</td>${P ? `<td class="dim">${P.models[m] ? fmt.n(P.models[m].memory - P.models[m].relay) : "–"}</td>` : ""}<td class="dim">${v.first_goal === 9 ? "never" : v.first_goal}</td><td class="l"><a href="replay.html?m=${m}&w=${w.id}">replay</a></td></tr>`).join("");
  qs("#dbody").innerHTML = `<div class="grid2"><div>
      <div class="term"><div class="bar"><i></i><i></i><i></i><span class="t">first screen · instance 0 · ${w.life} moves</span></div><div class="scene" id="dpic"></div>
        <details class="textview" style="margin:0;border:0;border-top:1px solid var(--line2)"><summary>the text the models read</summary><pre>${screenHTML(w.first_screen)}</pre></details></div>
      <p class="dim" style="font-size:13px;margin-top:8px">${fmt.esc(w.actions_help)}<br>shortest win ${w.optimal} moves · ${w.instances} starting situations · ${w.n_facts} graded facts</p>
      <p><a class="btn primary" href="play.html?w=${w.id}">▸ play ${w.id}</a></p></div>
    <div><table class="tbl"><tr><th class="l">model</th><th>relay</th><th>memory</th><th>loss</th>${P ? `<th>${w.parent} loss</th>` : ""}<th>memory wins at life</th><th></th></tr>${rows}</table>
      <p class="dim" style="font-size:13px;margin-top:12px">${fmt.esc(w.distinct)}</p>
      <p style="margin:6px 0 4px">designer's note <span class="dim">(spoiler — click to read)</span></p><div class="note spoiler" onclick="this.classList.add('shown')">${fmt.esc(w.oracle_note)}</div></div></div>`;
  loadRenderer().then(() => drawScene(qs("#dpic"), null, w.theme, w.id, w.first_screen)).catch(() => {});
  d.scrollIntoView({ behavior: "smooth" });
}
qs("#sort").querySelectorAll("button").forEach(b => b.onclick = () => { sort = b.dataset.v; qs("#sort").querySelectorAll("button").forEach(x => x.classList.toggle("on", x === b)); draw(); });
qs("#msel").onchange = e => { M = e.target.value; draw(); };
qs("#q").oninput = e => { q = e.target.value.trim().toLowerCase(); draw(); };
rowKeys(() => [...document.querySelectorAll("#cards .card")], c => detail(c.dataset.w));
filters(); draw();
