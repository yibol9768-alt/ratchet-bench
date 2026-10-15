"""Play a world interactively in the terminal."""
import argparse
from .core import load_world


def main(argv=None):
    parser = argparse.ArgumentParser(prog="ratchet-play", description=__doc__)
    parser.add_argument("world")
    parser.add_argument("instance", nargs="?", type=int, default=0)
    parser.add_argument("--note", action="store_true")
    args = parser.parse_args(argv)
    world = load_world(args.world)
    if not 0 <= args.instance < world.n_instances:
        parser.error("instance must be between 0 and the world's last instance")
    inst = world.instance(args.instance)
    print(f"{world.id}: {world.life} moves in this life.  {world.actions_help}")
    if args.note:
        print("Note from the previous player:", world.oracle_note)
    print()
    print(inst.observe())
    try:
        while not inst.done:
            inst.step(input("> "))
            print(inst.observe())
    except (EOFError, KeyboardInterrupt):
        print("\nPlay ended.")
        return 0
    end = "all marks lit" if inst.won else "everything stopped" if inst.dead else "out of moves"
    print(f"\nLife over: {end} | reached mark {inst.best}/5 in {inst.moves_used} moves")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
