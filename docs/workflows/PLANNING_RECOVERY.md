# Finish a small planning job before expanding the research program

New planning rounds request one complete next experiment. The proposer, skeptic
and measurement auditor still have independent contexts and may run concurrently,
within the endpoint's three-call limit. Alternative explanations belong in the
registered comparison; the proposer no longer has to invent three complete
protocols before any calculation can happen.

The default `decision_strategy = "obligations"` checks sufficiency in separate
work items and reduces their completed assessments in code. The final decision
does not require another model to reread the whole debate. See
[scalable decisions](SCALABLE_DECISIONS.md) for configuration and recovery of an
existing nested `adjudicator_decision_h1` failure.

The planning model describes an experiment. The generated implementation runs
under the registered local interpreter. The planning conversation's lack of a
shell is not evidence that Python, image processing or numerical computation is
unavailable. The recorded execution-environment manifest supplies those facts.

## What counts as sufficient

An exploratory computation is ready when its input membership, operation,
comparison, reported quantity and stopping rule are concrete enough to implement.
The review can block an ambiguity that changes that answer, a contradiction, or
a required observation that does not exist. Additional endpoints, publication
improvements and independent confirmation should be recorded as recommendations
unless this experiment's declared claim actually requires them.

Every original risk and carried control keeps its identity. A `protocol_defect`
assessment must specify affected fields and a concrete repair. A
`missing_observation` assessment must identify the observation, its necessity
for the declared answer and why named supplied evidence cannot provide or derive
it. An undefined computable object or a conditional simulation assumption does
not establish missing observations by itself. The typed ledger retains the
original labels and evidence while routing a correctable draft to amendment.

A control is satisfied by an executable procedure. Its eventual result may be
negative, unstable or inconclusive. Requiring a favorable control result before
allowing the computation to run would prevent testing the hypothesis.

Before execution, a scientific design amendment may correct a mistaken null,
baseline or numerical parameter. The record must retain its before/after values
and rationale. The question, prediction and falsifier remain explicit, and the
frozen input contract cannot be silently reinterpreted. After numerical outcomes
exist, changes must be treated as new research rather than pre-execution repair.

## Recover a completed output-length failure

The planner leaves reasoning enabled at the configured effort and budget. It
accepts no truncated answer. If the endpoint records a terminal
`finish_reason=length`, the harness can continue with smaller work items:

| Failed stage | Recovery work items |
| --- | --- |
| Proposer | Core claim; method and executable parameters; controls and stopping/replication details |
| Fresh obligation adjudication | Separate core checks, original risks and carried controls; deterministic reduction |
| Saved v2 adjudicator | Preserve original risk batches; a failed nested candidate decision opens separate obligation checks |
| Atomic task or interrupted schema repair | Durable continuation of the same work item, preserving valid completed fields |

Each work item has its own exact schema, request, response and acceptance receipt.
The complete original context remains available. Earlier claim fields cannot be
replaced by a later work item. The assembled document is checked against the full
response contract and scientific validator before it can select an experiment.

`planning_tasks/` records the triggering transcript hashes, task partitions and
merged outputs. On resume, the harness reuses completed work items and does not
repeat the original oversized call. Changing the context, response contract or
triggering transcript invalidates that recovery rather than silently borrowing
an answer from a different task.

There is no default request-count ceiling on continuation of a work item.
`research.task_continuation_limit`, when supplied, provides a nonnegative
per-invocation allowance for new continuation requests. Reaching it records an
operational pause. Raising or removing it permits the same saved work to
continue; it does not relax scientific requirements. A continuation carries at
most the latest 12,000 characters of unfinished reasoning/content by default,
labelled as unverified scratch, while complete transcripts remain on disk.

A timeout or an interrupted stream is different: the server may still be
computing. No automatic second inference is launched for those failures. Check
the endpoint's actual running work before explicit transport recovery. A length
failure during a schema-repair call also retains the earlier valid scientific
commitments; it cannot authorize a fresh proposal that discards them.

## Interpret the reasoning-token evidence carefully

Completion tokens equal to reasoning tokens, with empty content, establish that
the server returned no usable answer. They do not prove why a different request
later stopped after fewer tokens. Repeated model requests may have different
trajectories, and the served model may interpret budgets differently. Keep usage,
finish reason, request settings and raw responses together. Task decomposition
addresses workload without assuming that a larger token ceiling or disabled
reasoning is the only solution.

Existing rounds retain their saved planning version. New prompt wording must not
silently alter an already checkpointed task's identity.

## Resume the existing round

```bash
python3 discovery.py status --project /absolute/path/study --round ROUND_ID
python3 discovery.py resume --project /absolute/path/study --round ROUND_ID \
  --dsh-profile headless --timeout 900 --execute
```

`status` is read-only. `resume` makes planning calls even without `--execute`;
the flag also permits implementation/execution after a sufficient protocol is
frozen. Keep frozen inputs and model identity/temperature/reasoning unchanged.
An old v2 nested length failure can continue without redoing accepted proposal
or risk work. Finalized rounds with `round.json` are not rewritten; a scientific
revision after finalization belongs in a new round.

Explicit `planning_mode = "legacy"` retains the pre-v2 planner rather than
activating these new single-experiment decisions. For a failure after a numerical
verdict was already saved, use
[`resume-interpretation`](SCALABLE_DECISIONS.md#resume-interpretation-after-numerical-execution)
to continue interpretation without executing the experiment again.
