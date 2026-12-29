# AI use

The code in this repository was written by an AI coding agent. The one exception is the Curio recruitment kit it starts from (simulator, data and starter files).

| agent and model | what you used it for | which files / parts |
|---|---|---|
| Claude Code, Claude Opus 5.6 | Design, code, tests and documentation for Track 1 | `round1/track1_memory/` (memory, tests, demo outputs), `README.md`, `writeup.md`, `DECISIONS.md`, `DEVLOG.md` |
| Claude Code, Claude Sonnet 5.6 | Rechecking the results from a fresh clone, and the submission notes | `AI_USE.md`, the layout table in `README.md` |

How you split the work before handing it to the agent:

I gave it the task brief and asked it to build Track 1. It built a first version and listed what was still wrong. I asked it to fix those, then to fix what remained after that.

One thing the agent got wrong, and how you caught it:

A garage with a doorway matched hallway examples, because every room has a doorway. A test case written by the agent caught it, and a doorway no longer counts as a match.

One part you wrote or rewrote fully yourself, and why:

None.

If you used a mock instead of a real model (Decision track), say which behaviour you tested without one:

Not applicable. This is the Memory track.
