# Decisions

## How to rank earlier examples
- Chose: a weighted overlap of room, objects and mission, with a threshold.
- Why: each part of a score can be read, and it can say "nothing fits".
- Rejected: BM25. It was tested, and returned nothing in only 2 of 7 cases where nothing fits. Sentence embeddings need a large download for 22 examples.

## Where to put the threshold
- Chose: 0.35, plus a good object match when the room type is different.
- Why: a mission is worth 0.3, so "find cup" can't match on its own.
- Rejected: only raising the threshold. It would drop useful matches along with the bad ones.

## How to store a door that changes
- Chose: keep every observation and rebuild the beliefs from them.
- Why: history is never lost, and an event that arrives late lands in the right place.
- Rejected: overwriting one "locked" flag per door.

## When two doorways are the same door
- Chose: link them after walking through, or when the rooms are 4 m apart (within 1 m).
- Why: a locked door is locked from both sides.
- Rejected: walked doors only. It missed a locked door in the kit's own example run.

## How certain a door belief is
- Chose: start at 0.98, drift to 0.5 with a half-life of 40 steps.
- Why: a door just tried is close to certain. This had the lower error at all three rates of door changes tested.
- Rejected: starting at 0.9. Ageing then made the error worse, because it was already too low.

## A cup that turns up in another room
- Chose: mark the old place "unknown".
- Why: it may have moved, or there may be two. Memory can't tell.
- Rejected: deleting the old sighting, or doing the same for plants and furniture.

## What counts as a lesson
- Chose: hand-written ideas, with evidence counted from the data. Two sources and three observations at least.
- Why: 22 examples are too few to discover patterns safely.
- Rejected: trusting `times_observed` alone. One example repeated three times is still one example.
