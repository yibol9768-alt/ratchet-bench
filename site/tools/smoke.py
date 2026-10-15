"""Browser smoke test of the RATCHET site, locally or after a deploy. Needs Playwright with Chromium.
  python site/tools/smoke.py                                   # serves ./site on a free local port and tests it
  python site/tools/smoke.py https://<project>.pages.dev       # tests a deployed copy
Checks every page loads without console errors, the leaderboard draws, and the play page boots the Python engine
(Pyodide from jsDelivr) and wins life 1 of T2-005 with the designer's solution. Screenshots go to ./site-smoke/."""
import functools, http.server, os, pathlib, socketserver, sys, threading
from playwright.sync_api import sync_playwright

PAGES = ["index.html", "leaderboard.html", "worlds.html", "evaluate.html", "paper.html", "audit.html?p=smoke", "study.html?p=smoke&w=T1-010&cond=practice", "human.html?p=A"]
SOLUTION = ['set rapl 1', 'set fogn 2', 'press dimn', 'wait', 'press budo', 'set rapl 2', 'set fogn 0', 'press dimn', 'wait',
            'press budo', 'set rapl 3', 'set fogn 3', 'press dimn', 'wait', 'press budo', 'set rapl 0', 'set fogn 2', 'press dimn',
            'wait', 'press budo']          # world T2-005, instance 0 (ratchet.core.load_world(...).solve(0))

def serve(root):
    h = functools.partial(http.server.SimpleHTTPRequestHandler, directory=root)
    s = socketserver.TCPServer(("127.0.0.1", 0), h); threading.Thread(target=s.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{s.server_address[1]}"

base = sys.argv[1].rstrip("/") if len(sys.argv) > 1 else serve(os.path.abspath("site"))
out = pathlib.Path("site-smoke"); out.mkdir(exist_ok=True); fails = []
with sync_playwright() as p:
    exe = sorted(pathlib.Path.home().glob(".cache/ms-playwright/chromium_headless_shell-*/chrome-*/*headless*shell*"))
    b = p.chromium.launch(executable_path=str(exe[-1]) if exe else None, headless=True)
    for name in PAGES + ["play.html?w=T2-005", "replay.html?m=gpt-6.1-sol&w=T2-005"]:
        pg = b.new_page(viewport={"width": 1440, "height": 900}); errs = []
        pg.on("pageerror", lambda e: errs.append(str(e))); pg.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
        pg.goto(f"{base}/{name}", wait_until="networkidle")
        if name.startswith("play"):
            pg.wait_for_selector("#scene svg", timeout=180000)          # the picture humans play
            pg.click("#scene [data-action]")                             # one click in the picture must cost a move
            if "moves left: 32" not in pg.text_content("#screen"): errs.append("play: a click in the picture did not act")
            pg.click("#textview summary")
            for a in SOLUTION: pg.fill("#cmd", a); pg.press("#cmd", "Enter")
            if "all marks lit" not in pg.inner_text("#gstatus"): errs.append("play: T2-005 not won with the designer's solution")
        elif name.startswith("replay"):
            pg.wait_for_function("document.querySelector('#rbar').textContent.includes('instance')", timeout=180000)
            if not pg.query_selector("#rpic svg"): errs.append("replay: no picture")
        elif name.startswith("leaderboard"):
            pg.wait_for_selector("#cp svg circle"); pg.wait_for_selector("#lb tbody tr")
        else: pg.wait_for_timeout(1500)
        shot = out / (name.split("?")[0].replace(".html", "") + ".png"); pg.screenshot(path=str(shot), full_page=True)
        print(("ok  " if not errs else "FAIL"), name, "; ".join(errs[:3])); fails += errs; pg.close()
    b.close()
print("SMOKE PASSED" if not fails else f"SMOKE FAILED ({len(fails)} errors)"); sys.exit(1 if fails else 0)
