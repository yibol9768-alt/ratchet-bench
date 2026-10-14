// Shared shell for every page: prompt bar, navigation, command palette, theme, footer, data helpers.
const PAGES = [
  ["home", "index.html", "~", "1"], ["leaderboard", "leaderboard.html", "~/leaderboard", "2"], ["play", "play.html", "~/play", "3"],
  ["replay", "replay.html", "~/replay", "4"], ["worlds", "worlds.html", "~/worlds", "5"], ["evaluate", "evaluate.html", "~/evaluate", "6"],
  ["paper", "paper.html", "~/paper", "7"],
];
const store = {
  get(k, d) { try { const v = localStorage.getItem("ratchet:" + k); return v === null ? d : JSON.parse(v); } catch { return d; } },
  set(k, v) { try { localStorage.setItem("ratchet:" + k, JSON.stringify(v)); } catch {} },
};
export { store };

const cache = {};
export function data(name) {
  if (!cache[name]) cache[name] = fetch(`data/${name}.json`).then(r => { if (!r.ok) throw new Error(name); return r.json(); });
  return cache[name];
}
export const fmt = {
  n: (v, d = 2) => (v === null || v === undefined || Number.isNaN(v)) ? "—" : Number(v).toFixed(d),
  pct: v => (v === null || v === undefined) ? "—" : `${Math.round(v * 100)}%`,
  usd: v => v === null || v === undefined ? "—" : v < 0.01 ? `$${v.toFixed(4)}` : v < 1 ? `$${v.toFixed(3)}` : `$${v.toFixed(2)}`,
  esc: s => String(s ?? "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c])),
};
export const el = (tag, attrs = {}, html = "") => { const e = document.createElement(tag); for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v); e.innerHTML = html; return e; };
export const qs = (s, r = document) => r.querySelector(s);
export const param = k => new URLSearchParams(location.search).get(k);

export function tip() {
  let t = document.querySelector(".tip");
  if (!t) { t = el("div", { class: "tip" }); t.style.display = "none"; document.body.append(t); }
  return {
    show(html, ev) { t.innerHTML = html; t.style.display = "block"; const x = Math.min(ev.clientX + 14, innerWidth - t.offsetWidth - 8); t.style.left = x + "px"; t.style.top = (ev.clientY + 14) + "px"; },
    hide() { t.style.display = "none"; },
  };
}

function applyTheme(t) { document.documentElement.dataset.theme = t; store.set("theme", t); }
function applyCrt(on) { document.body.classList.toggle("crt", on); store.set("crt", on); }

function typePath(node, text) {
  if (matchMedia("(prefers-reduced-motion: reduce)").matches) { node.textContent = text; return; }
  let i = 0; const tick = () => { node.textContent = text.slice(0, ++i); if (i < text.length) setTimeout(tick, 28); }; tick();
}

// ---- command palette ----------------------------------------------------------------------------------------------------
const COMMANDS = [
  ["home", "go to the front page", () => go("index.html")],
  ["lb", "leaderboard", () => go("leaderboard.html")],
  ["play <world>", "play a world, e.g. play T2-005", a => go("play.html" + (a ? `?w=${a.toUpperCase()}` : ""))],
  ["replay <model> <world>", "watch a model, e.g. replay sol T2-005", (a, b) => go(`replay.html?m=${encodeURIComponent(a || "")}&w=${(b || "").toUpperCase()}`)],
  ["worlds", "all worlds", () => go("worlds.html")],
  ["eval", "evaluate your own model", () => go("evaluate.html")],
  ["paper", "abstract and citation", () => go("paper.html")],
  ["theme phosphor|paper", "switch colour theme", a => applyTheme(a === "paper" ? "paper" : "phosphor")],
  ["crt on|off", "scanlines", a => applyCrt(a !== "off")],
  ["help", "keyboard shortcuts", () => alert("Shortcuts\n\n:  or  /   command palette\n1-7       jump to a page\nj / k     move in tables and lists\nenter     open\nt         toggle theme\n?         this help")],
];
function go(href) { location.href = href; }
function palette() {
  const p = el("div", { class: "palette" }, `<div class="box"><input placeholder=":command   (try: play T2-005, lb, replay sol T2-005, theme paper)" spellcheck="false"><ul></ul></div>`);
  document.body.append(p);
  const inp = qs("input", p), ul = qs("ul", p); let sel = 0, shown = [];
  const render = () => {
    const q = inp.value.trim().replace(/^:/, ""); const head = q.split(/\s+/)[0] || "";
    shown = COMMANDS.filter(c => c[0].startsWith(head) || head === "" || c[0].includes(head));
    sel = Math.min(sel, Math.max(shown.length - 1, 0));
    ul.innerHTML = shown.map((c, i) => `<li class="${i === sel ? "on" : ""}" data-i="${i}"><span>${fmt.esc(c[0])}</span><span class="k">${fmt.esc(c[1])}</span></li>`).join("");
  };
  const run = () => {
    const q = inp.value.trim().replace(/^:/, ""); const [head, ...args] = q.split(/\s+/);
    const c = COMMANDS.find(c => c[0].split(" ")[0] === head) || shown[sel]; if (!c) return;
    close(); c[2](...args);
  };
  const open = () => { p.classList.add("open"); inp.value = ""; sel = 0; render(); inp.focus(); };
  const close = () => p.classList.remove("open");
  inp.addEventListener("input", render);
  inp.addEventListener("keydown", e => {
    if (e.key === "Escape") close();
    else if (e.key === "Enter") run();
    else if (e.key === "ArrowDown" || (e.ctrlKey && e.key === "n")) { sel = Math.min(sel + 1, shown.length - 1); render(); e.preventDefault(); }
    else if (e.key === "ArrowUp" || (e.ctrlKey && e.key === "p")) { sel = Math.max(sel - 1, 0); render(); e.preventDefault(); }
    else if (e.key === "Tab" && shown[sel]) { inp.value = shown[sel][0].split(" ")[0] + " "; render(); e.preventDefault(); }
  });
  ul.addEventListener("click", e => { const li = e.target.closest("li"); if (li) { sel = +li.dataset.i; inp.value = shown[sel][0].split(" ")[0]; run(); } });
  p.addEventListener("click", e => { if (e.target === p) close(); });
  return open;
}

