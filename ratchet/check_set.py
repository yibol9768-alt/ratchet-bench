"""Checks across all worlds of one theme: pairwise mechanic overlap and distinct name tables.

    python3 -m ratchet.check_set worlds/T2
"""
import glob
import json
import os
import sys

MAX_OVERLAP = 0.6


def main(theme_dir):
    worlds = [json.load(open(p, encoding="utf-8")) for p in sorted(glob.glob(os.path.join(theme_dir, "*", "world.json")))]
    bad = []
    for i, a in enumerate(worlds):
        for b in worlds[i + 1:]:
            ma, mb = set(a["mechanics"]), set(b["mechanics"])
            overlap = len(ma & mb) / min(len(ma), len(mb))
            if not ((a.get("quad") and a["quad"] == b.get("quad")) or
                    a.get("parent") == b["id"] or b.get("parent") == a["id"] or
                    (a.get("parent") and a["parent"] == b.get("parent"))):
                if overlap > MAX_OVERLAP:
                    bad.append(f"{a['id']} / {b['id']}: mechanics overlap {overlap:.0%}")
                if ma == mb:
                    bad.append(f"{a['id']} / {b['id']}: identical mechanic lists")
            if json.dumps(a.get("skin"), sort_keys=True) == json.dumps(b.get("skin"), sort_keys=True):
                bad.append(f"{a['id']} / {b['id']}: identical name tables")
    used = sorted({m for w in worlds for m in w["mechanics"]})
    print(f"{len(worlds)} worlds, {len(used)} distinct mechanics in use")
    for line in bad:
        print("FAIL " + line)
    print("SET PASS" if not bad else "SET NOT ADMITTED")
    return not bad


if __name__ == "__main__":
    sys.exit(0 if main(sys.argv[1]) else 1)
