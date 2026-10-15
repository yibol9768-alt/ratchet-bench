"""Offline release checks; no parent checkout, sockets, keys, or model APIs required."""
import argparse
import contextlib
import hashlib
import io
import json
from pathlib import Path
import shutil
import tempfile
import unittest
import warnings
from unittest.mock import patch

from ratchet.check_set import main as check_set
from ratchet.check_world import check as check_world
from ratchet.cli import build_parser, main, prepare, run
from ratchet.conditions import CONDITIONS, normalize_condition
from ratchet.core import load_world
from ratchet import harness, memory_run, suite
from ratchet.release_io import read_json, write_json
try:
    from ratchet.web.server import State
except ImportError:
    State = None

ROOT = Path(__file__).resolve().parents[1]
WORLD = ROOT / "worlds/core/T1/T1-001"


class FakeModel:
    def __call__(self, _args, messages):
        last = messages[-1].get("content", "")
        if "Write a note" in str(last):
            return json.dumps({"note": "A" * 400}), {"fake": True}
        return json.dumps({"actions": ["wait"] * 5}), {"fake": True}


class ReleaseTests(unittest.TestCase):
    def context(self, manager):
        """Equivalent to enterContext, also available on Python 3.9 and 3.10."""
        value = manager.__enter__()
        self.addCleanup(manager.__exit__, None, None, None)
        return value

    def args(self, condition, out, *options):
        return build_parser().parse_args([
            "--world", str(WORLD), "--condition", condition, "--base-url", "offline",
            "--model", "fake/model", "--key-env", "RATCHET_OFFLINE_UNUSED_KEY", "--out", str(out), "--parallel", "1", *options])

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(dir=ROOT, prefix=".test-")
        self.addCleanup(self.temporary.cleanup)
        self.tmp = Path(self.temporary.name)
        self.context(contextlib.redirect_stdout(io.StringIO()))
        self.context(warnings.catch_warnings())
        warnings.simplefilter("ignore", ResourceWarning)
        # Any accidental call to the real transport fails immediately.
        self.context(patch("urllib.request.urlopen", side_effect=AssertionError("network forbidden")))

    def test_public_mapping_and_unknown_name(self):
        expected = {"solo": ("harness", "solo", "plain"), "oracle": ("harness", "oracle", "plain"),
                    "relay": ("harness", "chain", "plain"), "compaction": ("harness", "chain", "compact"),
                    "record": ("harness", "chain", "transcript"), "memory": ("memory", "memory_run", None)}
        self.assertEqual(set(CONDITIONS), set(expected))
        for name, values in expected.items():
            cfg = normalize_condition(name)
            self.assertEqual((cfg["runner"], cfg["internal"], cfg["note_style"]), values)
            cfg["internal"] = "modified"
            self.assertEqual(CONDITIONS[name]["internal"], values[1])
        with self.assertRaises(ValueError):
            normalize_condition("chain")

    def test_dispatch_passes_overrides_and_does_not_mutate_args(self):
        for condition in CONDITIONS:
            args = self.args(condition, self.tmp, "--lives", "2", "--runs", "4", "--chains", "2",
                             "--generations", "3", "--note-limit", "123", "--api", "responses",
                             "--reasoning-effort", "high", "--max-tokens", "777", "--timeout", "9")
            original = vars(args).copy()
            a, metadata = prepare(args)
            for name in ("lives", "runs", "chains", "generations", "note_limit", "api", "reasoning_effort", "max_tokens", "timeout"):
                self.assertEqual(getattr(a, name), getattr(args, name))
            self.assertEqual(a.condition, CONDITIONS[condition]["internal"])
            self.assertEqual(metadata["condition"], condition)
            module = memory_run if condition == "memory" else harness
            def capture(received):
                write_json(Path(received.resume) / "SUMMARY.json", {"milestones": []})
            with patch.object(module, "run", side_effect=capture) as runner:
                directory = run(args)
            received = runner.call_args.args[0]
            for name in ("world", "base_url", "model", "key_env", "api", "reasoning_effort", "note_limit",
                         "chains", "runs", "generations", "lives", "parallel", "max_tokens", "timeout", "view"):
                self.assertEqual(getattr(received, name), getattr(a, name))
            self.assertEqual(received.condition, a.condition)
            self.assertEqual(received.note_style, a.note_style)
            self.assertEqual(received.resume, str(directory))
            self.assertEqual(vars(args), original)

    def test_all_conditions_end_to_end_with_paper_defaults(self):
        with patch.object(harness, "call", side_effect=FakeModel()), patch.object(memory_run, "call", side_effect=FakeModel()):
            for condition in CONDITIONS:
                with self.subTest(condition=condition):
                    directory = run(self.args(condition, self.tmp))
                    summary = read_json(directory / "SUMMARY.json")
                    self.assertEqual(summary["condition"], condition)
                    self.assertEqual(summary["protocol"]["note_limit"], 300)
                    table = summary["milestones"]
                    if condition in ("solo", "oracle"):
                        self.assertEqual(len(table), 5)
                        self.assertEqual(len(list(directory.glob("life[0-9].json"))), 5)
                        life = read_json(directory / "life0.json")
                        self.assertEqual(life["note_in"], load_world(str(WORLD)).oracle_note if condition == "oracle" else "")
                    elif condition == "memory":
                        self.assertEqual([len(row) for row in table], [8] * 3)
                        record = read_json(directory / "run0.json")
                        self.assertEqual([x["instance"] for x in record["lives"]], list(range(8)))
                        self.assertIn("Life 2 begins", str(record["transcript"]))
                        self.assertNotIn('"note"', str(record["transcript"]))
                    else:
                        self.assertEqual([len(row) for row in table], [8] * 3)
                        first = read_json(directory / "chain0-gen0.json")
                        second = read_json(directory / "chain0-gen1.json")
                        self.assertEqual(second["note_in"], first["note_out"])
                        self.assertEqual(first["note_style"], CONDITIONS[condition]["note_style"])
                        self.assertEqual(read_json(directory / "chain1-gen0.json")["instance"], 5)
                        if condition == "record":
                            self.assertGreater(len(first["note_out"]), 300)
                            self.assertIn("=== LIFE 1", second["note_in"])
                        else:
                            self.assertEqual(len(first["note_out"]), 300)
                            self.assertTrue(first["note_truncated"])
                        if condition == "compaction":
                            self.assertIn(first["history_out"], second["transcript"][-2]["content"])

    def test_every_condition_on_second_theme(self):
        with patch.object(harness, "call", side_effect=FakeModel()), patch.object(memory_run, "call", side_effect=FakeModel()):
            for condition in CONDITIONS:
                args = self.args(condition, self.tmp, "--lives", "1", "--runs", "1", "--chains", "1", "--generations", "1")
                args.world = str(ROOT / "worlds/core/T2/T2-001")
                directory = run(args)
                self.assertEqual(read_json(directory / "SUMMARY.json")["world"], "T2-001")

    def test_interrupted_chain_restores_predecessor_note_and_compaction_history(self):
        for condition in ("relay", "compaction", "record"):
            args = self.args(condition, self.tmp, "--chains", "1", "--generations", "2")
            original = harness.play_life
            def interrupt(a, world, k, note, history=""):
                if k == 1:
                    raise RuntimeError("offline outage after first generation")
                return original(a, world, k, note, history)
            with patch.object(harness, "call", side_effect=FakeModel()), patch.object(harness, "play_life", side_effect=interrupt):
                directory = run(args)
            first = read_json(directory / "chain0-gen0.json")
            first_bytes = (directory / "chain0-gen0.json").read_bytes()
            args.resume = str(directory)
            with patch.object(harness, "call", side_effect=FakeModel()):
                run(args)
            second = read_json(directory / "chain0-gen1.json")
            self.assertEqual((directory / "chain0-gen0.json").read_bytes(), first_bytes)
            self.assertEqual(second["note_in"], first["note_out"])
            if condition == "compaction":
                self.assertIn(first["history_out"], second["transcript"][-2]["content"])

    def test_resume_completed_and_failed_units_in_every_condition(self):
        for condition in CONDITIONS:
            with self.subTest(condition=condition):
                args = self.args(condition, self.tmp, "--lives", "2", "--chains", "1", "--runs", "1", "--generations", "2")
                fake = FakeModel()
                count = 0
                def fail_once(a, messages):
                    nonlocal count
                    count += 1
                    if count == 1:
                        raise RuntimeError("offline simulated outage")
                    return fake(a, messages)
                with patch.object(harness, "call", side_effect=fail_once), patch.object(memory_run, "call", side_effect=fail_once):
                    directory = run(args)
                self.assertTrue(list(directory.glob("*-ERROR.json")))
                args.resume = str(directory)
                with patch.object(harness, "call", side_effect=fake), patch.object(memory_run, "call", side_effect=fake):
                    run(args)
                self.assertFalse(list(directory.glob("*-ERROR.json")))
                snapshots = {p.name: p.read_bytes() for p in directory.glob("*.json") if p.name != "SUMMARY.json"}
                label = "run0" if condition == "memory" else "chain0-gen0" if condition in ("relay", "compaction", "record") else "life0"
                (directory / f"{label}-ERROR.json").write_text('{"error": "stale offline failure"}', encoding="utf-8")
                with patch.object(harness, "call", side_effect=AssertionError("completed run must not call")), patch.object(memory_run, "call", side_effect=AssertionError("completed run must not call")):
                    run(args)
                self.assertFalse(list(directory.glob("*-ERROR.json")))
                self.assertEqual(snapshots, {p.name: p.read_bytes() for p in directory.glob("*.json") if p.name != "SUMMARY.json"})
                args.model = "different"
                with self.assertRaisesRegex(ValueError, "settings differ"):
                    run(args)

    def test_resume_chain_gap_and_wrong_directory_rejected(self):
        args = self.args("relay", self.tmp, "--chains", "1", "--generations", "2")
        with patch.object(harness, "call", side_effect=FakeModel()):
            directory = run(args)
        (directory / "chain0-gen0.json").unlink()
        args.resume = str(directory)
        with self.assertRaisesRegex(ValueError, "missing predecessor"):
            run(args)
        args.resume = str(self.tmp / "missing")
        with self.assertRaisesRegex(ValueError, "does not exist"):
            run(args)

    def test_new_runs_do_not_collide_and_use_public_names(self):
        args = self.args("relay", self.tmp, "--chains", "1", "--generations", "1")
        with patch.object(harness, "call", side_effect=FakeModel()):
            paths = [run(args), run(args)]
        self.assertNotEqual(*paths)
        self.assertTrue(all(p.parent == self.tmp / "T1-001" and "relay" in p.name and "fake_model" in p.name for p in paths))

    def test_dry_run_no_calls_or_writes(self):
        args = self.args("memory", self.tmp, "--dry-run")
        with patch.object(memory_run, "run", side_effect=AssertionError("dry run must not execute")):
            self.assertIsNone(run(args))
        self.assertEqual(list(self.tmp.iterdir()), [])

    def test_validation_rejects_invalid_counts_and_views(self):
        with contextlib.redirect_stderr(io.StringIO()):
            for option in ("--chains", "--runs", "--lives", "--generations", "--parallel", "--note-limit"):
                with self.assertRaises(SystemExit):
                    self.args("relay", self.tmp, option, "0")
        for condition, api in (("memory", "chat"), ("relay", "responses")):
            with self.assertRaisesRegex(ValueError, "image view"):
                prepare(self.args(condition, self.tmp, "--view", "image", "--api", api))

    def test_suite_isolated_outputs_and_resume(self):
        worlds = self.tmp / "worlds"
        for wid in ("T1-001", "T1-002"):
            shutil.copytree(ROOT / "worlds/core/T1" / wid, worlds / "core/T1" / wid)
        options = ["--worlds", str(worlds), "--conditions", "solo,relay,memory", "--base-url", "offline",
                   "--model", "fake", "--out", str(self.tmp / "runs"), "--lives", "1", "--chains", "1",
                   "--runs", "1", "--generations", "1", "--parallel", "1"]
        with patch.object(harness, "call", side_effect=FakeModel()), patch.object(memory_run, "call", side_effect=FakeModel()):
            self.assertEqual(suite.main(options), 0)
        directory = next((self.tmp / "runs").iterdir())
        self.assertEqual(len(list(directory.rglob("SUMMARY.json"))), 6)
        with patch.object(harness, "call", side_effect=AssertionError("resume must not call")), patch.object(memory_run, "call", side_effect=AssertionError("resume must not call")):
            self.assertEqual(suite.main(options + ["--resume", str(directory)]), 0)
        shutil.rmtree(directory / "T1-002/memory")
        with patch.object(memory_run, "call", side_effect=FakeModel()) as call:
            self.assertEqual(suite.main(options + ["--resume", str(directory)]), 0)
            self.assertGreater(call.call_count, 0)
        self.assertEqual(len(list(directory.rglob("SUMMARY.json"))), 6)

    def test_suite_rejects_empty_missing_unknown_duplicate_conditions(self):
        common = ["--base-url", "offline", "--model", "fake"]
        with contextlib.redirect_stderr(io.StringIO()):
            for options in (["--conditions", ""], ["--conditions", "relay,chain"],
                            ["--conditions", "solo,solo"], ["--worlds", str(self.tmp)]):
                with self.assertRaises(SystemExit) as error:
                    suite.main(common + options)
                self.assertEqual(error.exception.code, 2)

    def test_transport_failures_produce_nonzero_cli_status(self):
        with patch.object(harness, "call", side_effect=RuntimeError("offline outage")):
            self.assertEqual(main(["--world", str(WORLD), "--condition", "solo", "--base-url", "offline",
                                   "--model", "fake", "--out", str(self.tmp), "--lives", "1"]), 1)

    def test_reasoning_effort_and_responses_wire_body_without_network(self):
        class Reply:
            def __enter__(self): return self
            def __exit__(self, *args): pass
            def read(self):
                return json.dumps({"choices": [{"message": {"content": "ok"}}],
                                   "output": [{"type": "message", "content": [{"text": "ok"}]}]}).encode()
        for api in ("chat", "responses"):
            args = self.args("solo", self.tmp, "--api", api, "--reasoning-effort", "high")
            args.base_url = "https://example.invalid/v1"
            with patch("urllib.request.urlopen", return_value=Reply()) as transport:
                self.assertEqual(harness.call(args, [{"role": "system", "content": "system"}, {"role": "user", "content": "screen"}])[0], "ok")
            request = transport.call_args.args[0]
            body = json.loads(request.data)
            if api == "chat":
                self.assertEqual(body["reasoning_effort"], "high")
            else:
                self.assertEqual(body["reasoning"], {"effort": "high"})
                self.assertEqual(body["instructions"], "system")
            self.assertNotIn("service_tier", body)

    def test_renderer_startup_error_returns_without_hanging(self):
        with patch("ratchet.web.snap.Snapper", side_effect=RuntimeError("offline missing browser")):
            with self.assertRaisesRegex(RuntimeError, "missing browser"):
                harness.Renderer()

    def test_terminal_player_validates_instance_and_handles_eof(self):
        from ratchet.play import main as play
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            play([str(WORLD), "-1"])
        with patch("builtins.input", side_effect=EOFError):
            self.assertEqual(play([str(WORLD)]), 0)

    @unittest.skipIf(State is None, "local review server not shipped")
    def test_web_world_discovery_release_layout(self):
        state = State(ROOT / "worlds/core", self.tmp / "human", lambda: 0)
        self.assertEqual(len(state.worlds), 56)
        self.assertEqual(state.world("T2-005").id, "T2-005")

    def test_admission_checks_all_worlds(self):
        self.assertEqual(len(list((ROOT / "worlds/core").glob("*/*/world.json"))), 56)
        # The original checker rewrites ADMISSION.json. Keep released bytes immutable.
        copied = self.tmp / "admission-worlds"
        shutil.copytree(ROOT / "worlds", copied)
        for split in ("core", "derived"):
            for path in sorted((copied / split).glob("*/*/world.json")):
                with self.subTest(world=path.parent.name):
                    ok, details = check_world(str(path.parent))
                    self.assertTrue(ok, [k for k, v in details.items() if not v["pass"]])
            for theme in sorted((copied / split).iterdir()):
                self.assertTrue(check_set(str(theme)))

    def test_engines_deterministic_solver_trajectories_all_instances(self):
        for path in sorted((ROOT / "worlds").glob("*/*/*/world.json")):
            world = load_world(str(path.parent))
            for k in range(world.n_instances):
                with self.subTest(world=world.id, instance=k):
                    left, right = world.instance(k), world.instance(k)
                    self.assertEqual(left.observe(), right.observe())
                    for action in world.solve(k):
                        left.step(action); right.step(action)
                        self.assertEqual(left.observe(), right.observe())
                    self.assertTrue(left.won)
                    self.assertFalse(left.dead)

    def test_manifest_paths_hashes_parents_mechanisms_lengths(self):
        manifest = read_json(ROOT / "worlds/MANIFEST.json")
        self.assertEqual(manifest["world_count"], 89)
        self.assertEqual(manifest["split_counts"], {"core": 56, "derived": 33})
        ids = {item["id"] for item in manifest["worlds"]}
        self.assertEqual(len(ids), 89)
        for item in manifest["worlds"]:
            directory = ROOT / "worlds" / item["path"]
            self.assertEqual(set(item["files"]), {p.name for p in directory.iterdir() if p.is_file()})
            for name, digest in item["files"].items():
                self.assertEqual(hashlib.sha256((directory / name).read_bytes()).hexdigest(), digest)
            world = load_world(str(directory))
            lengths = [len(world.solve(k)) for k in range(world.n_instances)]
            self.assertEqual(item["optimal_length"], {"min": min(lengths), "max": max(lengths), "per_instance": lengths})
            self.assertEqual(item["mechanisms"], world.spec["mechanics"])
            self.assertEqual(item["life_length"], world.life)
            self.assertEqual(item["parent"], world.spec.get("parent"))
            if item["split"] == "derived":
                self.assertIn(item["parent"], ids)
                self.assertEqual(item["changes"], world.spec["distinct_from"])
                self.assertEqual(item["usage"], "analysis split, not for leaderboard")


if __name__ == "__main__":
    unittest.main()
