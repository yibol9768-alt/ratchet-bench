"""WAVE3 v0.2 model-free admission. Policy interface: docs/engines/LABELS.md."""
from pathlib import Path
import random
import statistics
import sys

from ratchet.core import load_world

SINGLE_LIFE_SAMPLES = 5000


def replay(world, k, policy, *, learner=False):
    instance = world.instance(k)
    transcript = []
    if learner:
        policy.start_life(instance.observe())
    stopped = False
    while not instance.done:
        before = instance.observe()
        action = None if stopped else policy.action(before)
        if action is None:
            stopped = True
            action = "wait"
        if not isinstance(action, str):
            raise TypeError("Policy action must be text or None")
        instance.step(action)
        after = instance.observe()
        transcript.append((before, action, after))
        if learner:
            policy.observe_transition(before, action, after)
    if learner:
        policy.end_life(instance.observe())
    return instance, transcript


def actions_replay(world, k, actions):
    instance = world.instance(k)
    transcript = []
    for action in actions:
        if instance.done:
            break
        before = instance.observe()
        instance.step(action)
        transcript.append((before, action, instance.observe()))
    return instance, transcript


def partial_notes(note, facts):
    seen, result = set(), []
    for fact in facts:
        if not fact.get("required"):
            continue
        sentence = fact.get("note_sentence")
        if (not isinstance(sentence, str) or not sentence.endswith(".") or note.count(sentence) != 1
                or sentence in seen):
            raise ValueError(f"{fact['id']}: note_sentence must identify one unique complete sentence")
        seen.add(sentence)
        result.append((fact, note.replace(sentence, "", 1).strip()))
    if not result:
        raise ValueError("No required rules")
    return result


def learning_statistics(world):
    wins = []
    for offset in range(16):
        learner = world.engine.ideal_learner(world.actions_help)
        first = 17
        for life in range(16):
            instance, _ = replay(world, (offset + life) % 16, learner, learner=True)
            if instance.won:
                first = life + 1
                break
        wins.append(first)
    return {"first_wins": wins, "median": statistics.median(wins), "first_life_wins": wins.count(1)}


