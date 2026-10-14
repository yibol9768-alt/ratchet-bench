import { shell, data, fmt, qs } from "../shell.js";
shell("home");
const [lb, feat, worlds] = await Promise.all([data("leaderboard"), data("featured"), data("worlds")]);

// ---- three numbers, all computed from the leaderboard ------------------------------------------------------------------
const lose = lb.filter(r => r.loss[1] > 0).length;
const maxShare = lb.reduce((a, r) => r.share[0] > a.share[0] ? r : a);
const rec = lb.filter(r => r.decomp && r.decomp.repeat).map(r => ({ r, f: r.decomp.repeat[0] / (r.decomp.M - r.decomp.R) })).filter(x => x.r.id !== "gpt-5.6-terra");
const lo = Math.min(...rec.map(x => x.f)), hi = Math.max(...rec.map(x => x.f));
qs("#stats").innerHTML = `
  <div class="stat"><div class="big">${lose}/${lb.length}</div><div class="lab">models lose at the handoff, with a 95% interval above zero</div></div>
  <div class="stat"><div class="big">${fmt.pct(maxShare.share[0])}</div><div class="lab">of what ${fmt.esc(maxShare.label)} learns alone is lost when it hands over</div></div>
  <div class="stat"><div class="big">${fmt.pct(lo)}–${fmt.pct(hi)}</div><div class="lab">of the loss comes back when the note's writer may read the full record (two strongest models, hardest worlds)</div></div>`;

// ---- live dual terminal ---------------------------------------------------------------------------------------------------
const dots = m => `<span class="mk">${"●".repeat(m)}${"○".repeat(5 - m)}</span>`;
const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
function play(node, lives) {
  let g = 0, html = "";
  const sleep = ms => new Promise(r => setTimeout(r, reduce ? 0 : ms));
  (async function loop() {
    for (;;) {
      html = ""; node.innerHTML = "";
      for (g = 0; g < lives.length; g++) {
        const L = lives[g]; const head = `<span class="sys">life ${g + 1}</span>  ${dots(L.mark)}  <span class="${L.mark === 5 ? "good" : "sys"}">${L.end}</span>\n`;
        html += head; node.innerHTML = html + "<span class='act'>▋</span>";
        await sleep(350);
        if (g === lives.length - 1) break;
        const note = L.note || "(no note)"; let shown = "";
        for (let i = 0; i < note.length; i += reduce ? note.length : 3) { shown = note.slice(0, i + 3); node.innerHTML = html + `<span class="act">note›</span> ${fmt.esc(shown)}▋`; await sleep(14); }
        html += `<span class="act">note›</span> ${fmt.esc(note)}${L.cut ? ' <span class="bad">[cut at 300]</span>' : ""}\n\n`;
        node.innerHTML = html; node.scrollTop = node.scrollHeight; await sleep(900);
        // keep only the last two generations on screen
        const parts = html.split("\n\n"); if (parts.length > 3) html = parts.slice(-3).join("\n\n");
      }
      await sleep(4000);
    }
  })();
}
play(qs("#relay"), feat.relay); play(qs("#compact"), feat.compaction);

// ---- themes ---------------------------------------------------------------------------------------------------------------
const TH = { T1: ["grid", "a tile vanishes after it is crossed once"], T2: ["machine", "lamps show what the dials must be set to"],
  T3: ["craft", "the order of inputs decides the product"], T4: ["tool", "a change takes effect only after a commit"],
  T5: ["care", "a quantity grows only inside a narrow band"], T6: ["trade", "a party answers only after a greeting"] };
qs("#themes").innerHTML = Object.entries(TH).map(([k, [n, ex]]) => {
  const n_ = worlds.filter(w => w.theme === k && w.split === "core").length;
  return `<a class="card" href="worlds.html?t=${k}" style="text-decoration:none;color:inherit"><span class="th">${n_} worlds</span><span class="id">${k} ${n}</span>
    <div class="mech">e.g. ${ex}</div></a>`;
}).join("");
