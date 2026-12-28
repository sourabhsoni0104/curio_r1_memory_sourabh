"""Current-run scenarios. Each returns (got, right answer).

SUPPLIED uses the two logs from the kit. OWN covers cases the kit does not have.
UNSEEN was written before running the version it tests, and nothing was changed to pass it.
Once a case has led to a change, it moves to OWN.
"""
import json
import tempfile
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent
SUPPLIED, OWN, UNSEEN = {}, {}, {}


def scenario(group):
    def add(fn):
        group[fn.__name__] = fn
        return fn
    return add


def move(step, room, direction, to=None, reason="door_locked", observed=()):
    """A move that reaches `to`, or fails if `to` is missing."""
    return {"step": step, "location_id": room, "observed": list(observed),
            "action": {"action": "MOVE_TO_ADJACENT_LOCATION", "direction": direction},
            "outcome": {"status": "success"} if to else {"status": "failed", "reason": reason},
            "arrived_at": to or room}


def at(event, x, y):
    return {**event, "pose": {"x": x, "y": y, "heading": "N"}}


def look(step, room, observed=(), glimpses=None):
    return {"step": step, "location_id": room, "observed": list(observed), "action": {"action": "EXPLORE"},
            "outcome": {"status": "success", "glimpses": glimpses or {}}, "arrived_at": room}


def thing(label, color=None, hidden=False):
    return {"label": label, "attributes": {"color": color} if color else {}, "partially_visible": hidden}


def fill(mem, events):
    for event in events:
        mem.add_event(event)
    return mem


def log(name):
    return [json.loads(line) for line in (DATA / name).read_text().splitlines() if line.strip()]


def state(mem, room, direction):
    door = mem.door_now(room, direction)
    return door.about["state"] if door else "unknown"


def objects(mem, room):
    return sorted((b.fact, b.status) for b in mem.beliefs if b.topic == "object" and b.location == room)


# ------------------------------------------------------------- supplied logs
@scenario(SUPPLIED)
def route_has_only_successful_moves(new):
    mem = fill(new(), log("current_run_example.jsonl"))
    return mem.get_start_information(), {"start": "L0", "route": ["L0", "L1", "L3", "L5", "L4", "L7", "L4"]}


@scenario(SUPPLIED)
def failed_move_is_listed(new):
    mem = fill(new(), log("current_run_example.jsonl"))
    return [(f["step"], f["location"], f["reason"]) for f in mem.failed_actions()], [(4, "L1", "door_locked")]


@scenario(SUPPLIED)
def conflict_names_both_sources(new):
    mem = fill(new(), log("current_run_example.jsonl"))
    context = mem.get_context({"location_id": "L1", "location_type": "hallway",
                               "visible": ["plant", "doorway"], "mission": "find cup"})
    pairs = [(c["prior"]["source"], c["current_run"]["source"]) for c in context["conflicts"]
             if c["type"] == "prior_vs_current_run"]
    return ("exp_001", "step:4") in pairs, True


@scenario(SUPPLIED)
def door_is_locked_again(new):
    mem = fill(new(), log("current_run_door_changes.jsonl"))
    return (state(mem, "L1", "N"), mem.door_now("L1", "N").source), ("locked", "step:9")


@scenario(SUPPLIED)
def door_keeps_its_history(new):
    mem = fill(new(), log("current_run_door_changes.jsonl"))
    own = [(h["step"], h["state"]) for h in mem.door_history("L1", "N") if h["kind"] == "observed"]
    return own, [(2, "locked"), (6, "open"), (9, "locked")]


# ------------------------------------------------------------- own scenarios
@scenario(OWN)
def door_changes_three_times(new):
    """locked, open, locked, open. Four beliefs, only the last is current."""
    mem = fill(new(), [move(1, "A", "N"), move(2, "A", "N", "B"), move(3, "B", "S", "A"),
                       move(4, "A", "N"), move(5, "A", "N", "B")])
    beliefs = [(b.about["state"], b.status) for b in mem.beliefs
               if b.topic == "door" and (b.location, b.about["direction"]) == ("A", "N")]
    return beliefs, [("locked", "contradicted"), ("open", "contradicted"),
                     ("locked", "contradicted"), ("open", "known")]


@scenario(OWN)
def door_locks_behind_the_agent(new):
    """Going A to B, then finding the way back locked, says A's side is locked too."""
    mem = fill(new(), [move(1, "A", "E", "B"), move(2, "B", "W")])
    return state(mem, "A", "E"), "locked"


@scenario(OWN)
def same_direction_in_two_rooms(new):
    """North of A locked says nothing about north of B."""
    mem = fill(new(), [move(1, "A", "N"), move(2, "A", "E", "B"), move(3, "B", "N", "C")])
    return (state(mem, "A", "N"), state(mem, "B", "N")), ("locked", "open")


