// The picture a human plays. It is drawn from the same observation text the models read, item by item
// (assets/js/render/renderer.js, docs/WEB-SPEC.md §6): nothing is added and nothing is left out.
// renderer.js and interact.js are classic scripts that set window.RatchetRender and window.RatchetInteraction.

let loaded = null;
export function loadRenderer() {
  if (loaded) return loaded;
  const add = src => new Promise((ok, fail) => { const s = document.createElement("script"); s.src = src; s.onload = ok; s.onerror = () => fail(new Error("could not load " + src)); document.head.append(s); });
  loaded = add("assets/js/render/renderer.js").then(() => add("assets/js/render/interact.js"));
  return loaded;
}

// Draw one observation. If `act` is given, attach the controls (clicks, drags, buttons) that turn into actions.
// Returns the parsed screen, to pass back as `previous` next time (it drives the small movement animations).
export function drawScene(scene, controls, theme, worldId, obs, help, act, previous) {
  const R = window.RatchetRender;
  const parsed = R.parse(theme, obs);
  scene.innerHTML = R.render(theme, worldId, obs);
  scene.classList.toggle("inactive", !act);
  if (controls) controls.replaceChildren();
  if (parsed && act && controls) window.RatchetInteraction(scene, controls, parsed, help, act, previous || null);
  return parsed;
}

// A small viewer for a list of observations (earlier lives, replays): a slider over the frames.
export function filmstrip(root, theme, worldId, frames, labels) {
  root.innerHTML = `<div class="filmstrip"><button class="btn" data-d="-1">◂</button><input type="range" min="0" max="${frames.length - 1}" value="${frames.length - 1}">` +
    `<button class="btn" data-d="1">▸</button><span class="pos"></span></div><div class="scene"></div>`;
  const range = root.querySelector("input"), scene = root.querySelector(".scene"), pos = root.querySelector(".pos");
  const show = () => { const i = +range.value; drawScene(scene, null, theme, worldId, frames[i]); pos.textContent = labels ? labels[i] : `${i + 1}/${frames.length}`; };
  range.oninput = show;
  root.querySelectorAll("button").forEach(b => b.onclick = () => { range.value = Math.max(0, Math.min(frames.length - 1, +range.value + +b.dataset.d)); show(); });
  show();
}

// Grid worlds (T1): arrow keys and W A S D move, unless the player is typing somewhere.
export function gridKeys(theme, act) {
  const arrows = { ArrowUp: "U", ArrowDown: "D", ArrowLeft: "L", ArrowRight: "R", w: "U", s: "D", a: "L", d: "R", W: "U", S: "D", A: "L", D: "R" };
  document.addEventListener("keydown", e => {
    if (theme() !== "T1" || e.target.closest("input, textarea, select") || e.metaKey || e.ctrlKey || e.altKey) return;
    const a = arrows[e.key]; if (a) { e.preventDefault(); e.stopPropagation(); act(a); }
  }, true);
}
