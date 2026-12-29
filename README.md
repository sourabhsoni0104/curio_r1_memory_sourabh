# House memory

A memory for an agent that explores a small simulated house. It keeps what happened in earlier houses apart from what is happening in this one, and says so when the two disagree.

If an old example says "go north" but north was locked four steps ago, you get both, each with its source.

## Run it

Needs Python 3.10 or newer.

```sh
python -m pip install -r requirements.txt
cd round1/track1_memory
python starter/run_demos.py     # writes outputs/demo_*.json
python tests/evaluate.py        # prints every number below, takes a minute or two
```

## How it works

- **Earlier houses.** 22 examples, read only, ranked by room, objects and mission. If nothing fits, it returns nothing.
- **This run.** An event log, plus beliefs about doors and objects. Each has a source step, a confidence and a status.
- **Doors** keep their full history, and are recognised from both sides.
- **Conflicts** name the exact old example and the exact step that disagree. This run wins, because it is this house.
- **Lessons** need at least two sources. Counterexamples stay and lower the confidence.
- **Objects** are counted, so a new red cup can only be one of the old ones.
- **Old news** gets less certain with every step, faster in a house where doors change often.

The code is in `round1/track1_memory/starter/memory.py`.

## Results

| | Kit | Own | Unseen |
| --- | --- | --- | --- |
| Returned examples that are relevant | 10/10 | 62/71 | 17/18 |
| Run scenarios passed | 5/5 | 23/23 | 6/6 |

"Unseen" cases were written before running the version they test, and nothing was changed to pass them. In 100 random walks with doors locking and unlocking, 94.6% of its door beliefs were right.

It sometimes adds a loosely related example to its top three, and it only knows a short list of synonyms. [writeup.md](writeup.md) has the design, the tests with features turned off, and the failures. [DECISIONS.md](DECISIONS.md) has what was chosen and rejected.

## Interface changes

Function names and outputs are as in the kit. `Belief` has six extra fields: `topic`, `about`, `replaced_by`, `note`, `confidence_when_seen` and `gone`. `load()` was added.

## Layout

| Path | Purpose |
| --- | --- |
| `round1/track1_memory/` | The memory, its data, demos and tests |
| `curio_env/`, `layouts/`, `run_agent.py` | The simulator |
| `docs/interface_contract.md` | Formats for observations, events and actions |
| `AI_USE.md` | How AI was used |
| `round1/track2_decision/`, `round1/track3_spatial/` | Other parts of the kit, not started |

The simulator, data and starter files come from the Curio recruitment kit.
