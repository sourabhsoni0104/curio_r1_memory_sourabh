"""Compute every number in the write-up.

    cd round1/track1_memory && python tests/evaluate.py

Prints the tables and writes tests/results.json.
"""
import json
import random
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA, KIT = HERE.parent, HERE.parents[2]
sys.path[:0] = [str(HERE), str(DATA / "starter"), str(KIT)]
from curio_env import CurioEnv  # noqa: E402
from memory import MOVE, Memory  # noqa: E402
from scenarios import OWN, SUPPLIED  # noqa: E402

VERSIONS = {
    "full": {},
    "no threshold": {"threshold": 0},
    "all objects equal": {"rare_objects_count_more": False},
    "doors not linked": {"link_doors": False},
}
RUNS, STEPS, CHANGE_CHANCE = 100, 40, 0.1
IN_SIMULATOR = ("full", "doors not linked")  # the others only change retrieval


def memory(**options):
    return Memory(DATA / "prior_experiences.json", **options)


def retrieval(cases, options):
    """precision: share of returned examples that are relevant.
    recall: share of relevant examples returned, out of the 3 that fit.
    nothing: how often it correctly returned nothing."""
    mem = memory(**options)
    returned = hits = possible = silent = should_be_silent = 0
    misses = []
    for case in cases:
        got = [exp["id"] for exp, _ in mem.retrieve(case["situation"], k=3)]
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


def simulator(options):
    """Random walks in the practice house while doors lock and unlock at random.

    After every step, each door of the current room is compared with the real one.
    known: how often memory has a belief. right: how often that belief is true.
    Only this script looks at the real doors. The memory only gets events."""
    asked = known = right = 0
    with tempfile.TemporaryDirectory() as folder:
        for seed in range(RUNS):
            rng = random.Random(seed)
            env, mem = CurioEnv(KIT / "layouts" / "practice.json", run_dir=folder, seed=seed), memory(**options)
            obs = env.reset()
            for _ in range(STEPS):
                room = obs["location_id"]
                action = {"action": MOVE, "direction": rng.choice(obs["exits"])["direction"]}
                obs = env.step(action)
                mem.add_event({"step": obs["step"], "location_id": room, "action": action,
                               "outcome": obs["last_outcome"], "arrived_at": obs["location_id"]})
                if rng.random() < CHANGE_CHANCE:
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
                        right += belief.about["state"] == ("locked" if door["blocked"] else "open")
            env.close()
    return {"known": f"{known}/{asked}", "right": f"{right}/{known}",
            "known_percent": round(100 * known / asked, 1), "right_percent": round(100 * right / known, 1)}


def main():
    cases = json.loads((HERE / "retrieval_cases.json").read_text())
    given = {q["id"]: q["situation"] for q in json.loads((DATA / "test_situations.json").read_text())}
    for case in cases["supplied"]:
        case["situation"] = given[case["id"]]
    results = {}
    for version, options in VERSIONS.items():
        results[version] = {
            "retrieval": {group: retrieval(cases[group], options) for group in ("supplied", "own")},
            "scenarios": {"supplied": scenarios(SUPPLIED, options), "own": scenarios(OWN, options)},
            "simulator": simulator(options) if version in IN_SIMULATOR else None,
        }
    print(f"{'':<18}{'':<10}{'precision':>10}{'recall':>8}{'nothing':>9}{'scenarios':>11}")
    for version, r in results.items():
        for group in ("supplied", "own"):
            ret = r["retrieval"][group]
            print(f"{version:<18}{group:<10}{ret['precision']:>10}{ret['recall']:>8}{ret['nothing']:>9}"
                  f"{r['scenarios'][group]['passed']:>11}")
    print(f"\ndoors in the simulator, {RUNS} runs of {STEPS} steps")
    for version in IN_SIMULATOR:
        sim = results[version]["simulator"]
        print(f"{version:<18}known {sim['known_percent']}%   right when known {sim['right_percent']}%")
    print("\nwhat the full version gets wrong")
    full = results["full"]
    for group in ("supplied", "own"):
        for miss in full["retrieval"][group]["misses"]:
            print(f"  {miss['id']}: got {miss['got']}, relevant {miss['relevant']}")
        for miss in full["scenarios"][group]["failed"]:
            print(f"  {miss['id']}: got {miss['got']}, right answer {miss['right']}")
    (HERE / "results.json").write_text(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
