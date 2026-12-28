"""Two-layer memory for the simulated house.

Prior layer: examples from earlier houses. Read only, matched with retrieve().
Current-run layer: the event log of this house, plus beliefs worked out from it.

The layers never get merged. Everything returned says which experience or step it came from.
"""
import copy
import json
import math
import re
from collections import Counter
from dataclasses import dataclass, field, asdict
from pathlib import Path

MOVE = "MOVE_TO_ADJACENT_LOCATION"
OPPOSITE = {"N": "S", "S": "N", "E": "W", "W": "E"}
STEP = {"N": (0, 1), "S": (0, -1), "E": (1, 0), "W": (-1, 0)}

# How much each part of a situation counts towards a match.
WEIGHTS = {"room": 0.4, "objects": 0.3, "mission": 0.3}
# Above WEIGHTS["mission"], so sharing only a mission is never enough.
THRESHOLD = 0.35
SIMILAR_ROOMS = {frozenset(("hallway", "corridor")): 0.5, frozenset(("storage", "closet")): 0.5}
STOPWORDS = set("a an the to of in on it and or then find locate search look for go get take picture photo please".split())
# Different names for the same thing. exp_019 is where the detector called a cup a mug.
SAME_AS = {"lounge": "living_room", "couch": "sofa", "television": "tv", "refrigerator": "fridge",
           "oven": "stove", "cooker": "stove", "teacup": "cup", "mug": "cup", "pantry": "storage"}
AVOID = re.compile(r"\b(?:avoid|without|do not|don't|never)\b(?:\s+(?:enter|entering|go|into|the|in))*")
KITCHEN_CUES = {"fridge", "stove", "sink"}
MOVABLE = {"cup", "mug", "saucer", "book", "keys"}
ROOM_SPACING = 4.0   # metres between the middles of two neighbouring rooms
POSE_ERROR = 1.0     # how far off a pose can be and still count
HALF_LIFE = 40       # steps for the certainty of a temporary belief to halve
DOOR_HALF_LIFE = 80  # first guess for doors, until this house shows how often they change


@dataclass
class Belief:
    """One remembered fact, with where it came from (provenance)."""
    fact: str                      # e.g. "door N of L1 is locked"
    location: str | None           # e.g. "L1"
    source: str                    # step number ("step:9") or experience id ("exp_001")
    observed_at: int | str         # step number, or a date for prior experiences
    confidence: float              # 0 to 1
    status: str = "known"          # known | unknown | inferred | contradicted
    kind: str = "observed"         # observed | inferred
    persistence: str = "temporary" # persistent (e.g. "kitchens have fridges") | temporary (e.g. "door locked now")
    supporting: list = field(default_factory=list)   # sources that agree
    counterexamples: list = field(default_factory=list)
    topic: str = ""                # door | object | glimpse | room_type | lesson
    about: dict = field(default_factory=dict)        # e.g. {"direction": "N", "state": "locked"}
    replaced_by: str | None = None # source of the evidence that contradicted this
    note: str = ""
    confidence_when_seen: float | None = None  # confidence before ageing
    gone: bool = False             # the agent looked in the same place and it wasn't there


def same_name(word):
    return SAME_AS.get(word, word)


def mission_terms(mission):
    """Words that matter in a mission. Things to avoid are marked, so
    "avoid kitchen" does not look like "find kitchen"."""
    terms = set()
    for clause in re.split(r"[,.;]| and | but ", (mission or "").lower()):
        found = AVOID.search(clause)
        wanted, avoided = (clause[:found.start()], clause[found.end():]) if found else (clause, "")
        terms |= {same_name(w) for w in re.findall(r"[a-z_]+", wanted) if w not in STOPWORDS}
        terms |= {"not:" + same_name(w) for w in re.findall(r"[a-z_]+", avoided) if w not in STOPWORDS}
    return terms


def object_labels(situation):
    """Labels in the room and glimpsed through its doorways."""
    labels = list(situation.get("visible") or [])
    for seen in (situation.get("glimpses") or {}).values():
        labels += seen
    return {same_name(label.split(":")[0]) for label in labels}


def overlap(a, b, weight=lambda item: 1.0):
    """Dice overlap: 1 for identical sets, 0 for nothing shared."""
    total = sum(map(weight, a)) + sum(map(weight, b))
    return 2 * sum(map(weight, a & b)) / total if total else 0.0


