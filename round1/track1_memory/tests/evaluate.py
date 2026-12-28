"""Compute every number in the write-up.

    cd round1/track1_memory && python tests/evaluate.py

Prints the tables and writes tests/results.json.
"""
import json
import math
import random
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA, KIT = HERE.parent, HERE.parents[2]
sys.path[:0] = [str(HERE), str(DATA / "starter"), str(KIT)]
from curio_env import CurioEnv  # noqa: E402
from memory import MOVE, Memory, mission_terms, object_labels  # noqa: E402
from scenarios import OWN, SUPPLIED, UNSEEN  # noqa: E402

VERSIONS = {
    "full": {},
    "no threshold": {"threshold": 0, "strict": False},
    "not strict": {"strict": False},
    "all objects equal": {"rare_objects_count_more": False},
    "doors not linked": {"link_doors": False},
    "no positions": {"use_position": False},
    "fixed ageing": {"ageing": "fixed"},
    "no ageing": {"ageing": None},
}
GROUPS = {"supplied": SUPPLIED, "own": OWN, "unseen": UNSEEN}
RUNS, STEPS, CHANGE_CHANCE = 100, 40, 0.1
HOUSES = {"calm": 0.02, "normal": 0.1, "restless": 0.3}  # chance per step that a door changes
IN_SIMULATOR = ("full", "doors not linked", "no positions", "fixed ageing", "no ageing")  # the others only change retrieval


def memory(**options):
    return Memory(DATA / "prior_experiences.json", **options)


def bm25(mem, situation, k=3, k1=1.5, b=0.75):
    """The usual keyword ranker, for comparison. Keeps anything that shares a word."""
    def words(s):
        return [s.get("location_type") or ""] + sorted(object_labels(s)) + sorted(mission_terms(s.get("mission")))
    docs = [words(exp["situation"]) for exp in mem.prior]
    average = sum(map(len, docs)) / len(docs)
    scored = []
    for exp, doc in zip(mem.prior, docs):
        score = 0
        for word in set(words(situation)) & set(doc):
            n = sum(word in d for d in docs)
            tf = doc.count(word)
            score += math.log(1 + (len(docs) - n + 0.5) / (n + 0.5)) * tf * (k1 + 1) \
                / (tf + k1 * (1 - b + b * len(doc) / average))
        if score:
            scored.append((exp, round(score, 3)))
    return sorted(scored, key=lambda pair: -pair[1])[:k]


def retrieval(cases, options, method=Memory.retrieve):
    """precision: share of returned examples that are relevant.
    recall: share of relevant examples returned, out of the 3 that fit.
    nothing: how often it correctly returned nothing."""
    mem = memory(**options)
    returned = hits = possible = silent = should_be_silent = 0
    misses = []
    for case in cases:
        got = [exp["id"] for exp, _ in method(mem, case["situation"], k=3)]
        good = set(got) & set(case["relevant"])
        returned, hits = returned + len(got), hits + len(good)
        possible += min(3, len(case["relevant"]))
        if not case["relevant"]:
            should_be_silent += 1
            silent += not got
        if set(got) - set(case["relevant"]) or len(good) < min(3, len(case["relevant"])):
            misses.append({"id": case["id"], "got": got, "relevant": case["relevant"]})
    return {"precision": f"{hits}/{returned}", "recall": f"{hits}/{possible}",
            "nothing": f"{silent}/{should_be_silent}", "misses": misses}


def scenarios(group, options):
    failed = []
    for name, run in group.items():
        got, right = run(lambda: memory(**options))
        if got != right:
            failed.append({"id": name, "got": got, "right": right})
    return {"passed": f"{len(group) - len(failed)}/{len(group)}", "failed": failed}


