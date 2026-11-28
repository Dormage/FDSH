# Digest

**Question.** Does group B differ from group A on the response column, by more
than permuting the group labels would produce?

**Adjudication.** metric, statistical checks against null, target; prior art none; holdout 25% of every file.

## What holds

- `exp-0001` **Group B mean response exceeds group A beyond label permutation** — passed, holdout, gap +2.375  (the same claim also as `exp-0002`, `exp-0003`)
  - decisive: one_sided_permutation_p=4.99975e-05
  - counted once: 3 attempts assert this sentence

## Where this is thin

- This project declares no prior art, so novelty is unverified by construction and every claim inherits that.
- No derivation edges: no claim here was built on another's artifact.

## The record

- 3 attempts, 3 passed, 0 rejected, 0 crashed, 0 reproduction(s), 0 retracted; 1 distinct claim(s) among the passes.
- mean Brier over resolved attempts: 0.001 (0 is a perfect forecaster, 0.25 a coin at p=0.5).
- full record: `reports/report.md`; integrity: `lab audit`.
