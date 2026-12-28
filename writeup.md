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

**Ranking a match.** The score is room (0.4) + objects (0.3) + mission (0.3). Each part is an overlap from 0 to 1. Rare objects weigh more, so a lamp counts more than a doorway. Things to avoid are marked, so "avoid kitchen" doesn't match "find kitchen". Below 0.35 is dropped. The mission is worth 0.3 at most, so it can never pass alone when the room and objects are known. In a room type with no match, the objects must match well too.

**Doors.** A door is a room and a direction. Every attempt goes in its history, and each new state replaces the current belief while the old one stays, marked contradicted. In `current_run_door_changes.jsonl` the north door of L1 was locked (step 2), open (step 6) and locked (step 9). Step 9 is the event that replaced the "open" belief. The same door is recognised from the other side, either because the agent walked through it or because the two rooms are 4 m apart.

**Certainty.** A door just tried starts at 0.98 and drifts towards 0.5, halving the distance every 40 steps. A door seen only from the other side starts 0.1 lower.

**Lessons.** `consolidate()` needs two separate sources and three observations. One example counts at most three times. "Most doorways can be crossed" has three counterexamples in the demo (exp_009, exp_020 and step 4), so its confidence is 0.85 instead of 0.96. Two ideas were refused for lack of support: "a cup with no saucer is the wrong cup" and "follow signs".

## Results

Run `python tests/evaluate.py` from `round1/track1_memory`.

| | Kit | Own | Fresh |
| --- | --- | --- | --- |
| Precision: returned examples that are relevant | 10/10 | 17/21 | 17/18 |
| Recall: relevant examples returned, up to 3 per case | 10/10 | 17/17 | 17/17 |
| Returned nothing when nothing fits | 1/1 | 3/3 | 3/3 |
| Run scenarios passed | 5/5 | 16/16 | 6/7 |

The memory was changed after seeing the "own" cases fail. The "fresh" cases were written after those changes and before running them, so they are the fairer test. They are still few, and relevance was judged by hand.

**Doors in the simulator.** 100 random walks of 40 steps, with a 10% chance per step that some door changes. Memory had a belief about 79.5% of the doors around it, and 94.6% of those were right. "Error" below is the squared gap between confidence and truth (Brier score), so lower is better.

**Against a keyword ranker.** BM25 on the same words finds nearly as much but returns more that is irrelevant: precision is 10/15, 17/29 and 14/25. It returned nothing in 2 of the 7 cases where nothing fits. The weighted score did in all 7.

## Turning features off

| Without | Before | After |
| --- | --- | --- |
| Threshold, precision on own cases | 17/21 | 17/36 |
| Threshold, returned nothing when it should | 7/7 | 0/7 |
| Rare objects counting more, precision on own cases | 17/21 | 17/25 |
| Linking doors, doors with a belief | 79.5% | 66.4% |
| Linking doors, scenarios passed | 27/28 | 24/28 |
| Ageing, error | 0.0497 | 0.0530 |
| Positions, scenarios passed | 27/28 | 25/28 |
| Positions, error | 0.0497 | 0.0495 |

The threshold matters most. Without it, memory always has something to say, even about a garage. Linking doors tells the agent about more doors without being right less often.

Two results are mixed. Positions fix two scenarios but do nothing in the random walks, where the agent has usually walked through the door already. Ageing depends on the house: in tuning runs on other seeds, it lowered the error when doors changed often (0.111 to 0.102) and raised it when they rarely changed (0.015 to 0.019).

## Where it fails

1. **Two cups that look the same.** Input: two red cups in A, one red cup in B, then both still in A. It marks the cup in B "unknown". It should stay known, because both of A's cups are accounted for. Each cup is compared on its own and never counted. Not fixed.
2. **Filling up the list.** Input: a living room with a sofa and a cup, looking for a cup next to a saucer. It returns exp_006 (the wrong-cup example, correct) plus exp_021 and exp_020, which are about a locked door. The room type alone is worth 0.4, which passes the threshold. Not fixed. A higher threshold would also lose useful matches.
3. **A door it had never walked through.** Input: L1's north door is locked and the agent reaches L4 another way. It said L4's south door was unknown. It is the same door, so it should be locked. Only walked doors were linked. Fixed by using positions.
4. **A garage with a doorway.** It returned three hallway examples for a garage, because both had a doorway. It should return nothing. Fixed by asking for a good object match when the room type is different.

**Main limitation.** Matching depends on exact names plus a short hand-written list of synonyms. A word outside that list is just a new word.

## Next

Count matching objects across rooms to fix the first failure. Then learn how often doors change in a house, and set the ageing speed from that.