class Memory:
    def __init__(self, prior_path, threshold=THRESHOLD, rare_objects_count_more=True,
                 link_doors=True, use_position=True, ageing="learned", strict=True):
        self.prior = json.loads(Path(prior_path).read_text())
        self.events = []      # current-run events, in order
        self.beliefs = []     # Belief objects, built from events and consolidation
        self.skipped_lessons = []  # lessons consolidate() refused, with the reason
        self.threshold = threshold
        self.rare_objects_count_more = rare_objects_count_more
        self.link_doors = link_doors
        self.use_position = use_position
        self.ageing = ageing  # "learned", "fixed" or None
        self.strict = strict  # need two matching parts, and skip routes when the target is in view
        self._position = {}   # room -> (x, y) from the first pose there
        self._door_log = {}   # (room, direction) -> [{"step", "state", "source"}]
        self._leads_to = {}   # (room, direction) -> room on the other side
        self._object_counts = Counter(o for e in self.prior for o in object_labels(e["situation"]))

    # ------------------------------------------------------------ prior layer
    def retrieve(self, situation, k=3):
        """Return up to k relevant prior experiences as [(experience, score), ...].
        Return [] when nothing is relevant."""
        matches = self._matches(situation)
        in_view = object_labels({"visible": situation.get("visible")})
        if self.strict and in_view & mission_terms(situation.get("mission")):
            # The target is in this room, so where to go next doesn't matter.
            matches = [pair for pair in matches if pair[0]["action"]["action"] != MOVE]
        return matches[:k]

    def _matches(self, situation):
        """Everything over the threshold, best first."""
        kept = []
        for exp in self.prior:
            parts = self.score_parts(situation, exp)
            score = round(sum(parts.values()), 3)
            # The same room type, or the same mission, says little on its own. Every room
            # has a doorway, so sharing one helps the ranking but is not a match.
            if not (object_labels(situation) & object_labels(exp["situation"])) - {"doorway"}:
                parts["objects"] = 0
            agree = sum(value > 0 for value in parts.values()) >= min(2, len(parts))
            if score >= self.threshold and (agree or not self.strict):
                kept.append((exp, score))
        # Equal scores: seen more often first, then more recent, then by id.
        kept.sort(key=lambda pair: pair[0]["id"])
        kept.sort(key=lambda pair: (pair[1], pair[0]["times_observed"], pair[0]["last_seen"]), reverse=True)
        return kept

    def score_parts(self, situation, exp):
        """What room, objects and mission each add to the score. Fields missing from the
        situation are left out and the other weights are scaled up."""
        old = exp["situation"]
        room, objects = same_name(situation.get("location_type")), object_labels(situation)
        mission = mission_terms(situation.get("mission"))
        parts = {}
        if mission:
            parts["mission"] = overlap(mission, mission_terms(old["mission"]))
        if room:
            parts["room"] = 1.0 if room == old["location_type"] else \
                SIMILAR_ROOMS.get(frozenset((room, old["location_type"])), 0.0)
        if objects:
            parts["objects"] = overlap(objects, object_labels(old), self._object_weight)
        # "any" is a wildcard. It only helps when the other half really matches.
        if old["mission"] == "any" and parts.get("room") == 1.0 and mission:
            parts["mission"] = 0.5
        if old["location_type"] == "any" and parts.get("mission") and room:
            parts["room"] = 0.5
        used = sum(WEIGHTS[name] for name in parts)
        return {name: WEIGHTS[name] * value / used for name, value in parts.items()}

    def _object_weight(self, label):
        """A shared lamp says more than a shared doorway."""
        if not self.rare_objects_count_more:
            return 1.0
        return math.log((len(self.prior) + 1) / (self._object_counts[label] + 0.5))

    # ------------------------------------------------------- current-run layer
    def add_event(self, event):
        event = copy.deepcopy(event)
        self.events.append(event)
        self._update_beliefs(event)
        self._age_beliefs()

    def _age_beliefs(self):
        """Old temporary beliefs get less certain. A door drifts to 0.5, a coin flip
        between open and locked. Anything else drifts to 0."""
        now = max(e["step"] for e in self.events)
        door_half_life = self.door_half_life() if self.ageing == "learned" else HALF_LIFE
        for b in self.beliefs:
            if b.confidence_when_seen is None:
                b.confidence_when_seen = b.confidence
            if self.ageing and b.persistence == "temporary" and not b.replaced_by:
                floor = 0.5 if b.topic == "door" else 0.0
                half_life = door_half_life if b.topic == "door" else HALF_LIFE
                left = 0.5 ** ((now - b.observed_at) / half_life)
                b.confidence = round(floor + (b.confidence_when_seen - floor) * left, 2)

    def door_half_life(self):
        """How fast doors go out of date in this house.

        Counts changes against the steps between looks at the same door. The first guess
        counts as half a change, so real evidence takes over quickly."""
        # A door that flips at rate r is still in its old state with chance 0.5 + 0.5 * exp(-2rt).
        changes, steps, done = 0.5, DOOR_HALF_LIFE / math.log(2), set()
        for key in self._door_log:
            if key in done:
                continue
            done |= {key, self._other_side(*key)}
            history = self.door_history(*key)
            for before, after in zip(history, history[1:]):
                changes += before["state"] != after["state"]
                steps += after["step"] - before["step"]
        return math.log(2) * steps / (2 * changes)

    def _update_beliefs(self, event):
        """Turn an event into beliefs with provenance, and mark older ones it contradicts."""
        action, outcome = event.get("action") or {}, event.get("outcome") or {}
        room, step = event["location_id"], event["step"]
        if event.get("pose") and room not in self._position:
            self._position[room] = event["pose"]["x"], event["pose"]["y"]
            self._rebuild_neighbours(room)
        if "observed" in event:
            self._see_objects(room, step, event["observed"])
        if action.get("action") == "EXPLORE" and outcome.get("status") == "success":
            for direction, labels in (outcome.get("glimpses") or {}).items():
                self._see_glimpse(room, direction, labels, step)
        if action.get("action") == MOVE and action.get("direction") in OPPOSITE:
            direction = action["direction"]
            if outcome.get("status") == "success":
                self._leads_to[(room, direction)] = event["arrived_at"]
                self._see_door(room, direction, "open", step)
            elif outcome.get("reason") in ("door_locked", "no_doorway"):
                state = "locked" if outcome["reason"] == "door_locked" else "no_doorway"
                self._see_door(room, direction, state, step)

    # doors
    def _see_door(self, room, direction, state, step):
        log = self._door_log.setdefault((room, direction), [])
        seen = {"step": step, "state": state, "source": f"step:{step}"}
        if seen not in log:
            log.append(seen)
        self._rebuild_door(room, direction)
        other = self._other_side(room, direction)
        if other:
            self._rebuild_door(*other)

    def _other_side(self, room, direction):
        """Same door seen from the next room: known after walking through it, or worked
        out from the two rooms being next to each other."""
        if not self.link_doors:
            return None
        if (room, direction) in self._leads_to:
            return self._leads_to[(room, direction)], OPPOSITE[direction]
        for (a, d), b in self._leads_to.items():
            if (b, OPPOSITE[d]) == (room, direction):
                return a, d
        neighbour = self._neighbour(room, direction)
        return (neighbour, OPPOSITE[direction]) if neighbour else None

    def _neighbour(self, room, direction):
        """The room whose recorded position is one room away in this direction."""
        if not self.use_position or room not in self._position:
            return None
        (x, y), (dx, dy) = self._position[room], STEP[direction]
        for other, (ox, oy) in self._position.items():
            if math.hypot(x + dx * ROOM_SPACING - ox, y + dy * ROOM_SPACING - oy) <= POSE_ERROR:
                return other
        return None

    def _rebuild_neighbours(self, room):
        """A new position can show that an old door leads here."""
        for direction in OPPOSITE:
            neighbour = self._neighbour(room, direction)
            if neighbour:
                self._rebuild_door(room, direction)
                self._rebuild_door(neighbour, OPPOSITE[direction])

    def door_history(self, room, direction):
        """Every observation of a door from either side, oldest first."""
        history = [{**seen, "kind": "observed"} for seen in self._door_log.get((room, direction), [])]
        other = self._other_side(room, direction)
        if other:
            history += [{**seen, "kind": "inferred", "seen_from": other[0]}
                        for seen in self._door_log.get(other, [])]
        return sorted(history, key=lambda seen: seen["step"])

    def _rebuild_door(self, room, direction):
        """One belief per stretch of the same state. Only the last one is current."""
        self.beliefs = [b for b in self.beliefs if not (
            b.topic == "door" and b.location == room and b.about["direction"] == direction)]
        stretches = []
        for seen in self.door_history(room, direction):
            if stretches and stretches[-1][-1]["state"] == seen["state"]:
                stretches[-1].append(seen)
            else:
                stretches.append([seen])
        for i, stretch in enumerate(stretches):
            last, state = stretch[-1], stretch[-1]["state"]
            kind = "observed" if any(seen["kind"] == "observed" for seen in stretch) else "inferred"
            replaced_by = stretches[i + 1][0]["source"] if i + 1 < len(stretches) else None
            # Just tried is close to certain, and ageing does the rest. Slightly less sure of
            # a door that keeps changing, and less again if only seen from the other side.
            confidence = 0.98 - 0.03 * i - (0.1 if kind == "inferred" else 0)
            fact = f"no doorway {direction} of {room}" if state == "no_doorway" \
                else f"door {direction} of {room} is {state}"
            self.beliefs.append(Belief(
                fact=fact, location=room, source=last["source"], observed_at=last["step"],
                confidence=round(max(0.5, confidence), 2),
                status="contradicted" if replaced_by else "known" if kind == "observed" else "inferred",
                kind=kind, persistence="persistent" if state == "no_doorway" else "temporary",
                supporting=[seen["source"] for seen in stretch],
                counterexamples=[replaced_by] if replaced_by else [],
                topic="door", about={"direction": direction, "state": state}, replaced_by=replaced_by))

    def door_now(self, room, direction):
        """The current belief about a door, or None if there is no evidence."""
        for b in self.beliefs:
            if b.topic == "door" and b.location == room and b.about["direction"] == direction \
                    and not b.replaced_by:
                return b
        return None

    # objects and glimpses
    def _see_objects(self, room, step, observed):
        unmatched = [b for b in self.beliefs if b.topic == "object" and b.location == room]
        newcomers = []
        for obj in sorted(observed, key=lambda o: not (o.get("attributes") or {}).get("color")):
            label, color = obj["label"], (obj.get("attributes") or {}).get("color")
            same = [b for b in unmatched if b.about["label"] == label
                    and (b.about["color"] == color or not color or not b.about["color"])]
            same.sort(key=lambda b: (b.about["color"] != color, b.gone))
            if same:
                belief = same[0]
                unmatched.remove(belief)
                if belief.gone or (color and not belief.about["color"]):
                    newcomers.append(belief)
                belief.about["color"] = belief.about["color"] or color
            else:
                belief = Belief(fact="", location=room, source="", observed_at=step, confidence=0,
                                topic="object", about={"label": label, "color": color})
                self.beliefs.append(belief)
                newcomers.append(belief)
            name = " ".join(filter(None, (belief.about["color"], label)))
            belief.fact, belief.source, belief.observed_at = f"{name} in {room}", f"step:{step}", step
            belief.confidence = belief.confidence_when_seen = 0.6 if obj.get("partially_visible") else 0.9
            belief.status, belief.note, belief.gone, belief.replaced_by = "known", "", False, None
            belief.supporting.append(f"step:{step}")
        for belief in unmatched:
            if not belief.gone:
                # Gone, hidden or missed by the detector. We can't tell which.
                belief.gone = True
                self._doubt(belief, step, f"not seen at step {step}: moved, hidden or missed")
        for belief in newcomers:
            self._where_from(belief, step)

    def _doubt(self, belief, step, note):
        belief.status, belief.note = "unknown", note
        belief.confidence_when_seen = round(belief.confidence_when_seen / 2, 2)
        belief.confidence = min(belief.confidence, belief.confidence_when_seen)
        belief.counterexamples.append(f"step:{step}")

    def _where_from(self, new, step):
        """A red cup that is new here may be one from another room. It can only be one of them.

        One already missing elsewhere is the likely answer, so that place is replaced.
        Otherwise the oldest sighting becomes unknown: it moved, or there is one more cup.
        A cup found where it was before is not new, so it casts no doubt on the others."""
        if new.about["label"] not in MOVABLE or not new.about["color"]:
            return
        alike = [b for b in self.beliefs if b.topic == "object" and b.about == new.about
                 and b.location != new.location and b.observed_at < step and not b.replaced_by]
        gone, known = [b for b in alike if b.gone], [b for b in alike if b.status == "known"]
        if gone:
            old = max(gone, key=lambda b: b.observed_at)
            old.status, old.replaced_by = "contradicted", f"step:{step}"
            old.note = f"probably the one seen in {new.location} at step {step}"
        elif known:
            self._doubt(min(known, key=lambda b: b.observed_at), step,
                        f"one like it was in {new.location} at step {step}: moved, or there is one more")

    def _see_glimpse(self, room, direction, labels, step):
        self.beliefs = [b for b in self.beliefs if not (
            b.topic in ("glimpse", "room_type") and b.location == room and b.about["direction"] == direction)]
        self.beliefs.append(Belief(
            fact=f"through the {direction} doorway of {room}: {', '.join(labels) or 'nothing large'}",
            location=room, source=f"step:{step}", observed_at=step, confidence=0.9,
            supporting=[f"step:{step}"], topic="glimpse", about={"direction": direction, "labels": labels}))
        cues = sorted(KITCHEN_CUES & set(labels))
        if cues:
            lesson = self._weigh(LESSONS["kitchen_cue"])
            self.beliefs.append(Belief(
                fact=f"room {direction} of {room} is probably a kitchen ({', '.join(cues)})",
                location=room, source=f"step:{step}", observed_at=step, confidence=lesson["confidence"],
                status="inferred", kind="inferred", supporting=[f"step:{step}"] + lesson["supporting"],
                counterexamples=lesson["counterexamples"],
                topic="room_type", about={"direction": direction, "type": "kitchen"}))

    # questions about the run
    def visited(self):
        """Rooms the agent has been in, in the order it first entered them."""
        return list(dict.fromkeys(self.get_start_information()["route"]))

    def last_seen_at(self, location_id):
        """The latest event recorded in a room, or None if there isn't one."""
        here = [e for e in self.events if e["location_id"] == location_id]
        return copy.deepcopy(max(here, key=lambda e: e["step"])) if here else None

    def failed_actions(self):
        failed = []
        for e in self.events:
            outcome, action = e.get("outcome") or {}, e.get("action") or {}
            if outcome.get("status") != "failed":
                continue
            entry = {"step": e["step"], "location": e["location_id"], "action": action,
                     "reason": outcome.get("reason", "not given"), "source": f"step:{e['step']}"}
            door = self.door_now(e["location_id"], action.get("direction"))
            if door:
                entry["door_now"] = {"state": door.about["state"], "source": door.source}
            failed.append(entry)
        return failed

    def get_start_information(self):
        """-> {"start": "L0", "route": ["L0", "L1", ...]}. The route only has moves that worked."""
        if not self.events:
            return {"start": None, "route": []}
        events = sorted(self.events, key=lambda e: e["step"])
        route = [events[0]["location_id"]]
        for e in events:
            action, outcome = (e.get("action") or {}).get("action"), e.get("outcome") or {}
            if action == "RETURN":  # one RETURN can cross several rooms
                route += (outcome.get("route") or [])[1:outcome.get("hops", 0) + 1]
            if action in (MOVE, "RETURN") and e.get("arrived_at", route[-1]) != route[-1]:
                if action == "RETURN" or outcome.get("status") == "success":
                    route.append(e["arrived_at"])
        return {"start": route[0], "route": route}

    # ------------------------------------------------------------- both layers
    def get_context(self, current_observation):
        """-> {"prior": [...], "current_run": [...], "conflicts": [...], "unknowns": [...]}"""
        obs, room = current_observation, current_observation["location_id"]
        situation = self._situation(obs)
        matches = self._matches(situation)
        return {
            "prior": [self._prior_entry(exp, score) for exp, score in self.retrieve(situation)],
            "current_run": [self._run_entry(b) for b in self.beliefs
                            if b.location == room and not b.replaced_by],
            "conflicts": self._conflicts(room, matches),
            "unknowns": self._unknowns(obs, room, situation, matches),
        }

    def _situation(self, obs):
        """Fill a situation from whatever the observation has. If it lists no objects,
        use what this run last saw in the room."""
        visible, last = obs.get("visible"), self.last_seen_at(obs["location_id"])
        if visible is None:
            seen = obs.get("detections", obs.get("observed"))
            if seen is None:
                seen = (last or {}).get("observed", [])
            visible = [d["label"] for d in seen]
        glimpses = obs.get("glimpses") or (obs.get("last_outcome") or {}).get("glimpses") or {}
        return {"location_type": obs.get("location_type"), "visible": visible,
                "glimpses": glimpses, "mission": obs.get("mission")}

    def _prior_entry(self, exp, score):
        return {"source": exp["id"], "score": score, **{key: exp[key] for key in (
            "environment", "action", "outcome", "lesson", "times_observed", "last_seen")}}

    def _run_entry(self, belief):
        entry = asdict(belief)
        entry["steps_ago"] = max(e["step"] for e in self.events) - belief.observed_at
        if belief.topic == "door":
            entry["history"] = self.door_history(belief.location, belief.about["direction"])
        return entry

    def _conflicts(self, room, matches):
        conflicts = []
        moves = [(exp, score) for exp, score in matches if exp["action"]["action"] == MOVE]
        for exp, score in moves:
            door = self.door_now(room, exp["action"]["direction"])
            if door and self._door_state_in(exp) not in (None, door.about["state"]):
                conflicts.append({
                    "type": "prior_vs_current_run",
                    "prior": self._prior_entry(exp, score),
                    "current_run": {"source": door.source, "location": room, "fact": door.fact,
                                    "direction": door.about["direction"], "state": door.about["state"],
                                    "confidence": door.confidence},
                    "prefer": "current_run",
                    "why": f"{exp['id']} is from {exp['environment']}. {door.source} happened in this house.",
                })
        for i, (a, _) in enumerate(moves):
            for b, _ in moves[i + 1:]:
                states = self._door_state_in(a), self._door_state_in(b)
                if a["action"] == b["action"] and a["environment"] == b["environment"] \
                        and None not in states and states[0] != states[1]:
                    newer = max(a, b, key=lambda e: e["last_seen"])
                    conflicts.append({
                        "type": "prior_vs_prior", "sources": [a["id"], b["id"]],
                        "states": {a["id"]: states[0], b["id"]: states[1]}, "prefer": newer["id"],
                        "why": f"same move in {a['environment']}, and {newer['id']} is newer"})
        for belief in self.beliefs:
            if belief.topic == "door" and belief.location == room and belief.replaced_by:
                conflicts.append({
                    "type": "changed_during_run", "earlier": belief.fact, "earlier_source": belief.source,
                    "replaced_by": belief.replaced_by, "prefer": belief.replaced_by,
                    "why": "the later observation is newer"})
        return conflicts

    @staticmethod
    def _door_state_in(exp):
        """What an old move says about its door. None if it failed for another reason."""
        if exp["outcome"] == "success":
            return "open"
        return "locked" if "blocked" in exp["tags"] else None

    def _unknowns(self, obs, room, situation, matches):
        unknowns = []
        if not matches:
            unknowns.append({"about": "prior", "detail": "no earlier experience is close enough to this situation"})
        if room not in self.visited():
            unknowns.append({"about": room, "detail": "no record of this room in the current run"})
        if not situation["location_type"]:
            unknowns.append({"about": room, "detail": "room type not given"})
        glimpsed = {b.about["direction"] for b in self.beliefs if b.topic == "glimpse" and b.location == room}
        exits = obs.get("exits")
        listed = {e["direction"] if isinstance(e, dict) else e for e in exits or []}
        for direction in "NESW":
            if self.door_now(room, direction):
                continue
            if direction in listed | glimpsed | set(situation["glimpses"]):
                unknowns.append({"about": f"{room} {direction}",
                                 "detail": "doorway seen but never tried, it could be locked"})
            elif exits is None and not glimpsed:
                unknowns.append({"about": f"{room} {direction}", "detail": "no evidence of a doorway either way"})
        for b in self.beliefs:
            if b.topic == "object" and b.location == room and b.status == "unknown":
                unknowns.append({"about": b.fact, "detail": b.note, "last_seen": b.source})
        return unknowns

    # ----------------------------------------------------------------- lessons
    def consolidate(self, min_support=3):
        """Turn repeated evidence into cautious lessons (persistent Beliefs).

        A lesson needs two separate sources and min_support observations in total.
        Counterexamples stay on the lesson and lower its confidence."""
        self.beliefs = [b for b in self.beliefs if b.topic != "lesson"]
        self.skipped_lessons, lessons = [], []
        for name, lesson in LESSONS.items():
            found = self._weigh(lesson)
            if len(found["supporting"]) < 2 or found["seen"] < min_support:
                self.skipped_lessons.append({
                    "lesson": name, "supporting": found["supporting"], "observations": found["seen"],
                    "counterexamples": found["counterexamples"], "why": "not enough separate support"})
                continue
            against = found["counterexamples"]
            lessons.append(Belief(
                fact=lesson["fact"], location=None, source=", ".join(found["supporting"]),
                observed_at=found["latest"], confidence=found["confidence"], status="inferred",
                kind="inferred", persistence="persistent", supporting=found["supporting"],
                counterexamples=against, topic="lesson", about={"name": name},
                note=f"{', '.join(against)} went the other way, so confidence is {found['confidence']} "
                     f"instead of {found['without_counterexamples']}" if against
                     else "no counterexample found yet"))
        self.beliefs += lessons
        return lessons

    def _weigh(self, lesson):
        """Count evidence for and against. One experience counts at most 3 times,
        so a single often-repeated example can't settle a lesson."""
        evidence = [(exp["id"], lesson["test"](exp), exp["times_observed"], exp["last_seen"]) for exp in self.prior]
        if lesson.get("event_test"):
            evidence += [(f"step:{e['step']}", lesson["event_test"](e), 1, None) for e in self.events]
        yes = [e for e in evidence if e[1] is True]
        no = [e for e in evidence if e[1] is False]
        plus, minus = (sum(min(e[2], 3) for e in group) for group in (yes, no))
        return {
            "supporting": [e[0] for e in yes], "counterexamples": [e[0] for e in no],
            "seen": sum(e[2] for e in yes),
            "latest": max((e[3] for e in yes + no if e[3]), default="current run"),
            "confidence": round((plus + 1) / (plus + minus + 2), 2),
            "without_counterexamples": round((plus + 1) / (plus + 2), 2),
        }

    # ------------------------------------------------------------ save and load
    def save(self, path):
        Path(path).write_text(json.dumps({"events": self.events,
                                          "beliefs": [asdict(b) for b in self.beliefs]}, indent=2))

    def load(self, path):
        """Replay saved events. Beliefs are worked out again, so they always match the log."""
        saved = json.loads(Path(path).read_text())
        self.events, self.beliefs, self._door_log, self._leads_to = [], [], {}, {}
        self._position = {}
        for event in saved["events"]:
            self.add_event(event)
        if any(b["topic"] == "lesson" for b in saved["beliefs"]):
            self.consolidate()


