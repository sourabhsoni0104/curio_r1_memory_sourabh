# House memory: write-up

Track 1. An agent explores a house it has never seen. It has 22 examples from earlier houses and a log of the current run. The memory has to use both without mixing them up.

## Design

**Two layers, stored apart.** The prior layer is `prior_experiences.json`, read only. The current-run layer is a list of events and a list of beliefs worked out from them. Nothing moves from one to the other. Everything returned carries an experience ID or a step.

```mermaid
flowchart LR
  P[Earlier houses] --> R[retrieve] --> C[get_context]
  E[Events in this run] --> B[Beliefs: doors, objects, glimpses] --> C
  P --> L[consolidate] --> S[Lessons]
  E --> L
  C --> O[prior, current_run, conflicts, unknowns]
```

**Ranking a match.** The score is room (0.4) + objects (0.3) + mission (0.3). Each part is an overlap from 0 to 1. Rare objects weigh more, so a lamp counts more than a doorway. Things to avoid are marked, so "avoid kitchen" doesn't match "find kitchen". Below 0.35 is dropped. At least two of the three parts must match, and a doorway doesn't count as a match because every room has one. If the target is already in view, examples about which way to go are left out.

**Doors.** A door is a room and a direction. Every attempt goes in its history, and each new state replaces the current belief while the old one stays, marked contradicted. In `current_run_door_changes.jsonl` the north door of L1 was locked (step 2), open (step 6) and locked (step 9). Step 9 is the event that replaced the "open" belief. The same door is recognised from the other side, either because the agent walked through it or because the two rooms are 4 m apart.

**Certainty.** A door just tried starts at 0.98 and drifts towards 0.5. How fast depends on the house: memory counts how often doors have changed so far. Its first guess is a half-life of 80 steps. A door seen only from the other side starts 0.1 lower.

**Objects.** A cup that is new in a room can explain at most one cup elsewhere. If one is already missing, that is probably it. If none is, one older sighting becomes "unknown". A cup found where it was before is not new, so it casts no doubt on the others.

**Lessons.** `consolidate()` needs two separate sources and three observations. One example counts at most three times. "Most doorways can be crossed" has three counterexamples in the demo (exp_009, exp_020 and step 4), so its confidence is 0.85 instead of 0.96. Two ideas were refused for lack of support: "a cup with no saucer is the wrong cup" and "follow signs".

## Results

Run `python tests/evaluate.py` from `round1/track1_memory`.

| | Kit | Own | Unseen |
| --- | --- | --- | --- |
| Retrieval cases | 5 | 40 | 10 |
| Precision: returned examples that are relevant | 10/10 | 62/71 | 17/18 |
| Recall: relevant examples returned, up to 3 per case | 10/10 | 62/63 | 17/18 |
| Returned nothing when nothing fits | 1/1 | 9/9 | 2/2 |
| Run scenarios passed | 5/5 | 23/23 | 6/6 |

"Own" cases led to changes, so they flatter the result. "Unseen" cases were written before running the version they test, and nothing was changed to pass them. There are few of them, and relevance was judged by hand.

One right answer was changed. If a red cup is seen in A, then B, then A again, the test first expected B to become "unknown". It now expects both to stay known, because two cups explain it without any cup moving.

**Doors in the simulator.** 100 random walks of 40 steps, with a 10% chance per step that some door changes. Memory had a belief about 79.5% of the doors around it, and 94.6% of those were right.

**Against a keyword ranker.** BM25 on the same words returns more that is irrelevant: precision is 10/15, 57/108 and 14/30. It returned nothing in 2 of the 12 cases where nothing fits. The weighted score did in all 12.

## Turning features off

| Without | Before | After |
| --- | --- | --- |
| Threshold and match rules, precision on own cases | 62/71 | 61/120 |
| Threshold and match rules, returned nothing when it should | 12/12 | 0/12 |
| Match rules only, precision on own cases | 62/71 | 61/83 |
| Linking doors, doors with a belief | 79.5% | 66.4% |
| Linking doors, scenarios passed | 34/34 | 31/34 |
| Positions, scenarios passed | 34/34 | 32/34 |
| Rare objects counting more | 62/71 | 62/71 |

Being able to return nothing matters most. Linking doors tells the agent about more doors without being right less often.

Rare objects counting more no longer changes any result. It helped before the match rules were added, and they now do the same job. It could be removed.

**Fading.** This is the squared gap between confidence and truth (Brier score, lower is better), by the chance per step that a door changes.

| | Calm (2%) | Normal (10%) | Restless (30%) |
| --- | --- | --- | --- |
| Learned from the house | 0.0169 | 0.0509 | 0.1027 |
| Fixed, 40 steps | 0.0189 | 0.0497 | 0.1036 |
| No fading | 0.0163 | 0.0530 | 0.1137 |

Learning the speed cuts most of the cost in a calm house, but not all of it. At the normal rate the fixed speed is slightly better, because 40 happens to suit it. The first guess was picked on other random seeds.

## Where it fails

1. **The list gets filled up.** Input: a living room with a sofa and a cup, looking for a cup next to a saucer. It returns exp_006 (the wrong-cup example, correct), then exp_019 and exp_013, which are about cups in a dining room. It should return exp_006 alone. They share the cup and the mission, so two parts match. Not fixed. Dropping everything far below the best score was tried, and it lost relevant examples too.
2. **The wrong example first.** Input: a hallway with a plant, mission "return to start". It returns exp_001 (go north to find a cup) above exp_016 (how RETURN works). The room and plant match exactly and outweigh the mission. exp_016 should be first. Not fixed.
3. **A garage with a doorway.** It returned three hallway examples, because both had a doorway. It should return nothing. Fixed by not counting a doorway as a match.
4. **Two cups that look the same.** Input: two red cups in A, one in B, then both still in A. It marked the cup in B "unknown", though both of A's cups were accounted for. Fixed by letting a new cup explain only one old one.

**Main limitations.** Matching depends on exact names plus a short hand-written list of synonyms. And if a cup turns up in a second room before the first is checked again, memory can't tell a moved cup from another one. Nobody could without looking.

## Next

Give the mission more weight when it isn't about finding something, which should fix the second failure.