def simulator(options, change_chance=CHANGE_CHANCE, first_seed=0):
    """Random walks in the practice house while doors lock and unlock at random.

    After every step, each door of the current room is compared with the real one.
    known: how often memory has a belief. right: how often that belief is true.
    error: mean squared gap between confidence and the truth (Brier score, lower is better).
    Only this script looks at the real doors. The memory only gets events."""
    asked = known = right = error = 0
    with tempfile.TemporaryDirectory() as folder:
        for seed in range(first_seed, first_seed + RUNS):
            rng = random.Random(seed)
            env, mem = CurioEnv(KIT / "layouts" / "practice.json", run_dir=folder, seed=seed), memory(**options)
            obs = env.reset()
            for _ in range(STEPS):
                room, pose = obs["location_id"], obs["pose"]
                action = {"action": MOVE, "direction": rng.choice(obs["exits"])["direction"]}
                obs = env.step(action)
                mem.add_event({"step": obs["step"], "location_id": room, "pose": pose, "action": action,
                               "outcome": obs["last_outcome"], "arrived_at": obs["location_id"]})
                if rng.random() < change_chance:
                    a = rng.choice(sorted(env.exits))
                    door = env.exits[a][rng.choice(sorted(env.exits[a]))]
                    door["blocked"] = not door["blocked"]
                    for back in env.exits[door["to"]].values():
                        if back["to"] == a:
                            back["blocked"] = door["blocked"]
                for direction, door in env.exits[obs["location_id"]].items():
                    belief = mem.door_now(obs["location_id"], direction)
                    asked += 1
                    if belief:
                        known += 1
                        true = belief.about["state"] == ("locked" if door["blocked"] else "open")
                        right += true
                        error += (belief.confidence - true) ** 2
            env.close()
    return {"known": f"{known}/{asked}", "right": f"{right}/{known}",
            "known_percent": round(100 * known / asked, 1), "right_percent": round(100 * right / known, 1),
            "error": round(error / known, 4)}


def main():
    cases = json.loads((HERE / "retrieval_cases.json").read_text())
    given = {q["id"]: q["situation"] for q in json.loads((DATA / "test_situations.json").read_text())}
    for case in cases["supplied"]:
        case["situation"] = given[case["id"]]
    results = {}
    for version, options in VERSIONS.items():
        results[version] = {
            "retrieval": {group: retrieval(cases[group], options) for group in GROUPS},
            "scenarios": {name: scenarios(group, options) for name, group in GROUPS.items()},
            "simulator": simulator(options) if version in IN_SIMULATOR else None,
        }
    keyword = {group: retrieval(cases[group], {}, bm25) for group in GROUPS}
    print(f"{'':<18}{'':<10}{'precision':>10}{'recall':>8}{'nothing':>9}{'scenarios':>11}")
    for version, r in results.items():
        for group in GROUPS:
            ret = r["retrieval"][group]
            print(f"{version:<18}{group:<10}{ret['precision']:>10}{ret['recall']:>8}{ret['nothing']:>9}"
                  f"{r['scenarios'][group]['passed']:>11}")
    for group, ret in keyword.items():
        print(f"{'keyword ranker':<18}{group:<10}{ret['precision']:>10}{ret['recall']:>8}{ret['nothing']:>9}")
    results["keyword ranker"] = {"retrieval": keyword}
    print(f"\ndoors in the simulator, {RUNS} runs of {STEPS} steps")
    for version in IN_SIMULATOR:
        sim = results[version]["simulator"]
        print(f"{version:<18}known {sim['known_percent']}%   right when known {sim['right_percent']}%   error {sim['error']}")
    print("\nerror in door confidence, by how often doors change")
    print(f"{'':<18}" + "".join(f"{house:>10}" for house in HOUSES))
    results["houses"] = {}
    for version in ("full", "fixed ageing", "no ageing"):
        errors = {house: simulator(VERSIONS[version], chance)["error"] for house, chance in HOUSES.items()}
        results["houses"][version] = errors
        print(f"{version:<18}" + "".join(f"{error:>10}" for error in errors.values()))
    print("\nwhat the full version gets wrong")
    full = results["full"]
    for group in GROUPS:
        for miss in full["retrieval"][group]["misses"]:
            print(f"  {miss['id']}: got {miss['got']}, relevant {miss['relevant']}")
        for miss in full["scenarios"][group]["failed"]:
            print(f"  {miss['id']}: got {miss['got']}, right answer {miss['right']}")
    (HERE / "results.json").write_text(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
