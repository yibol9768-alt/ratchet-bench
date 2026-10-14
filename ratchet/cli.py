"""Command line entry point for one world and one public condition."""
import argparse
from .conditions import CONDITIONS, normalize_condition

def build_parser():
    p = argparse.ArgumentParser(prog="ratchet-run", description="Run one RATCHET world.")
    p.add_argument("--world", required=True); p.add_argument("--condition", choices=tuple(CONDITIONS), required=True)
    p.add_argument("--base-url", required=True); p.add_argument("--model", required=True); p.add_argument("--key-env", default="OPENAI_API_KEY")
    p.add_argument("--api", choices=["chat", "responses"], default="chat"); p.add_argument("--reasoning-effort", choices=["low", "medium", "high"])
    p.add_argument("--note-limit", type=int, default=300); p.add_argument("--chains", type=int, default=3); p.add_argument("--runs", type=int, default=3)
    p.add_argument("--generations", type=int, default=8); p.add_argument("--lives", type=int); p.add_argument("--parallel", type=int, default=4)
    p.add_argument("--resume"); p.add_argument("--out", default="runs"); p.add_argument("--max-tokens", type=int, default=200000); p.add_argument("--timeout", type=int, default=7200)
    p.add_argument("--view", choices=["text", "image"], default="text")
    return p

def run(args):
    cfg = normalize_condition(args.condition)
    if cfg["runner"] == "memory":
        from . import memory_run
        a = argparse.Namespace(**vars(args)); a.lives = args.lives if args.lives is not None else 8; a.view = "text"
        return memory_run.run(a)
    from . import harness
    a = argparse.Namespace(**vars(args)); a.condition = cfg["internal"]; a.note_style = cfg["note_style"]
    a.lives = args.lives if args.lives is not None else 5
    return harness.run(a)

def main(argv=None):
    return run(build_parser().parse_args(argv))
