"""Batch entry point following the paper's default protocol counts."""
import argparse
from pathlib import Path
import tempfile

from .cli import add_run_arguments, completed, prepare, run, validate_resume
from .conditions import CONDITIONS
from .release_io import read_json, write_json


def build_parser():
    parser = argparse.ArgumentParser(prog="ratchet-suite", description=__doc__)
    parser.add_argument("--split", choices=["core", "derived"], default="core")
    parser.add_argument("--conditions", default=",".join(CONDITIONS))
    parser.add_argument("--worlds", default="worlds")
    add_run_arguments(parser)
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    selected = [x.strip() for x in args.conditions.split(",")]
    if not selected or any(x not in CONDITIONS for x in selected):
        parser.error("--conditions must be a nonempty comma-separated list of public conditions")
    if len(set(selected)) != len(selected):
        parser.error("--conditions contains duplicates")
    worlds = sorted((Path(args.worlds) / args.split).glob("*/*/world.json"))
    if not worlds:
        parser.error(f"no worlds found in {Path(args.worlds) / args.split}")
    jobs, protocols = [], []
    try:
        for path in worlds:
            for condition in selected:
                job = argparse.Namespace(**vars(args), world=str(path.parent), condition=condition)
                _, protocol = prepare(job)
                jobs.append(job)
                protocols.append(protocol)
        metadata = {"format_version": 1, "split": args.split, "jobs": protocols}
        directory = Path(args.resume).resolve() if args.resume else None
        if directory is not None:
            if not directory.is_dir() or not (directory / "SUITE.json").is_file():
                raise ValueError("--resume must point to a release suite directory containing SUITE.json")
            if read_json(directory / "SUITE.json") != metadata:
                raise ValueError("resume settings differ from SUITE.json")
            for job, protocol in zip(jobs, protocols):
                target = directory / protocol["world"] / job.condition
                if target.exists():
                    validate_resume(target, protocol)
        if not args.dry_run and directory is None:
            parent = Path(args.out).resolve()
            parent.mkdir(parents=True, exist_ok=True)
            directory = Path(tempfile.mkdtemp(prefix=f"suite-{args.split}-", dir=parent))
            write_json(directory / "SUITE.json", metadata)
        failed = False
        for job, protocol in zip(jobs, protocols):
            target = directory / protocol["world"] / job.condition if directory else None
            job.resume = str(target) if target is not None and target.exists() else None
            result = run(job, output_dir=target)
            if result is not None and not completed(result):
                failed = True
    except (ValueError, OSError, RuntimeError) as exc:
        parser.error(str(exc))
    if directory is not None:
        print(f"Suite output: {directory}")
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
