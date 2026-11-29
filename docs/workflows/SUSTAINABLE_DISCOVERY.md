# Recover useful research from operational failures

The November 29 handoff exposed several harness defects: three full proposals in
one planning call, no planning decomposition after completed length failures,
an atomic reviewer penalized for reporting more defects, incomplete resume
eligibility checks, frozen draft implementation choices, and an inaccurate
description of the execution environment. These are operational failures, not
negative fungal results.

The update makes useful exploratory computation an explicit supported outcome.
It retains the distinction between an untested idea, a completed negative result,
a conditional simulation, an implementation failure and genuinely missing data.

## What changes

| Failure | New behavior |
| --- | --- |
| Proposer must write three full protocols | New rounds request one complete next experiment. Proposer, skeptic and measurement auditor still run with up to three concurrent calls. |
| Completed length response has no usable content | Preserve the response, usage and reasoning configuration; split proposer into claim/method/controls or adjudicator into risk batches/decision. Checkpoint each completed part. |
| Atomic review honestly sets `more_findings=true` | Preserve all findings, set `review_complete=false`, and send the implementation for revision. An incomplete review cannot approve execution. |
| Read-only resume says eligible, execution discovers changed task contract | Validate all saved task contracts, sources, schemas and evidence before consuming a resume grant or sending any inference. |
| Local finding allowance changed from three to eight | Recognize the exact historical allowance-only difference and replay the saved request. Semantic changes still fail the read-only check. |
| Draft null or baseline is defective | Correct it before numerical execution, record the changes, and recheck the carried controls. Keep the scientific question, prediction, falsifier and declared inputs. |
| Each review invents another prerequisite | Request all concrete blockers together, distinguish optional improvements, and use a declared amendment allowance: two by default, then an explicit terminal status. |
| Empty declared package list interpreted as no installed libraries | Inspect the selected interpreter's distributions and common module availability. Requirements and observed inventory are separate. |
| Five-hour computation rejected by a built-in two-hour rule | New protocols accept a positive finite runtime. An optional operator ceiling remains available. Numerical deadlines are independent of model HTTP timeouts. |
| No visible progress or orphan CPU overlap | Expose inference/stage progress, live numerical logs, managed submit/status/cancel commands and process-group cleanup. Foreground and background work share the project lock. |
| An operational resume allowance is exhausted | Explicit `--additional-resumes N` extends only continuation work and records the grant. It does not reset sources, findings, protocol or numerical attempts. |

The server reporting `completion_tokens == reasoning_tokens` with empty content
proves that no answer was emitted. It does not establish why a later request
finished after fewer tokens. The recorded Q7 request at a 262,144 ceiling finished
with 20,031 completion tokens, including 18,270 reasoning tokens. This update
therefore preserves operator settings and addresses work decomposition; it does
not claim that disabling reasoning or continually raising token ceilings is the
solution.

## Update without losing the local allowance edit

An existing worktree may contain the local three-to-eight finding allowance
change. A separate checkout preserves it and keeps earlier transcripts intact:

```bash
git -C /home/dormage/Documents/Research/FDSH-work fetch origin
git -C /home/dormage/Documents/Research/FDSH-work worktree add --detach \
  /home/dormage/Documents/Research/FDSH-sustainable \
  origin/fix/sustainable-discovery

harness_dir=/home/dormage/Documents/Research/FDSH-sustainable
study_dir=/home/dormage/Documents/Research/FungiDSH/study
python_bin=/home/dormage/Documents/Research/FungiDSH/.venv/bin/python
```

Use the new harness path for the following commands. This does not alter the
original worktree or copy the study's data. After the PR is merged, `origin/main`
can be used for the new checkout instead.

## Check capabilities and pending work

```bash
"$python_bin" "$harness_dir/discovery.py" check \
  --project "$study_dir" --packet "$study_dir/packet_qc/packet.json" --execute

"$python_bin" "$harness_dir/discovery.py" status --project "$study_dir"
```

Ensure the existing `problem.toml` selects the intended environment:

```toml
[execution]
python = "/home/dormage/Documents/Research/FungiDSH/.venv/bin/python"
packages = ["numpy", "scipy", "Pillow", "scikit-image", "tifffile"]
```