@scenario(OWN)
def wall_is_not_a_locked_door(new):
    mem = fill(new(), [move(1, "A", "W", reason="no_doorway")])
    door = mem.door_now("A", "W")
    return (door.about["state"], door.persistence), ("no_doorway", "persistent")


@scenario(OWN)
def events_out_of_order(new):
    """A late report from step 2 must not replace what happened at step 5."""
    mem = fill(new(), [move(1, "A", "E", "B"), move(5, "B", "N", "C"), move(2, "B", "N")])
    return state(mem, "B", "N"), "open"


@scenario(OWN)
def untried_door_stays_unknown(new):
    mem = fill(new(), [look(1, "A", glimpses={"N": [], "E": ["sofa"]})])
    context = mem.get_context({"location_id": "A", "exits": [{"direction": "N"}, {"direction": "E"}]})
    return sorted(u["about"] for u in context["unknowns"] if u["about"].startswith("A ")), ["A E", "A N"]


@scenario(OWN)
def missing_cup_becomes_unknown(new):
    mem = fill(new(), [look(1, "A", [thing("cup", "red")]), look(2, "A", [])])
    return objects(mem, "A"), [("red cup in A", "unknown")]


@scenario(OWN)
def hidden_cup_gets_its_colour(new):
    """Inspecting a hidden cup updates it. It doesn't become a second cup."""
    mem = fill(new(), [look(1, "A", [thing("cup", hidden=True)]), look(2, "A", [thing("cup", "red")])])
    return objects(mem, "A"), [("red cup in A", "known")]


@scenario(OWN)
def two_cups_one_removed(new):
    mem = fill(new(), [look(1, "A", [thing("cup", "red"), thing("cup", "blue")]),
                       look(2, "A", [thing("cup", "blue")])])
    return objects(mem, "A"), [("blue cup in A", "known"), ("red cup in A", "unknown")]


@scenario(OWN)
def return_crosses_rooms(new):
    """One RETURN goes back through several rooms and all of them are on the route."""
    back = {"step": 4, "location_id": "C", "action": {"action": "RETURN"},
            "outcome": {"status": "success", "hops": 2, "route": ["C", "B", "A"]}, "arrived_at": "A"}
    mem = fill(new(), [move(1, "A", "N", "B"), move(2, "B", "N", "C"), back])
    return mem.get_start_information()["route"], ["A", "B", "C", "B", "A"]


@scenario(OWN)
def empty_run(new):
    mem = new()
    context = mem.get_context({"location_id": "A"})
    return (mem.get_start_information(), context["current_run"], context["conflicts"]), \
        ({"start": None, "route": []}, [], [])


@scenario(OWN)
def save_and_load(new):
    mem, again = fill(new(), log("current_run_door_changes.jsonl")), new()
    mem.consolidate()
    with tempfile.TemporaryDirectory() as folder:
        mem.save(Path(folder) / "memory.json")
        again.load(Path(folder) / "memory.json")
    return sorted(b.fact for b in again.beliefs), sorted(b.fact for b in mem.beliefs)


@scenario(OWN)
def consolidating_twice_changes_nothing(new):
    mem = new()
    first = [vars(b) for b in mem.consolidate()]
    second = [vars(b) for b in mem.consolidate()]
    return (second == first, sum(b.topic == "lesson" for b in mem.beliefs)), (True, len(first))


@scenario(OWN)
def door_from_the_side_never_walked(new):
    """L1 N was locked and the agent reached L4 another way. By position, L4 S is that same door."""
    mem = fill(new(), log("current_run_example.jsonl"))
    return state(mem, "L4", "S"), "locked"


@scenario(OWN)
def cup_moved_to_another_room(new):
    """The only red cup turns up in B. A can no longer be a sure place for it."""
    mem = fill(new(), [look(1, "A", [thing("cup", "red")]), move(2, "A", "N", "B", observed=[thing("cup", "red")]),
                       look(3, "B", [thing("cup", "red")])])
    return dict(objects(mem, "A"))["red cup in A"] != "known", True


@scenario(OWN)
def old_sighting_loses_confidence(new):
    """A door found locked 40 steps ago should be less certain than one from the last step."""
    mem = fill(new(), [move(1, "A", "N"), move(41, "A", "E")])
    return mem.door_now("A", "N").confidence < mem.door_now("A", "E").confidence, True


# ----------------------------------------------------------- more own scenarios
@scenario(OWN)
def noisy_position_still_links(new):
    """Poses are half a metre off. A's locked north door is still C's south door."""
    mem = fill(new(), [at(move(1, "A", "N"), 0.3, -0.2), at(look(2, "C"), -0.2, 4.3)])
    return state(mem, "C", "S"), "locked"


