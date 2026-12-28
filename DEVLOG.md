# Development log

## 2026-12-29
- Did: retrieval, door history, conflicts, lessons, then a test script with a simulator check. Second pass added synonyms, linking doors by position, doubt about moved cups, and ageing. Third pass added counting, stricter matching, and learning how fast doors go out of date.
- Broke: a garage with a doorway matched hallway examples. Ageing made door confidence worse until the starting value went up from 0.9 to 0.98. A relative cut-off lost relevant examples, and ignoring doorways broke a kit case.
- Next: rank by mission first when the mission isn't about finding something.