export function shell(page) {
  applyTheme(store.get("theme", "phosphor")); applyCrt(store.get("crt", true));
  const cur = PAGES.find(p => p[0] === page) || PAGES[0];
  const top = el("header", { class: "topbar" }, `<div class="in">
    <a class="prompt" href="index.html" style="text-decoration:none">ratchet<span class="host">@bench</span>:<span class="path"></span>$ <span class="cur"></span></a>
    <nav class="nav">${PAGES.map(p => `<a href="${p[1]}" class="${p[0] === page ? "on" : ""}"><span class="k">${p[3]}</span>${p[0] === "home" ? "home" : p[0]}</a>`).join("")}</nav>
    <div class="tools"><button class="btn" id="pal" title="command palette">:</button><button class="btn" id="thm" title="theme (t)">◐</button></div></div>`);
  document.body.prepend(top);
  typePath(qs(".path", top), cur[2]);
  const openPal = palette();
  qs("#pal").onclick = openPal;
  qs("#thm").onclick = () => applyTheme(document.documentElement.dataset.theme === "paper" ? "phosphor" : "paper");
  document.addEventListener("keydown", e => {
    if (e.target.closest("input, textarea, select, [contenteditable]") || e.metaKey || e.ctrlKey || e.altKey) return;
    if (e.key === ":" || e.key === "/") { e.preventDefault(); openPal(); }
    else if (e.key === "t") applyTheme(document.documentElement.dataset.theme === "paper" ? "phosphor" : "paper");
    else if (e.key === "?") COMMANDS.find(c => c[0] === "help")[2]();
    else if (/^[1-7]$/.test(e.key)) go(PAGES[+e.key - 1][1]);
  });
  const foot = el("footer", {}, `<div class="in"><span>RATCHET v<span id="ver">0.1</span> · data <code id="dh">…</code> · built <span id="bt">…</span></span>
    <span><code>curl -O &lt;site&gt;/data/leaderboard.json</code></span><span>press <kbd>:</kbd> for commands · <kbd>?</kbd> help</span></div>`);
  document.body.append(foot);
  data("meta").then(m => { qs("#ver").textContent = m.version; qs("#bt").textContent = m.built; }).catch(() => {});
  fetch("data/manifest.json").then(r => r.json()).then(m => { qs("#dh").textContent = (m["data/leaderboard.json"] || {}).sha256 || "?"; }).catch(() => {});
}

// keyboard row navigation for tables/lists: rows = NodeList getter, onOpen(row)
export function rowKeys(getRows, onOpen) {
  let i = -1;
  document.addEventListener("keydown", e => {
    if (e.target.closest("input, textarea, select") || document.querySelector(".palette.open")) return;
    const rows = getRows(); if (!rows.length) return;
    if (e.key === "j" || e.key === "k") {
      i = Math.max(0, Math.min(rows.length - 1, i + (e.key === "j" ? 1 : -1)));
      rows.forEach((r, k) => r.classList.toggle("sel", k === i)); rows[i].scrollIntoView({ block: "nearest" });
    } else if (e.key === "Enter" && i >= 0) onOpen(rows[i]);
  });
}
export const MODEL_SHORT = { sol: "gpt-6.1-sol", astra: "gpt-6-astra", terra: "gpt-5.6-terra", luna: "gpt-6-luna", "luna5": "gpt-5.6-luna", deepseek: "deepseek-v4.1-flash", ds: "deepseek-v4.1-flash" };
