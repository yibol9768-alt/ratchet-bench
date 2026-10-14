"""Interactive human player."""
import argparse
from .core import load_world

def main(argv=None):
    p = argparse.ArgumentParser(prog="ratchet-play"); p.add_argument("world"); p.add_argument("instance", nargs="?", type=int, default=0); p.add_argument("--note", action="store_true")
    a = p.parse_args(argv); world = load_world(a.world); inst = world.instance(a.instance)
    print(f"{world.id}: {world.life} moves in this life.  {world.actions_help}")
    if a.note: print("Note from the previous player:", world.oracle_note)
    print(); print(inst.observe())
    while not inst.done:
        inst.step(input("> ")); print(inst.observe())
    print("\nLife over:", "all marks lit" if inst.won else "everything stopped" if inst.dead else "out of moves", f"| reached mark {inst.best}/5 in {inst.moves_used} moves")

if __name__ == "__main__": main()
