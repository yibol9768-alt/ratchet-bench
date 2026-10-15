"""Public entry point and validated adapter for the paper protocols."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import tempfile

from .conditions import CONDITIONS, normalize_condition
from .core import load_world
from .release_io import read_json, write_json


def positive_int(value):
    value = int(value)
    if value < 1:
        raise argparse.ArgumentTypeError("must be a positive integer")
    return value


def add_run_arguments(parser):
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--key-env", default="OPENAI_API_KEY")
    parser.add_argument("--api", choices=["chat", "responses"], default="chat")
    parser.add_argument("--reasoning-effort", choices=["low", "medium", "high"])
    parser.add_argument("--note-limit", type=positive_int, default=300)
    parser.add_argument("--chains", type=positive_int, default=3, help="Chains per relay condition (default: 3)")
    parser.add_argument("--runs", type=positive_int, default=3, help="Memory runs (default: 3)")
    parser.add_argument("--generations", type=positive_int, default=8, help="Generations per relay chain (default: 8)")
    parser.add_argument("--lives", type=positive_int, help="Solo/Oracle lives (default: 5), or lives per Memory run (default: 8)")
    parser.add_argument("--parallel", type=positive_int, default=4)
    parser.add_argument("--resume", help="Existing run directory (suite directory for ratchet-suite)")
    parser.add_argument("--out", default="runs", help="Parent directory for new runs")
    parser.add_argument("--max-tokens", type=positive_int, default=200000)
    parser.add_argument("--timeout", type=positive_int, default=7200)
    parser.add_argument("--view", choices=["text", "image"], default="text")
    parser.add_argument("--dry-run", action="store_true", help="Print the execution plan without calls or writes")


def build_parser():
    parser = argparse.ArgumentParser(prog="ratchet-run", description=__doc__)
    parser.add_argument("--world", required=True)
    parser.add_argument("--condition", choices=tuple(CONDITIONS), required=True)
    add_run_arguments(parser)
    return parser


def prepare(args):
    """Resolve defaults without mutating the caller's arguments."""
    cfg = normalize_condition(args.condition)
    a = argparse.Namespace(**vars(args))
    for name in ("chains", "runs", "generations", "parallel", "note_limit", "max_tokens", "timeout"):
        if getattr(a, name) < 1:
            raise ValueError(f"--{name.replace('_', '-')} must be positive")
    if a.lives is not None and a.lives < 1:
        raise ValueError("--lives must be positive")
    if a.view == "image" and (args.condition == "memory" or a.api != "chat"):
        raise ValueError("image view requires the chat API and a condition other than memory")
    a.lives = a.lives if a.lives is not None else (8 if args.condition == "memory" else 5)
    a.public_condition = args.condition
    a.condition = cfg["internal"]
    a.note_style = cfg["note_style"]
    world = load_world(str(Path(a.world).resolve()))
    files = {name: hashlib.sha256((Path(a.world) / name).read_bytes()).hexdigest()
             for name in ("world.json", "facts.json", "oracle_note.txt")}
    metadata = {"format_version": 1, "world": world.id, "world_files": files,
                "model": a.model, "condition": args.condition, "api": a.api,
                "reasoning_effort": a.reasoning_effort, "view": a.view,
                "max_tokens": a.max_tokens, "note_limit": a.note_limit,
                "note_style": a.note_style}
    if a.condition == "chain":
        metadata.update(chains=a.chains, generations=a.generations)
    elif args.condition == "memory":
        metadata.update(runs=a.runs, lives=a.lives)
    else:
        metadata.update(lives=a.lives)
    return a, metadata


def validate_resume(directory, metadata):
    directory = Path(directory)
    if not directory.is_dir():
        raise ValueError(f"resume directory does not exist: {directory}")
    if not (directory / "RUN.json").is_file():
        raise ValueError(f"resume directory has no release RUN.json: {directory}")
    if read_json(directory / "RUN.json") != metadata:
        raise ValueError(f"resume settings differ from RUN.json: {directory}")
    # A successor cannot be reused after a missing predecessor: its input would change.
    if metadata["condition"] in ("relay", "compaction", "record"):
        for chain in range(metadata["chains"]):
            gap = False
            for gen in range(metadata["generations"]):
                path = directory / f"chain{chain}-gen{gen}.json"
                if path.exists():
                    if gap:
                        raise ValueError(f"resume chain has a missing predecessor: {path}")
                    read_json(path)
                else:
                    gap = True
    else:
        pattern = "run[0-9]*.json" if metadata["condition"] == "memory" else "life[0-9]*.json"
        for path in directory.glob(pattern):
            if "-ERROR" not in path.name:
                read_json(path)


def completed(directory):
    return not any(Path(directory).glob("*-ERROR.json"))


def run(args, output_dir=None):
    a, metadata = prepare(args)
    directory = Path(args.resume).resolve() if args.resume else (Path(output_dir).resolve() if output_dir else None)
    if args.resume:
        validate_resume(directory, metadata)
    if getattr(args, "dry_run", False):
        plan = dict(metadata, runner=CONDITIONS[args.condition]["runner"],
                    internal_condition=a.condition, parallel=a.parallel,
                    output=str(directory) if directory else str(Path(args.out) / metadata["world"] / "<new-run>"))
        print(json.dumps(plan, indent=2))
        return None
    if directory is None:
        parent = Path(a.out).resolve() / metadata["world"]
        parent.mkdir(parents=True, exist_ok=True)
        model = re.sub(r"[^A-Za-z0-9._-]", "_", a.model)
        directory = Path(tempfile.mkdtemp(prefix=f"{model}-{args.condition}-", dir=parent))
    else:
        directory.mkdir(parents=True, exist_ok=bool(args.resume))
    if not args.resume:
        write_json(directory / "RUN.json", metadata)
    # The internal runners already support resuming individual units in this directory.
    a.resume = str(directory)
    if args.condition == "memory":
        from . import memory_run
        memory_run.run(a)
    else:
        from . import harness
        harness.run(a)
    summary = read_json(directory / "SUMMARY.json")
    summary.update(condition=args.condition, internal_condition=a.condition, protocol=metadata)
    write_json(directory / "SUMMARY.json", summary)
    print(f"Output: {directory}")
    return directory


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        directory = run(args)
    except (ValueError, OSError, RuntimeError) as exc:
        parser.error(str(exc))
    return 0 if directory is None or completed(directory) else 1


if __name__ == "__main__":
    raise SystemExit(main())
