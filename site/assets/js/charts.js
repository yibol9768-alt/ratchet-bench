// Hand-written SVG charts. Colours come from CSS variables so both themes work.
import { fmt, tip } from "./shell.js";
const css = v => getComputedStyle(document.documentElement).getPropertyValue(v).trim();
const NS = "http://www.w3.org/2000/svg";
function svg(w, h) { const s = document.createElementNS(NS, "svg"); s.setAttribute("viewBox", `0 0 ${w} ${h}`); s.setAttribute("class", "chart"); return s; }
function add(s, tag, a, text) { const e = document.createElementNS(NS, tag); for (const [k, v] of Object.entries(a)) e.setAttribute(k, v); if (text !== undefined) e.textContent = text; s.append(e); return e; }

// ---- cost vs performance: one vertical stick per model (Relay -> Memory), Solo and Oracle marked, Pareto front over Relay ----
export function costPerf(root, rows, opt = {}) {
  const x = opt.x || "life", y = opt.y || "score";
  const W = 900, H = 470, L = 64, R = 170, T = 24, B = 54; root.innerHTML = "";
  const s = svg(W, H); root.append(s); const t = tip();
  const cost = r => x === "life" ? r.cost_per_life.relay : r.cost_per_sequence.relay;
  const pts = rows.filter(r => cost(r));
  const lo = Math.log10(Math.min(...pts.map(cost)) / 2), hi = Math.log10(Math.max(...pts.map(cost)) * 2);
  const px = v => L + (Math.log10(v) - lo) / (hi - lo) * (W - L - R);
  const ymax = y === "score" ? 5 : 0.6; const py = v => T + (1 - v / ymax) * (H - T - B);
  // grid
  for (let e = Math.ceil(lo); e <= Math.floor(hi); e++) for (const m of [1, 2, 5]) {
    const v = m * 10 ** e; if (Math.log10(v) < lo || Math.log10(v) > hi) continue;
    add(s, "line", { x1: px(v), x2: px(v), y1: T, y2: H - B, class: "gridl", "stroke-dasharray": m === 1 ? "" : "2 4" });
    if (m !== 5) add(s, "text", { x: px(v), y: H - B + 18, "text-anchor": "middle" }, fmt.usd(v));
  }
  const yt = y === "score" ? [0, 1, 2, 3, 4, 5] : [0, .1, .2, .3, .4, .5, .6];
  for (const v of yt) { add(s, "line", { x1: L, x2: W - R, y1: py(v), y2: py(v), class: "gridl" }); add(s, "text", { x: L - 10, y: py(v) + 4, "text-anchor": "end" }, y === "score" ? v : `${Math.round(v * 100)}%`); }
  add(s, "text", { x: (L + W - R) / 2, y: H - 12, "text-anchor": "middle", class: "lab" }, x === "life" ? "cost per life (USD, log scale, at list API prices)" : "cost per 8-life sequence (USD, log scale)");
  add(s, "text", { x: 16, y: (T + H - B) / 2, transform: `rotate(-90 16 ${(T + H - B) / 2})`, "text-anchor": "middle", class: "lab" }, y === "score" ? "marks in lives 5–8 (of 5)" : "share of learning lost at the handoff");
  if (y === "score") {
    // Pareto front of Relay score: cheapest-first staircase
    const sorted = [...pts].sort((a, b) => cost(a) - cost(b)); let best = -1, front = [];
    for (const r of sorted) if (r.relay > best) { best = r.relay; front.push(r); }
    let d = ""; front.forEach((r, i) => { d += (i ? `H${px(cost(r))}V${py(r.relay)}` : `M${px(cost(r))} ${py(r.relay)}`); });
    d += `H${W - R}`;
    add(s, "path", { d, fill: "none", stroke: css("--relay"), "stroke-width": 1.2, "stroke-dasharray": "5 4", opacity: .55 });
    add(s, "text", { x: px(cost(front[0])) - 8, y: py(front[0].relay) + 20, "text-anchor": "middle", fill: css("--relay") }, "relay frontier");
  }
  for (const r of pts) {
    const X = px(cost(r)); const g = document.createElementNS(NS, "g"); g.style.cursor = "pointer"; s.append(g);
    if (y === "score") {
      add(g, "line", { x1: X, x2: X, y1: py(r.relay), y2: py(r.memory), stroke: css("--fg"), "stroke-width": 2.2, opacity: .55 });
      add(g, "line", { x1: X, x2: X, y1: py(r.solo), y2: py(r.relay), stroke: css("--faint"), "stroke-width": 1, "stroke-dasharray": "2 3" });
      add(g, "circle", { cx: X, cy: py(r.solo), r: 4.5, fill: css("--bg"), stroke: css("--solo"), "stroke-width": 1.6 });
      add(g, "path", { d: `M${X} ${py(r.oracle) - 6} l5.5 9.5 h-11 z`, fill: css("--oracle") });
      add(g, "rect", { x: X - 6, y: py(r.memory) - 6, width: 12, height: 12, fill: css("--memory") });
      add(g, "circle", { cx: X, cy: py(r.relay), r: 7, fill: css("--relay"), stroke: css("--bg"), "stroke-width": 2 });
      add(g, "text", { x: X + 12, y: (py(r.relay) + py(r.memory)) / 2 + 4, class: "lab" }, r.label);
      add(g, "text", { x: X + 12, y: (py(r.relay) + py(r.memory)) / 2 + 19 }, `−${fmt.n(r.loss[0])} at handoff`);
    } else {
      add(g, "circle", { cx: X, cy: py(r.share[0]), r: 7, fill: css("--relay") });
      add(g, "line", { x1: X, x2: X, y1: py(r.share[1]), y2: py(Math.min(r.share[2], ymax)), stroke: css("--relay"), "stroke-width": 1.5 });
      add(g, "text", { x: X + 12, y: py(r.share[0]) + 4, class: "lab" }, r.label);
    }
    const h = `<b class="amber">${fmt.esc(r.label)}</b> <span class="dim">${r.worlds} worlds</span><br>
      relay <b>${fmt.n(r.relay)}</b> · memory <b>${fmt.n(r.memory)}</b> · loss <b>${fmt.n(r.loss[0])}</b> <span class="dim">[${fmt.n(r.loss[1])}, ${fmt.n(r.loss[2])}]</span><br>
      solo ${fmt.n(r.solo)} · oracle ${fmt.n(r.oracle)} · share lost ${fmt.pct(r.share[0])}<br>
      cost/life ${fmt.usd(r.cost_per_life.relay)} · cost/sequence ${fmt.usd(r.cost_per_sequence.relay)}`;
    g.addEventListener("mousemove", e => t.show(h, e)); g.addEventListener("mouseleave", t.hide);
    g.addEventListener("click", () => opt.onPick && opt.onPick(r));
  }
}