# ---------------------------------------------------------------- lesson tests
# Each test answers: does this support the lesson (True), go against it (False), or neither (None)?
# The ideas are written by hand. The evidence and confidence come from the data.
def _kitchen_cue(exp):
    if not KITCHEN_CUES & object_labels(exp["situation"]):
        return None
    return "kitchen" in exp["tags"]


def _doors_open(exp):
    if exp["action"]["action"] != MOVE:
        return None
    state = Memory._door_state_in(exp)
    return None if state is None else state == "open"


def _doors_open_event(event):
    outcome = event.get("outcome") or {}
    if (event.get("action") or {}).get("action") != MOVE:
        return None
    if outcome.get("status") == "success":
        return True
    return False if outcome.get("reason") == "door_locked" else None


def _small_rooms_empty(exp):
    if exp["situation"]["location_type"] not in ("storage", "closet"):
        return None
    return exp["outcome"] == "failure"


def _cup_needs_saucer(exp):
    seen, action = object_labels(exp["situation"]), exp["action"]
    if action["action"] != "TAKE_PICTURE" or "saucer" in seen or "saucer" not in exp["situation"]["mission"]:
        return None
    return exp["outcome"] == "failure"


def _signs_help(exp):
    if "sign" not in exp["tags"]:
        return None
    return exp["outcome"] == "success"


LESSONS = {
    "kitchen_cue": {"fact": "a fridge, stove or sink through a doorway usually means a kitchen",
                    "test": _kitchen_cue},
    "doors_usually_open": {"fact": "most doorways can be crossed, but any of them can be locked on a given day",
                           "test": _doors_open, "event_test": _doors_open_event},
    "small_rooms_empty": {"fact": "storage rooms and closets are rarely worth searching for a cup",
                          "test": _small_rooms_empty},
    "cup_needs_saucer": {"fact": "a cup with no saucer in view is probably the wrong cup",
                         "test": _cup_needs_saucer},
    "signs_help": {"fact": "following signs leads the right way", "test": _signs_help},
}


def load_events(path):
    return [json.loads(line) for line in Path(path).read_text().splitlines() if line.strip()]
