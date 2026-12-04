# Translation run writes faulty values into ARB files

Status: open. Found 2026-12-04 in an uncommitted translation run on a Flutter project with 15 changed locale ARB files. The consumer project's pre-commit checks refused the output.

- 372 findings: a line break saved as the two characters backslash and `n`.
- About 211 findings: letters from the wrong script inside a value, plus 1 invented tag.
- 25 findings (a separate check): a word repeated back to back, and one value holding chat-style `**` commentary (Hindi, `zodiacSignAriesKeyword01`). Some repeats are valid wording (Hindi "Duck Duck Go").
- Hindi (199) and Urdu (101) had the most of the 583 findings in the first two groups.

Fix: validate each value before it is written. Turn a typed backslash-n into a real line break where the source has one. Reject and retry values with wrong-script letters, invented tags or chat commentary.