Edit an existing `[execution]` table rather than adding a duplicate. This list
declares requirements; other installed packages remain usable. Inspection reads
distribution metadata and discovers modules without importing the scientific
libraries or installing anything. It establishes availability, not that a
particular analysis has passed its tests.

`status` reads progress without acquiring the running round's lock. A dead local
process or an interrupted stream does not establish that the remote server is
idle. Inspect the server before explicitly retrying an ambiguous transport loss.
Completed terminal length responses can be decomposed automatically because the
endpoint has returned a definite completion.

## Resume the saved Q5 implementation review

First inspect compatibility; this performs no inference or numerical trial:

```bash
"$python_bin" "$harness_dir/discovery.py" resume-review \
  --project "$study_dir" --round r20261129T180552-71102399
```

If eligible, run the same command with `--execute`. Completed valid work items
are retained. The exact original finding-count instruction may be replayed even
when the installed harness once changed its allowance from three to eight.
Original evidence is never rewritten to fit the new code.

If previous failed resumes consumed the declared allowance, inspect and then
grant one additional operational continuation explicitly:

```bash
"$python_bin" "$harness_dir/discovery.py" resume-review \
  --project "$study_dir" --round r20261129T180552-71102399 \
  --additional-resumes 1

"$python_bin" "$harness_dir/discovery.py" resume-review \
  --project "$study_dir" --round r20261129T180552-71102399 \
  --additional-resumes 1 --execute
```

The first command does not create the grant. The executing command writes an
immutable extension receipt and consumes the normal continuation record. If it
stops again, unused allowance persists; do not keep supplying the flag merely to
poll. Changed source bytes, scientific commitments or incompatible evidence are
reported before inference. A previous continuation with no terminal receipt
requires inspection rather than an automatic duplicate launch.

This recovers review work; it does not guarantee that the old protocol is valid.
If its null or estimand itself needs correction, create a new draft with that
change. A frozen implementation repair cannot rewrite the experiment it is
supposed to implement.

## Configure new rounds

Existing model budgets can remain: the update neither disables reasoning nor
requires the review budget to equal the planning budget. Modify the existing
`[research]` table as appropriate:

```toml
[research]
planning_mode = "single"
implementation_review = "bounded"
max_design_revisions = 2
max_implementation_revisions = 1
max_implementation_compactions = 1
# max_runtime_seconds = 18000  # optional ceiling per numerical stage
```

These revision allowances are finite defaults, not hard upper bounds. Operator
values must be nonnegative integers and are recorded before work starts. A run
does not silently increase them. Existing saved rounds retain their original
planning version and scientific commitments, even if the project configuration
now requests the new behavior.

A new pre-execution amendment may correct the Q5 candidate-maximum null and
register eligibility and denominator reporting. It may define a support region
or mask computed from supplied images. It cannot invent an uncollected growth
trajectory, resource measurement or physiological observation.

`needs_protocol_revision` means the proposed computation still has a concrete
unresolved definition or implementation choice. `needs_new_data` means a
required observation is unavailable; campaigns stop there instead of repeatedly
asking for another protocol on unchanged data. Neither is a biological verdict.

The reported full-resolution P1 null result is completed work. This update does
not justify rerunning it until it becomes positive. The Q2 terminal-orientation
resolution issue likewise remains a measurement limitation, not an execution
permission problem.

## Run a registered long computation

An already adopted experiment can run as a managed background job:

```bash
"$python_bin" "$harness_dir/lab" --project "$study_dir" \
  submit experiments/EXPERIMENT_NAME
"$python_bin" "$harness_dir/lab" --project "$study_dir" status JOB_ID
"$python_bin" "$harness_dir/lab" --project "$study_dir" cancel JOB_ID
```

Use the returned job ID; polling does not resubmit anything. Normal
`discovery.py round --execute` remains foreground orchestration and now forwards
live lab progress. Background submission is for a registered numerical
experiment, not an alternative route around discovery review. See
[local job execution](LOCAL_JOBS.md) for receipts, cancellation and logs.

## Validation scope

Regression tests exercise real local HTTP transport, generated-program handoff,
the actual lab CLI, independent numerical verification, checkpoint recovery,
long declared runtimes, visible output, cancellation and orphan detection.
Synthetic numerical fixtures retain their actual negative verdicts. The
researcher's private fungal data, saved server transcripts and endpoint are not
included in this repository; passing these tests is not a claim to have rerun
those private experiments or demonstrated a fungal discovery.