// ---- small multiples: eight-life curves per model ------------------------------------------------------------------------
export function curves(root, rows) {
  root.innerHTML = ""; const t = tip();
  for (const r of rows) {
    const W = 260, H = 170, L = 26, T = 22, B = 22, Rr = 8; const s = svg(W, H);
    const box = document.createElement("div"); box.append(s); root.append(box);
    const px = i => L + i * (W - L - Rr) / 7, py = v => T + (1 - v / 5) * (H - T - B);
    add(s, "text", { x: L, y: 14, class: "lab" }, r.label);
    for (const v of [0, 1, 2, 3, 4, 5]) { add(s, "line", { x1: L, x2: W - Rr, y1: py(v), y2: py(v), class: "gridl" }); if (v % 1 === 0) add(s, "text", { x: L - 6, y: py(v) + 4, "text-anchor": "end", "font-size": 10 }, v); }
    for (let i = 0; i < 8; i++) add(s, "text", { x: px(i), y: H - 6, "text-anchor": "middle", "font-size": 10 }, i + 1);
    const series = [["memory", r.curves.memory, "--memory", ""], ["relay", r.curves.relay, "--relay", ""]];
    if (r.decomp) { series.unshift(["compaction*", r.decomp.curves.C, "--compact", "4 3"], ["record*", r.decomp.curves.F, "--record", "2 3"]); }
    for (const [name, v, col, dash] of series) {
      add(s, "path", { d: v.map((y, i) => `${i ? "L" : "M"}${px(i)} ${py(y)}`).join(""), fill: "none", stroke: css(col), "stroke-width": name.endsWith("*") ? 1.4 : 2.2, "stroke-dasharray": dash });
    }
    s.addEventListener("mousemove", e => t.show(`<b class="amber">${fmt.esc(r.label)}</b><br>relay ${r.curves.relay.map(v => fmt.n(v, 1)).join(" ")}<br>memory ${r.curves.memory.map(v => fmt.n(v, 1)).join(" ")}${r.decomp ? `<br><span class="dim">* compaction and record relay: ${r.decomp.n} highest-loss worlds</span>` : ""}`, e));
    s.addEventListener("mouseleave", t.hide);
  }
}

// ---- heatmap: model x theme loss ---------------------------------------------------------------------------------------------
export function heat(root, rows) {
  const TH = [["T1", "grid"], ["T2", "machine"], ["T3", "craft"], ["T4", "tool"], ["T5", "care"], ["T6", "trade"]];
  const cw = 112, ch = 36, L = 200, T = 30, W = L + 6 * cw + 10; const H = T + rows.length * ch + 8; root.innerHTML = "";
  const s = svg(W, H); root.append(s); const t = tip();
  TH.forEach(([k, n], j) => add(s, "text", { x: L + j * cw + cw / 2, y: 18, "text-anchor": "middle" }, n));
  rows.forEach((r, i) => {
    add(s, "text", { x: L - 12, y: T + i * ch + ch / 2 + 4, "text-anchor": "end", class: "lab" }, r.label);
    TH.forEach(([k, n], j) => {
      const c = r.theme[k[1]]; const v = c ? c.loss : null; const a = v === null ? 0 : Math.max(0, Math.min(1, v / 1.5));
      const rect = add(s, "rect", { x: L + j * cw + 2, y: T + i * ch + 2, width: cw - 4, height: ch - 4, fill: css("--relay"), "fill-opacity": v === null ? 0 : .08 + .8 * a, stroke: css("--line") });
      add(s, "text", { x: L + j * cw + cw / 2, y: T + i * ch + ch / 2 + 4, "text-anchor": "middle", fill: a > .55 ? css("--bg") : css("--fg") }, v === null ? "·" : fmt.n(v));
      rect.addEventListener("mousemove", e => t.show(`<b>${fmt.esc(r.label)}</b> · ${n}<br>loss ${fmt.n(v)} over ${c ? c.n : 0} worlds<br>memory ${c ? fmt.n(c.M) : "—"}`, e));
      rect.addEventListener("mouseleave", t.hide);
    });
  });
}
