"""Batch entry point following the paper's default protocol counts."""
import argparse
from pathlib import Path
from .cli import run
from .conditions import CONDITIONS

def main(argv=None):
    p = argparse.ArgumentParser(prog="ratchet-suite")
    p.add_argument("--split", choices=["core", "derived"], default="core"); p.add_argument("--conditions", default=",".join(CONDITIONS)); p.add_argument("--worlds", default="worlds")
    p.add_argument("--base-url", required=True); p.add_argument("--model", required=True); p.add_argument("--key-env", default="OPENAI_API_KEY")
    p.add_argument("--api", choices=["chat", "responses"], default="chat"); p.add_argument("--reasoning-effort", choices=["low", "medium", "high"])
    p.add_argument("--note-limit", type=int, default=300); p.add_argument("--chains", type=int, default=3); p.add_argument("--runs", type=int, default=3); p.add_argument("--generations", type=int, default=8); p.add_argument("--lives", type=int)
    p.add_argument("--parallel", type=int, default=4); p.add_argument("--resume"); p.add_argument("--out", default="runs"); p.add_argument("--max-tokens", type=int, default=200000); p.add_argument("--timeout", type=int, default=7200); p.add_argument("--view", choices=["text", "image"], default="text")
    a = p.parse_args(argv); root = Path(a.worlds) / a.split
    worlds = sorted(p.parent for p in root.glob("*/*/world.json")); selected = [x.strip() for x in a.conditions.split(",") if x.strip()]
    unknown = set(selected) - set(CONDITIONS)
    if unknown: p.error("unknown condition(s): " + ", ".join(sorted(unknown)))
    for world in worlds:
        for condition in selected:
            run(argparse.Namespace(**vars(a), world=str(world), condition=condition))
