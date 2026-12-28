# Decisions

## How to rank earlier examples
- Chose: a weighted overlap of room, objects and mission, with a threshold.
- Why: each part of a score can be read, and it can say "nothing fits".
- Rejected: BM25. It was tested, and returned nothing in only 2 of 12 cases where nothing fits. Sentence embeddings need a large download for 22 examples.

## What counts as a match
- Chose: a score of 0.35, with at least two of room, objects and mission matching. A shared doorway helps the ranking but isn't a match. Routes are left out when the target is in view.
- Why: every room has a doorway, and "find cup" is in most missions.
- Rejected: dropping anything under 60% of the best score (it lost relevant examples), and ignoring doorways completely (it lost one on the kit's own case).

## How to store a door that changes
- Chose: keep every observation and rebuild the beliefs from them.
- Why: history is never lost, and an event that arrives late lands in the right place.
- Rejected: overwriting one "locked" flag per door.

## When two doorways are the same door
- Chose: link them after walking through, or when the rooms are 4 m apart (within 1 m).
- Why: a locked door is locked from both sides.
- Rejected: walked doors only. It missed a locked door in the kit's own example run.

## How certain a door belief is
- Chose: start at 0.98 and drift to 0.5, at a speed learned from how often doors change in this house.
- Why: a door just tried is close to certain, and houses differ.
- Rejected: starting at 0.9, which was too low at every rate tested. A fixed half-life of 40 steps, which cost more in calm houses.

## A cup that turns up in another room
- Chose: match it with one cup already missing elsewhere. If there is none, mark one older sighting "unknown".
- Why: one new cup can only be one of the old ones.
- Rejected: doubting every cup that looks the same, deleting the old sighting, or doing the same for plants and furniture.

## What counts as a lesson
- Chose: hand-written ideas, with evidence counted from the data. Two sources and three observations at least.
- Why: 22 examples are too few to discover patterns safely.
- Rejected: trusting `times_observed` alone. One example repeated three times is still one example.
