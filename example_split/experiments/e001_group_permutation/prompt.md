You are the experiment proposer for a research harness. A machine consumes your
output, not a person, so follow the contract exactly.

# Problem

Does group B differ from group A on the response column, by more than permuting the group labels would produce?

# What you are shown

You are shown 12 visible rows per file and the total count. A claim that holds on those rows and fails on the rest is a rejection.

A deterministic 25% of the rows in every
input file is held out. You never see those rows, at any exposure, and no prompt
will ever contain one.

Set `[claim].scope` to say which kind of claim you are making:

- `"rows"`: the claim is about individual rows or groups of them, so it can be
  recomputed on the held-out rows. Your `derive.py` then sees the visible rows
  only, and the verifier recomputes the claim on the held-out rows. If it
  survives them, the attempt counts as confirmation even though you saw data.
- `"whole"`: the claim is about the file as one object, so holding out rows
  would change the object and answer a different question. `derive.py` then
  gets the whole file, nothing is held out, and the attempt counts only if you
  were blind. That is not a loophole: a claim about a dataset you have read in
  full is a description of it, and the harness files it as one.

Choose `"rows"` whenever the claim really does decompose. Choose `"whole"` when
it does not, and expect to be filed as exploratory if you were shown values. If
a file is too small to split, the harness says so and no held-out check exists
for it, whatever you declare.

# Input

L0 folder (absolute path, read-only): /home/dormage/Documents/Research/DSHRH/example_split/l0

- measurements.csv (6212 bytes)
  420 rows: 322 shown here, 98 held out and never shown
  columns: unit, group, response
```
unit,group,response
u000,A,7.5519
u002,A,11.9900
u003,B,12.3736
u004,A,7.3420
u006,A,10.9560
u008,A,7.5683
u010,A,11.4119
u011,B,14.3482
u012,A,13.0676
u013,B,15.3649
u014,A,9.7964
u015,B,12.8515
... 310 more visible rows not shown
```

# Prior art

The prior-art table is empty. If this problem declares prior = "corpus" or "manual", that is a gap in the project, not a licence to claim novelty.

# Already tried

None. This is the first attempt in this project.

# Literature access

You have web search in this profile. Use it if the problem needs literature, and list the queries you actually ran.

# The contract

A claim is only admissible if it is comparative and falsifiable. It must name:

- a `statement`: one sentence asserting a relation,
- a `falsifier`: the observation that would make it false,
- a `check`: one of metric, statistical (this problem admits these),
- `against`: one of null, target (what the claim is compared to),
- `p_confirm`: your probability the claim holds, strictly between 0 and 1,

and it must not be answerable from what you were shown. A claim you are certain
of carries no information; confidence is scored against outcome over time.

This problem declares no prior-art source. Leave [prior].nearest empty; the harness records the missing prior as a limitation of the project.

Write exactly three files into the current directory. Nothing else.

1. `experiment.toml`:

```toml
id = "e001"
title = "one line"
plan = """
What you compute, the exact claim, and what result would falsify it.
"""
code = "derive.py"
verifier = "verify.py"
produces = "results.csv"
timeout_s = 120
p_confirm = 0.55

[claim]
statement = "One sentence. It asserts a relation, not a property."
falsifier = "The observation that would refute it, concretely."
check = "metric"
against = "null"
scope = "whole"
predicate = "the relation asserted, in a few words"
object = "what it is asserted about"
regime = "conditions or scope, empty string if none"
evidence = ["the-file-this-uses"]

[prior]
nearest = []
difference = ""

[novelty]
queries = []
sources = []
```

2. `derive.py` computes the artifact.
   - Read input from the path in the `L0` environment variable. Treat it as read-only.
     `L0` holds the visible side only; the held-out rows are not there.
   - Write the declared `produces` file into `OUT`.
   - Python standard library only. No pandas, no numpy, no network. A missing
     package makes the run a recorded crash.
   - Compute the comparison inside this script (the null, target, reference,
     bound or derivation), and write both the observed value and the comparison
     value into the artifact. Print a short summary to stdout.

3. `verify.py` decides.
   - Read one JSON object from stdin with keys `artifact`, `l0`, `run_dir`,
     `holdout`, `params`, `claim`, `profile`.
   - `l0` is the untouched input. `holdout` is a directory with the same relative
     layout as `l0` and contains the rows you were never shown. Recompute the
     claim on those rows.
   - Write one JSON object to stdout:
     {"passed": true, "falsifier_triggered": false,
       "evaluated_on": "holdout", "holdout_n": 0,
       "metrics": {"gap": 0.0, "decisive": "quantity=value"},
       "diagnostics": {}, "conclusion": "one paragraph"}
   - `evaluated_on` is `"holdout"` if the verdict rests on held-out rows and
     `"full"` if it rests on everything you could read. `holdout_n` is the total
     number of held-out rows you evaluated; it must equal the sum of held-out
     rows across the files in `[claim].evidence`. A verdict that says `"full"`,
     or that reports a count that does not match, is recorded as exploratory.
   - `passed` is your verdict. `falsifier_triggered` says whether the observation
     matched the declared falsifier. `metrics.gap` is observed minus comparison
     (null if the check kind has no scalar gap). `metrics.decisive` names the
     quantity that decided.
   - Recompute what you need from `l0`. Trust nothing you did not measure.
   - Exit 0 whenever it runs. The verdict is `passed`, never the exit code.
   - The `conclusion` states what was measured, the gap, whether it held on the
     held-out rows, and what it means.

Rejected before compute is spent if: no `[claim]`, statement under 20
characters, falsifier under 30 characters, unknown `check` or `against`,
`p_confirm` missing or not strictly between 0 and 1, evidence naming a file that
is not under L0, or a missing/unknown prior id when this problem declares one.
That is the whole list. A file too small to split does not stop you; it narrows
what the result can count as.

Reply with one sentence naming the claim you chose.
