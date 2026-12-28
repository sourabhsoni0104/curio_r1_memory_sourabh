# House memory

A memory for an agent that explores a small simulated house. It keeps what happened in earlier houses apart from what is happening in this one, and says so when the two disagree.

If an old example says "go north" but north was locked four steps ago, you get both, each with its source.

## Run it

Needs Python 3.10 or newer.

```sh
python -m pip install -r requirements.txt
cd round1/track1_memory
python starter/run_demos.py     # writes outputs/demo_*.json
python tests/evaluate.py        # prints every number below, takes under a minute
```

## How it works

Everything is in `round1/track1_memory/starter/memory.py`.

- **Earlier houses.** 22 examples, read only. `retrieve()` scores each one on room (0.4), objects (0.3) and mission (0.3). Rare objects count more, so a shared lamp says more than a shared doorway. Anything under 0.35 is dropped, and sharing only a mission is never enough.
- **This run.** An event log, plus beliefs worked out from it. Each belief has a source step, a confidence, a status, and whether it is temporary or persistent.
- **Doors.** Each door keeps its full history. A new state replaces the current belief and the old one stays, marked contradicted. In `current_run_door_changes.jsonl`, step 9 is what makes the north door of L1 locked again. Once the agent walks through a door, both sides count as the same door.
- **Conflicts.** `get_context()` names the exact old example and the exact step that disagree. This run wins, because it is this house.
- **Lessons.** `consolidate()` needs two separate sources and three observations. Counterexamples stay on the lesson and lower its confidence. The lesson ideas are written by hand; the evidence and confidence come from the data.

## Results

| | Kit cases | My cases |
| --- | --- | --- |
| Returned examples that were relevant | 10/10 | 14/18 |
| Relevant examples that were returned | 10/10 | 14/17 |
| Returned nothing when nothing fits | 1/1 | 3/3 |
| Run scenarios passed | 5/5 | 13/16 |

Which examples count as relevant was judged by hand, in `tests/retrieval_cases.json`. One rule was added after my cases showed a garage matching hallway examples, so those numbers are not from unseen data.

The script also does 100 random walks in the practice house while doors lock and unlock, and compares memory with the real doors.

**Turning things off**

| Without | What changed |
| --- | --- |
| The threshold | Relevant results on my cases drop from 14/18 to 15/36, and it never returns nothing |
| Rare objects counting more | 14/18 drops to 14/22. No change on the kit cases |
| Linking both sides of a door | It has a belief about 66.4% of doors instead of 79.4%. Beliefs are right about as often (94.1% and 94.6%) |

## Where it fails

- **Different words.** "Lounge, couch, television" finds nothing, though the living room examples fit. Matching is by exact label.
- **A door it never walked through.** In the example run, L1's north door is locked and the agent reaches L4 another way. By position, L4's south door is the same one, but memory calls it unknown.
- **A cup that moved.** If the red cup turns up in another room, the old place stays "known" until the agent goes back.
- **Old news.** A door seen 40 steps ago keeps its confidence. `get_context()` gives `steps_ago`, but nothing uses it yet.

Next I would use position to link doors, then lower confidence with age.

## Layout

| Path | Purpose |
| --- | --- |
| `round1/track1_memory/` | The memory, its data, demos and tests |
| `curio_env/`, `layouts/`, `run_agent.py` | The simulator |
| `docs/interface_contract.md` | Formats for observations, events and actions |
| `round1/track2_decision/`, `round1/track3_spatial/` | Other parts of the kit, not started |

The simulator, data and starter files come from the Curio recruitment kit.
