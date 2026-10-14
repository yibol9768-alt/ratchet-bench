import argparse
import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
V2 = ROOT.parents[1]

sys.path.insert(0, str(ROOT))
from ratchet.check_set import main as check_set
from ratchet.check_world import check as check_world
from ratchet.cli import run as run_condition
from ratchet.conditions import CONDITIONS
from ratchet import harness, memory_run


class FakeModel:
    """Deterministic offline model: consumes one legal-shaped reply at a time."""
    def __call__(self, _args, messages):
        last = messages[-1].get("content", "")
        if isinstance(last, list):
            last = " ".join(str(x.get("text", "")) for x in last if isinstance(x, dict))
        if "Write a note" in str(last) or "Write the note" in str(last) or "revised note" in str(last):
            return json.dumps({"note": "Offline fake model note."}), {"fake": True}
        return json.dumps({"actions": ["wait"]}), {"fake": True}


class ReleaseTests(unittest.TestCase):
    def test_public_condition_layer(self):
        self.assertEqual(set(CONDITIONS), {"solo", "oracle", "relay", "compaction", "record", "memory"})
        self.assertEqual(CONDITIONS["relay"]["internal"], "chain")
        self.assertEqual(CONDITIONS["compaction"]["note_style"], "compact")
        self.assertEqual(CONDITIONS["record"]["note_style"], "transcript")
        self.assertEqual(CONDITIONS["memory"]["internal"], "memory_run")

    def test_fake_model_runs_every_condition_on_two_worlds(self):
        fake = FakeModel()
        old_harness, old_memory = harness.call, memory_run.call
        harness.call = fake
        memory_run.call = fake
        try:
            with tempfile.TemporaryDirectory() as td:
                for wid in ("T1-001", "T2-001"):
                    for condition in CONDITIONS:
                        args = argparse.Namespace(**{
                            "world": str(ROOT / "worlds" / "core" / wid[:2] / wid),
                            "condition": condition, "base_url": "offline", "model": "fake",
                            "key_env": "UNUSED", "api": "chat", "reasoning_effort": None,
                            "note_limit": 300, "chains": 1, "runs": 1, "generations": 1,
                            "lives": 1, "parallel": 1, "resume": None, "out": td,
                            "max_tokens": 100, "timeout": 1, "view": "text"})
                        run_condition(args)
                produced = list(Path(td).rglob("SUMMARY.json"))
                self.assertEqual(len(produced), 12)
                self.assertTrue(all(json.loads(p.read_text())["condition"] in {"solo", "oracle", "chain", "memory"} for p in produced))
        finally:
            harness.call, memory_run.call = old_harness, old_memory

    def test_admission_checks_all_core_worlds(self):
        worlds = sorted((ROOT / "worlds" / "core").glob("*/*"))
        self.assertEqual(len(worlds), 56)
        for world in worlds:
            with self.subTest(world=world.name):
                ok, details = check_world(str(world))
                self.assertTrue(ok, [k for k, v in details.items() if not v["pass"]])
        for theme in sorted((ROOT / "worlds" / "core").iterdir()):
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertTrue(check_set(str(theme)))

    @unittest.skipUnless((V2 / "ratchet" / "core.py").exists(), "needs the development tree")
    def test_copied_engines_match_v2_screens_on_all_core_worlds(self):
        world_dirs = [str(p) for p in sorted((ROOT / "worlds" / "core").glob("*/*"))]
        code = r'''
import json,sys
from ratchet.core import load_world
out=[]
for path in sys.argv[1:]:
    w=load_world(path); rows=[]
    for k in range(w.n_instances):
        inst=w.instance(k); rows.append([inst.observe()])
        for action in w.solve(k):
            inst.step(action); rows[-1].append(inst.observe())
    out.append(rows)
print(json.dumps(out,ensure_ascii=False,separators=(",",":")))
'''
        def snap(pythonpath, cwd, paths):
            env = os.environ.copy(); env["PYTHONPATH"] = str(pythonpath)
            return subprocess.check_output([sys.executable, "-c", code, *paths], cwd=cwd, env=env, text=True)
        copied = snap(ROOT, ROOT, world_dirs)
        original_paths = [str(V2 / "worlds" / p.split("/worlds/core/", 1)[1]) for p in world_dirs]
        original = snap(V2, V2, original_paths)
        self.assertEqual(json.loads(copied), json.loads(original))

    def test_manifest_hashes_and_world_count(self):
        manifest = json.loads((ROOT / "worlds" / "MANIFEST.json").read_text())
        self.assertEqual(manifest["world_count"], 56)
        self.assertEqual(len(manifest["worlds"]), 56)
        import hashlib
        for item in manifest["worlds"]:
            d = ROOT / "worlds" / "core" / item["id"][:2] / item["id"]
            self.assertEqual(set(item["files"]), {p.name for p in d.iterdir() if p.is_file()})
            for name, digest in item["files"].items():
                self.assertEqual(hashlib.sha256((d / name).read_bytes()).hexdigest(), digest)


if __name__ == "__main__":
    unittest.main()
