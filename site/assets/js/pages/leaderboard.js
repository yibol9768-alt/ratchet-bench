import { shell, data, fmt, qs, rowKeys, store } from "../shell.js";
import { costPerf, curves, heat } from "../charts.js";
shell("leaderboard");

const [rows, models] = await Promise.all([data("leaderboard"), data("models")]);
const byId = Object.fromEntries(models.map(m => [m.id, m]));
qs("#pricedate").textContent = "looked up 2026-10-14";

let opt = { x: store.get("lb.x", "life"), y: store.get("lb.y", "score"), onPick: r => detail(r) };
const draw = () => costPerf(qs("#cp"), rows, opt);
for (const [id, key] of [["#ysel", "y"], ["#xsel", "x"]]) {
  const seg = qs(id);
  seg.querySelectorAll("button").forEach(b => {
    b.classList.toggle("on", b.dataset.v === opt[key]);
    b.onclick = () => { opt[key] = b.dataset.v; store.set("lb." + key, b.dataset.v); seg.querySelectorAll("button").forEach(x => x.classList.toggle("on", x === b)); draw(); };
  });
}
draw(); addEventListener("resize", () => {}); // svg scales by viewBox

// ---- table ------------------------------------------------------------------------------------------------------------------
const COLS = [
  ["#", null, r => "", "rank"],
  ["model", r => r.label, r => `<span class="model">${fmt.esc(r.label)}${r.id.startsWith("deepseek") ? "†" : ""}</span><span class="org">${r.org}</span> ${r.open ? '<span class="badge open">open</span>' : ""}`, "l"],
  ["relay", r => r.relay, r => `<span class="amber">${fmt.n(r.relay)}</span>`],
  ["memory", r => r.memory, r => fmt.n(r.memory)],
  ["loss", r => r.loss[0], r => `<span class="bar-cell"><span class="minibar"><b style="width:${Math.min(100, r.loss[0] / 1 * 100)}%"></b></span>${fmt.n(r.loss[0])} <span class="faint">[${fmt.n(r.loss[1])},${fmt.n(r.loss[2])}]</span></span>`],
  ["share", r => r.share[0], r => fmt.pct(r.share[0])],
  ["rate", r => r.exchange ?? 0, r => r.exchange ? fmt.n(r.exchange, 1) : "—"],
  ["solo", r => r.solo, r => `<span class="dim">${fmt.n(r.solo)}</span>`],
  ["oracle", r => r.oracle, r => `<span class="dim">${fmt.n(r.oracle)}</span>`],
  ["goal R/M", r => r.goal.R, r => `${fmt.pct(r.goal.R)} / ${fmt.pct(r.goal.M)}`],
  ["$/life", r => r.cost_per_life.relay, r => fmt.usd(r.cost_per_life.relay)],
  ["$/seq", r => r.cost_per_sequence.relay, r => fmt.usd(r.cost_per_sequence.relay)],
  ["worlds", r => r.worlds, r => `<span class="dim">${r.worlds}</span>`],
];
let sortBy = 2, asc = false;
function table() {
  const t = qs("#lb"); const sorted = [...rows].sort((a, b) => (COLS[sortBy][1](a) > COLS[sortBy][1](b) ? 1 : -1) * (asc ? 1 : -1));
  t.innerHTML = `<thead><tr>${COLS.map((c, i) => `<th data-i="${i}" class="${c[3] || ""} ${i === sortBy ? "sorted" + (asc ? " asc" : "") : ""}">${c[0]}</th>`).join("")}</tr></thead>
    <tbody>${sorted.map((r, k) => `<tr data-id="${r.id}">${COLS.map((c, i) => `<td class="${c[3] || ""}">${i === 0 ? k + 1 : c[2](r)}</td>`).join("")}</tr>`).join("")}</tbody>`;
  t.querySelectorAll("th").forEach(th => th.onclick = () => { const i = +th.dataset.i; if (!COLS[i][1]) return; asc = i === sortBy ? !asc : false; sortBy = i; table(); });
  t.querySelectorAll("tbody tr").forEach(tr => tr.onclick = () => detail(rows.find(r => r.id === tr.dataset.id)));
}
table();
rowKeys(() => [...document.querySelectorAll("#lb tbody tr")], tr => detail(rows.find(r => r.id === tr.dataset.id)));

curves(qs("#curves"), rows);
heat(qs("#heat"), rows);

// ---- per-model detail -----------------------------------------------------------------------------------------------------
function detail(r) {
  const m = byId[r.id]; const d = qs("#detail"); d.hidden = false;
  qs("#dtag").innerHTML = `${fmt.esc(r.label)} <span class="dim">— ${r.id}</span>`;
  const tok = m.tokens_per_life.relay || [0, 0, 0];
  const dec = r.decomp ? `<h3>What each step costs <span class="dim">(${r.decomp.n} highest-loss worlds)</span></h3>
    <table class="tbl" style="max-width:560px"><tr><th class="l">step</th><th>marks</th></tr>
    <tr><td class="l">Relay → Compaction relay <span class="dim">(repeated compression)</span></td><td>+${fmt.n(r.decomp.repeat[0])}</td></tr>
    <tr><td class="l">Compaction → Record relay <span class="dim">(one compression)</span></td><td>+${fmt.n(r.decomp.once[0])}</td></tr>
    <tr><td class="l">Record relay → Memory <span class="dim">(changing the agent)</span></td><td>${r.decomp.agent[0] >= 0 ? "+" : ""}${fmt.n(r.decomp.agent[0])}</td></tr></table>` : "";
  qs("#dbody").innerHTML = `<div class="grid2"><div>
      <p><b class="amber">${fmt.n(r.relay)}</b> relay · <b>${fmt.n(r.memory)}</b> memory · loss <b>${fmt.n(r.loss[0])}</b> [${fmt.n(r.loss[1])}, ${fmt.n(r.loss[2])}] over ${r.worlds} worlds.</p>
      <p class="dim">Average tokens per relay life: ${Math.round(tok[0]).toLocaleString()} uncached in · ${Math.round(tok[1]).toLocaleString()} cached in ·
        ${Math.round(tok[2]).toLocaleString()} out. List price per 1M: $${m.price.inp} in · $${m.price.cached} cached · $${m.price.out} out
        (<a href="${m.price.src}" target="_blank" rel="noopener">source</a>).</p>
      <p><a href="replay.html?m=${r.id}">▸ watch ${fmt.esc(r.label)} play</a> · <a href="worlds.html?m=${r.id}">▸ its loss on every world</a></p>
    </div><div>${dec}</div></div>`;
  d.scrollIntoView({ behavior: "smooth", block: "start" });
}