@scenario(OWN)
def far_room_is_not_linked(new):
    """C is two rooms north, so A's door says nothing about it."""
    mem = fill(new(), [at(move(1, "A", "N"), 0, 0), at(look(2, "C"), 0, 8)])
    return state(mem, "C", "S"), "unknown"


@scenario(OWN)
def plant_in_two_rooms(new):
    """Plants don't wander. Two green plants are two plants."""
    mem = fill(new(), [look(1, "A", [thing("plant", "green")]), look(2, "B", [thing("plant", "green")])])
    return objects(mem, "A"), [("green plant in A", "known")]


@scenario(OWN)
def cup_comes_back(new):
    """Seen in A, then B, then A again. Two cups explain that with no moves, one cup needs
    two moves. (This first expected B to be unknown, which contradicts the scenario below.)"""
    red = [thing("cup", "red")]
    mem = fill(new(), [look(1, "A", red), look(2, "B", red), look(3, "A", red)])
    return objects(mem, "A") + objects(mem, "B"), [("red cup in A", "known"), ("red cup in B", "known")]


@scenario(OWN)
def two_red_cups_stay_known(new):
    """Two red cups together in A. One more in B, with both still in A afterwards, makes three."""
    red = thing("cup", "red")
    mem = fill(new(), [look(1, "A", [red, red]), look(2, "B", [red]), look(3, "A", [red, red])])
    return objects(mem, "B"), [("red cup in B", "known")]


@scenario(OWN)
def seeing_a_door_again_restores_confidence(new):
    mem = fill(new(), [move(1, "A", "N"), move(60, "A", "N")])
    door = mem.door_now("A", "N")
    return (door.confidence, door.source), (0.98, "step:60")


@scenario(OWN)
def lessons_do_not_fade(new):
    mem = new()
    before = [b.confidence for b in mem.consolidate() if b.about["name"] == "kitchen_cue"]
    fill(mem, [look(1, "A"), look(500, "A")])
    return [b.confidence for b in mem.beliefs if b.about.get("name") == "kitchen_cue"], before


# ----------------------------------------------------------- unseen scenarios
RED = thing("cup", "red")


@scenario(UNSEEN)
def one_new_cup_doubts_one_old_cup(new):
    """Two in A, then one in B. At most one of A's can have moved."""
    mem = fill(new(), [look(1, "A", [RED, RED]), look(2, "B", [RED])])
    return sorted(status for _, status in objects(mem, "A")), ["known", "unknown"]


@scenario(UNSEEN)
def missing_cup_found_elsewhere(new):
    """Gone from A, then found in B. B replaces A and the cup in C is left alone."""
    mem = fill(new(), [look(1, "A", [RED]), look(2, "C", [RED]), look(3, "A", [RED]), look(4, "A"),
                       look(5, "B", [RED])])
    return [objects(mem, room)[0][1] for room in "ABC"], ["contradicted", "known", "known"]


@scenario(UNSEEN)
def cup_put_back(new):
    """Gone from A, found in B, gone from B, back in A."""
    mem = fill(new(), [look(1, "A", [RED]), look(2, "A"), look(3, "B", [RED]), look(4, "B"), look(5, "A", [RED])])
    return [objects(mem, room)[0][1] for room in "AB"], ["known", "contradicted"]


@scenario(UNSEEN)
def different_colours_are_different_cups(new):
    mem = fill(new(), [look(1, "A", [RED]), look(2, "B", [thing("cup", "blue")])])
    return objects(mem, "A"), [("red cup in A", "known")]


@scenario(UNSEEN)
def steady_doors_fade_slower(new):
    """The same open door for 200 steps should be trusted longer than one that keeps changing."""
    steady = fill(new(), [move(s, "A", "N", "B") for s in range(1, 200, 10)] + [look(230, "A")])
    jumpy = fill(new(), [move(s, "A", "N", "B" if s % 20 == 1 else None) for s in range(1, 200, 10)] + [look(230, "A")])
    return steady.door_now("A", "N").confidence > jumpy.door_now("A", "N").confidence + 0.1, True


@scenario(UNSEEN)
def weak_match_still_shows_conflict(new):
    """Dropping weak matches from the list must not hide a disagreement about a door."""
    mem = fill(new(), [move(1, "A", "N")])
    context = mem.get_context({"location_id": "A", "location_type": "living_room", "visible": ["sofa", "tv", "cup"],
                               "mission": "find cup next to saucer"})
    return "exp_021" in [c["prior"]["source"] for c in context["conflicts"] if "prior" in c], True
