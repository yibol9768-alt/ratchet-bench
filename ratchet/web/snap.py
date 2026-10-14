"""Rasterize the observation-only browser renderer with a persistent Chromium page.

Use the browser QA Python when Playwright is not installed in your interpreter:
  python -m ratchet.web.snap   # with Playwright installed: \
      worlds/T2/T2-003 --instance 0 --steps 3 --out docs/web-screens/model-view/T2

No model API or engine internals are used by Snapper. The CLI uses world.solve
only to choose the requested demonstration actions.
"""
import argparse
from pathlib import Path
import time

RENDERER = Path(__file__).parent / "static" / "render" / "renderer.js"
import os, sys
QA_PYTHON = os.environ.get("RATCHET_QA_PYTHON", sys.executable)  # a Python with Playwright installed


class Snapper:
    """One browser and one page, reused until close(); use as a context manager.

    png(theme, world_id, observation_text) returns a 1024-wide PNG, with height
    determined by the complete scene. Calls must run on the creating thread.
    """
    def __init__(self, executable_path=None):
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as exc:
            raise RuntimeError(
                "Snapper requires Playwright and Chromium. Use " + QA_PYTHON +
                " -m ratchet.web.snap (plain python3 has no Playwright)."
            ) from exc
        self._pw = sync_playwright().start()
        self._browser = None
        try:
            if executable_path is None:
                candidates = sorted((Path.home() / ".cache/ms-playwright").glob(
                    "chromium_headless_shell-*/chrome-headless-shell-linux64/chrome-headless-shell"))
                executable_path = str(candidates[-1]) if candidates else None
            self._browser = self._pw.chromium.launch(
                headless=True, executable_path=executable_path,
                args=["--disable-dev-shm-usage"])
            self._page = self._browser.new_page(
                viewport={"width": 1024, "height": 768}, device_scale_factor=1,
                color_scheme="dark", reduced_motion="reduce")
            self._page.set_content('<!doctype html><html><head><meta charset="utf-8">'
                                   '<style>body{margin:0}svg{display:block}</style>'
                                   '</head><body><div id="scene"></div></body></html>')
            self._page.add_script_tag(path=str(RENDERER))
        except Exception:
            self.close()
            raise

    def svg(self, theme, world_id, observation_text):
        """Exact output of the same pure JS function that the browser uses."""
        return self._page.evaluate(
            "([t,w,o]) => RatchetRender.render(t,w,o)",
            [theme, world_id, observation_text])

    def png(self, theme, world_id, observation_text):
        svg = self.svg(theme, world_id, observation_text)
        self._page.evaluate("s => {document.getElementById('scene').innerHTML=s;}", svg)
        self._page.evaluate("() => document.fonts.ready")
        return self._page.locator("svg").screenshot(type="png", animations="disabled")

    def close(self):
        if self._browser is not None:
            self._browser.close()
            self._browser = None
        self._pw.stop()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("world")
    parser.add_argument("--instance", type=int, default=0)
    parser.add_argument("--steps", type=int, default=3)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.steps < 0:
        parser.error("--steps must be non-negative")
    from ratchet.core import load_world
    world = load_world(args.world)
    if not 0 <= args.instance < world.n_instances:
        parser.error("--instance is out of range")
    game = world.instance(args.instance)
    actions = world.solve(args.instance)[:args.steps] if args.steps else []
    args.out.mkdir(parents=True, exist_ok=True)
    try:
        start = time.perf_counter()
        with Snapper() as snapper:
            print(f"Chromium startup: {time.perf_counter() - start:.3f}s")
            for i in range(len(actions) + 1):
                if i:
                    game.step(actions[i - 1])
                start = time.perf_counter()
                png = snapper.png(world.theme, world.id, game.observe())
                path = args.out / f"{world.id}-{i:03}.png"
                path.write_bytes(png)
                print(f"{path}: {len(png)} bytes, {time.perf_counter() - start:.3f}s")
    except RuntimeError as exc:
        parser.exit(1, str(exc) + "\n")


if __name__ == "__main__":
    main()