def check(path, *, samples=SINGLE_LIFE_SAMPLES):
    w = load_world(path)
    results = {}

    def put(name, ok, detail, **data):
        results[name] = {"pass": bool(ok), "detail": detail, **data}

    try:
        spread, procedural = w.spec.get("spread"), w.spec.get("procedural")
        if type(spread) is not int or spread not in (0, 1) or type(procedural) is not int or procedural not in (0, 1):
            raise ValueError("spread and procedural must be integer 0 or 1")
        if w.spec.get("tier") not in ("standard", "hard"):
            raise ValueError("tier must be standard or hard")
        kind = w.spec.get("spread_kind")
        if spread and kind not in ("eliminate", "death_gated", "induce"):
            raise ValueError("Unknown spread_kind")
        if w.n_instances != 16 or len(set(w.seeds)) != 16:
            raise ValueError("L1 v0.2 requires exactly 16 distinct seeds")
        learner_factory, follower_factory = w.engine.ideal_learner, w.engine.note_follower
        deletions = partial_notes(w.oracle_note, w.facts)
        if procedural and len(deletions) != 5:
            raise ValueError("L3 v0.2 defines five chain rules; other rule/module mappings require clarification")
        required_ids = [f["id"] for f, _ in deletions]
        chain_rules = [(f["id"], f.get("chain_index")) for f, _ in deletions]
        if procedural and sorted(k for _, k in chain_rules if type(k) is int) != list(range(1, len(deletions) + 1)):
            raise ValueError("Every procedural rule needs a unique consecutive chain_index")

        stats = learning_statistics(w)
        standard = w.spec["tier"] == "standard"
        median_ok = 4 <= stats["median"] <= 6 if standard else stats["median"] >= 6
        put("L1_min_lives", max(stats["first_wins"]) <= 16 and median_ok and stats["first_life_wins"] <= 2,
            f"first wins {stats['first_wins']}; median {stats['median']:g}; first-life wins {stats['first_life_wins']}/16; "
            + ("required median 4-6" if standard else "required median >=6"), **stats)

        if w.spec.get("quad"):
            peers = []
            for candidate in sorted(Path(path).parent.glob("*/world.json")):
                peer = load_world(candidate.parent)
                if peer.spec.get("quad") == w.spec["quad"]:
                    peers.append(peer)
            cells = {(peer.spec.get("spread"), peer.spec.get("procedural")) for peer in peers}
            medians = {peer.id: stats["median"] if peer.id == w.id else learning_statistics(peer)["median"] for peer in peers}
            matched = len(peers) == 4 and cells == {(0, 0), (1, 0), (0, 1), (1, 1)}
            matched &= bool(medians) and max(medians.values()) - min(medians.values()) <= 1
            matched &= all(4 <= value <= 6 for value in medians.values())
            put("L1_quad_match", matched, f"quad medians {medians}; required full 2x2 and range <=1", medians=medians)
        else:
            put("L1_quad_match", True, "not applicable: no quad")

        initial = [w.instance(k).observe() for k in range(16)]
        full_progress, full_traces, full_wins = [], [], 0
        for k in range(16):
            inst, trace = replay(w, k, follower_factory(w.oracle_note, w.actions_help))
            full_progress.append(inst.best)
            full_traces.append(trace)
            full_wins += inst.won
        put("full_note", full_wins == 16, f"{full_wins}/16 wins", progress=full_progress)

        assessor = learner_factory(w.actions_help)
        if spread:
            if samples < SINGLE_LIFE_SAMPLES:
                raise ValueError("L2 requires at least 5000 sampled lives")
            priors = [assessor.critical_hypotheses(observation) for observation in initial]
            if not priors[0] or any(prior != priors[0] for prior in priors):
                raise ValueError("Inconsistent critical hypothesis family")
            count = len(priors[0])
            max_tests = max_excluded = max_points = 0
            minimum = count
            coherent = True
            cap_ok = True
            witness = None

            def assess(trace, source):
                nonlocal max_tests, max_excluded, max_points, minimum, cap_ok, coherent, witness
                last_remaining = count
                for end in range(len(trace) + 1):
                    information = assessor.information(tuple(trace[:end]))
                    remaining = information["candidates"]
                    tested, excluded, points = (information[key] for key in ("tested", "excluded", "data_points"))
                    if any(type(value) is not int or value < 0 for value in (tested, excluded, points)):
                        raise ValueError("Information counts must be nonnegative integers")
                    coherent &= bool(remaining) and set(remaining) <= set(priors[0])
                    last_remaining = len(remaining)
                    if kind == "eliminate" and tested <= 1:
                        coherent &= ((tested == 0 and excluded == 0 and last_remaining == count)
                                     or (tested == 1 and excluded == 1 and last_remaining == count - 1)
                                     or (tested == 1 and excluded == 0 and last_remaining == 1))
                    minimum = min(minimum, last_remaining)
                    max_tests, max_excluded, max_points = max(max_tests, tested), max(max_excluded, excluded), max(max_points, points)
                    bad = ((tested > 1 or excluded > 1 or excluded > tested) if kind == "eliminate"
                           else points > 1 if kind == "death_gated" else last_remaining < 3)
                    cap_ok &= not bad
                    if bad and witness is None:
                        witness = {"source": source, "actions": [a for _, a, _ in trace[:end]], "information": {
                            "remaining": last_remaining, "tested": tested, "excluded": excluded, "data_points": points}}
                return last_remaining == 1

            for k, trace in enumerate(full_traces):
                assess(trace, f"full note instance {k}")
            rng = random.Random(503)
            raw_hits = probe_hits = 0
            for i in range(samples):
                inst = w.instance(i % 16)
                trace = []
                while not inst.done:
                    before = inst.observe()
                    action = rng.choice(inst.legal_actions())
                    inst.step(action)
                    trace.append((before, action, inst.observe()))
                raw_hits += assess(trace, f"uniform random {i}")
            probes = samples if callable(getattr(assessor, "probe_policy", None)) else 0
            for i in range(probes):
                policy = assessor.probe_policy(initial[i % 16], i)
                inst, trace = replay(w, i % 16, policy)
                probe_hits += assess(trace, f"blind probe {i}")
            fraction = (raw_hits + probe_hits) / (samples + probes)
            ok = coherent and cap_ok
            if kind == "eliminate":
                ok &= count >= 8 and raw_hits / samples <= 1.5 / count and fraction <= 1.5 / count
                if probes:
                    ok &= probe_hits / probes <= 1.5 / count
                detail = (f"K={count}; singleton raw {raw_hits}/{samples}, blind probes {probe_hits}/{probes}; "
                          f"sample share {fraction:.5f} <= {1.5/count:.5f}; max tests {max_tests}, max exclusions {max_excluded}")
            elif kind == "death_gated":
                detail = f"max data points {max_points} <=1; {samples + probes} sampled lives"
            else:
                detail = f"minimum compatible mappings {minimum} >=3; {samples + probes} sampled lives"
            put("L2_single_life", ok, detail + "; 16 full-note traces included in caps; structural proof required",
                K=count, minimum=minimum, max_tests=max_tests, max_excluded=max_excluded, max_points=max_points,
                raw_hits=raw_hits, raw_samples=samples, probe_hits=probe_hits, probe_samples=probes,
                singleton_share=fraction, witness=witness)
            put("L2b_single_life_ok", True, "not applicable to spread=1")
        else:
            put("L2_single_life", True, "not applicable to spread=0")
            certificates = assessor.single_life_witnesses(tuple(initial), tuple(required_ids))
            by_rule = {}
            for certificate in certificates:
                fid = certificate["rule_id"]
                if fid not in required_ids or fid in by_rule:
                    raise ValueError("L2b must provide one witness per required rule")
                k, actions = certificate["instance"], certificate["actions"]
                if type(k) is not int or not 0 <= k < 16 or not actions or any(not isinstance(a, str) for a in actions):
                    raise ValueError("Invalid L2b instance/actions")
                inst, trace = actions_replay(w, k, actions)
                hypotheses = assessor.rule_hypotheses(fid, tuple(trace))
                passed = len(actions) <= 0.6 * w.life and len(trace) == len(actions) and len(hypotheses) == 1
                by_rule[fid] = {"pass": bool(passed), "instance": k, "moves": len(actions),
                                "remaining": len(hypotheses), "actions": actions}
            ok = set(by_rule) == set(required_ids) and all(item["pass"] for item in by_rule.values())
            put("L2b_single_life_ok", ok, ", ".join(f"{fid}: {item['moves']} moves, {item['remaining']} hypotheses" for fid, item in by_rule.items())
                + f"; maximum {0.6*w.life:g} moves", rules=by_rule)

        partial = {}
        for fact, note in deletions:
            progresses = [replay(w, k, follower_factory(note, w.actions_help))[0].best for k in range(16)]
            mean = statistics.mean(progresses)
            bound = fact["chain_index"] - 1 if procedural else 3.5
            passed = mean <= bound if procedural else mean >= bound
            partial[fact["id"]] = {"mean": mean, "progress": progresses, "bound": bound, "pass": bool(passed)}
        put("L3_partial_note", all(item["pass"] for item in partial.values()),
            ", ".join(f"{fid}={item['mean']:g}" for fid, item in partial.items())
            + ("; every chain rule k must be <=k-1" if procedural else "; every deletion must be >=3.5")
            + "; uncovered situations wait to the end", rules=partial)

        if procedural:
            certificates = assessor.dependency_witnesses(tuple(initial), tuple(full_traces), tuple(chain_rules))
            dependencies = {}
            for certificate in certificates:
                fid, cases = certificate["rule_id"], certificate["cases"]
                if fid in dependencies or fid not in dict(chain_rules) or len(cases) != 2:
                    raise ValueError("Invalid dependency certificate")
                k = dict(chain_rules)[fid]
                if k <= 1:
                    raise ValueError("L4 needs downstream rules")
                states, own, swapped = [], [], []
                valid = True
                for case in cases:
                    idx, prefix, suffix = case["instance"], case["prefix"], case["actions"]
                    if type(idx) is not int or not 0 <= idx < 16 or not prefix or not suffix:
                        raise ValueError("Invalid L4 case")
                    before, trace = actions_replay(w, idx, prefix)
                    states.append(assessor.dependency_state(before.observe(), fid))
                    valid &= len(trace) == len(prefix) and not before.done and before.best == k - 1
                    after, _ = actions_replay(w, idx, prefix + suffix)
                    own.append(after.best)
                    valid &= after.best >= k and not after.dead
                for i, case in enumerate(cases):
                    inst, _ = actions_replay(w, case["instance"], case["prefix"] + cases[1-i]["actions"])
                    swapped.append(inst.best)
                    valid &= inst.best < k
                valid &= (cases[0]["instance"] != cases[1]["instance"] and states[0]["context"] == states[1]["context"]
                          and states[0]["upstream"] != states[1]["upstream"]
                          and states[0]["target"] != states[1]["target"] and cases[0]["actions"] != cases[1]["actions"])
                dependencies[fid] = {"pass": bool(valid), "states": states, "own_progress": own,
                                     "swapped_progress": swapped, "cases": cases}
            passed = sum(item["pass"] for item in dependencies.values()) >= 2
            put("L4_dependency", passed, ", ".join(f"{fid}: own {item['own_progress']}, swapped {item['swapped_progress']}, "
                + ("PASS" if item['pass'] else "FAIL") for fid, item in dependencies.items())
                + "; at least two rules need matched-context value dependencies", rules=dependencies)
        else:
            put("L4_dependency", True, "not applicable to procedural=0")
    except Exception as exc:
        put("interface", False, f"{type(exc).__name__}: {exc}")
    return bool(results) and all(item["pass"] for item in results.values()), results


def main(path):
    try:
        ok, results = check(path)
    except Exception as exc:
        ok, results = False, {"load": {"pass": False, "detail": str(exc)}}
    for name, result in results.items():
        print(("PASS " if result["pass"] else "FAIL ") + name + ": " + result["detail"])
    print("LABEL PASS" if ok else "LABEL FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
