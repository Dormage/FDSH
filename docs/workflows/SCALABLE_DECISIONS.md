# Finish decisions across durable work items

Fresh single-experiment rounds assess each scientific obligation separately and
combine the completed assessments in code. There is no final model call asked
to reconsider the entire debate and produce one go/no-go vote. A completed
output-length failure continues through additional checkpointed requests.

This release also recovers the saved v2 planning path that stopped inside
`adjudicator_decision_h1`, after the proposal and risk assessments had finished.
Original requests, responses, protocols and accepted work remain unchanged.

## Configuration

Merge these entries into the existing tables in `discovery.toml`:

```toml
[model]
max_parallel = 3

[research]
planning_mode = "single"
decision_strategy = "obligations"
# Optional operator pause after this many new continuation requests per work item:
# task_continuation_limit = 8
```

Omitting `task_continuation_limit` imposes no request-count ceiling on a work
item's continuation chain. Setting it to a nonnegative integer supplies a
per-invocation allowance; `0` permits initial requests and saved work reuse but
pauses before a new continuation request. A pause retains the work. Remove or
increase the allowance and resume the same stage to continue. It is operational
configuration, not a scientific decision or permission to change a protocol.

The endpoint's per-request token/context limits still apply. Keep its verified
model ID, reasoning policy, streaming configuration and context declarations.
The harness preserves reasoning and uses more requests when a completed request
has no valid final answer. An unlimited continuation count does not guarantee
that a model will converge or make the computation free.

The shared endpoint pool admits at most three inferences. Initial planning
roles, independent decision obligations and implementation review tasks use
those slots when their dependencies permit. Successors of the same task wait
for its terminal response. This pool cannot control unrelated model clients or
prove that a gateway has stopped upstream work.

## What is decided

Each candidate has seven core checks: claim scope, input availability, method,
comparator, decision rule, inference and execution. Original fatal risks,
required controls and carried amendment controls receive their own identified
assessments as well. Every obligation remains in the ledger.

Each assessment names supplied evidence and chooses a typed disposition:

| Disposition | Required account | Effect |
| --- | --- | --- |
| `satisfied` | Explain how the current protocol satisfies the obligation. | Permits progress for this obligation. |
| `protocol_defect` | Name affected protocol fields and a concrete repair. | Routes the draft to amendment. |
| `missing_observation` | Name the absent observation, explain why the declared answer needs it, and why named supplied inputs cannot provide or derive it. | Records a genuine data requirement. |
| `reject_claim` | Explain why the current formulation should be rejected. | Rejects that formulation before execution. |
| `recommendation` | Explain the optional improvement; declare that it is unnecessary for the stated answer. | Retained without blocking. |

An undefined mask, baseline, denominator, algorithm or simulated assumption can
be a protocol defect. Calling it “missing data” does not establish an absent
observation. Conversely, an empirical claim about flow or growth can require
measurements absent from static graphs. A conditional model calculation must
state that scope explicitly. These distinctions are assessed against the frozen
protocol and evidence; there is no keyword rule that silently approves a claim.

Code reduces the complete set in this order: reject the formulation if any
required assessment rejects it; otherwise require new observations if any are
established; otherwise revise remaining protocol defects; otherwise advance.
All findings remain recorded even when a higher-priority outcome determines the
next action. Original legacy risk responses are preserved, with effective typed
dispositions recorded separately. A final numerical verdict still comes from
the registered execution and verification procedure.

## What survives a long response

A terminal `finish_reason=length` is recorded as unfinished work, including its
usage and response hash. It never supplies an accepted scientific result. The
next request receives the same task evidence and a bounded tail of the latest
unfinished reasoning/content: at most 12,000 characters by default, explicitly
labelled `unverified_scratch_not_evidence`. The full original response remains
on disk. Earlier valid completed fields remain binding during field repair;
continuation cannot rewrite them while fixing another field.

Known broad tasks split into their existing smaller obligations. An atomic task
can continue across further requests as well, including an interrupted schema
repair. The continuation chain is checked before a new request is dispatched.
Completed compatible work is reused. `planning_tasks/decisions/` records each
obligation plan, sources and reduction; `planning_tasks/continuations/` records
continuation and field-repair receipts alongside the original `calls/` files.

A missing terminal response, interrupted stream or timeout has an ambiguous
backend outcome. The harness does not launch an automatic duplicate. Establish
that endpoint work stopped before explicit transport recovery. Streaming keeps
transport active; it does not turn an interrupted answer into evidence.

An operational continuation-allowance pause lets already-sent peer replies finish
and checkpoint. Local cancellation is different: it prevents new continuations
and interrupts already-open response sockets. A request still waiting for HTTP
headers may wait until its configured HTTP timeout. Local cancellation alone
does not establish that the remote endpoint is idle.

## Resume the failed Q5 planning stage

From the updated harness checkout, inspect the saved round first:

```bash
python3 discovery.py status --project /absolute/path/study --round FAILED_Q5_ROUND
```

Keep the frozen brief, inputs, images, model identity, temperature and reasoning
settings unchanged. Then resume the existing round:

```bash
python3 discovery.py resume --project /absolute/path/study --round FAILED_Q5_ROUND \
  --dsh-profile headless --timeout 900 --execute
```

`resume` performs planning inference even without `--execute`; that flag also
authorizes implementation and numerical execution once the protocol passes its
gates. Use `status` for a read-only planning inspection.

Saved v2 rounds retain their original planning strategy and prompt identities.
A terminal length failure in their nested candidate-decision stage now opens
separate obligation checks, preserving the completed proposal and risk work.
Changing `decision_strategy` in the current config does not rewrite saved
settings. A completed `round.json`, including a finalized `needs_new_data`
outcome, is not retroactively relabelled by this recovery. Revised science from
a finalized round belongs in a new draft/round with the earlier evidence kept.

Explicit `planning_mode = "legacy"` preserves the pre-v2 multi-candidate
planner; it does not activate the new obligation workflow. Use `single` for new
rounds. `decision_strategy = "legacy"` within v2 retains the older decision path
for compatibility, including its completed-failure recovery.

## Resume interpretation after numerical execution

An interpretation failure does not invalidate or repeat a recorded calculation.
Inspect the recoverable stage without inference or writes:

```bash
python3 discovery.py resume-interpretation --project /absolute/path/study --round ROUND_ID
```

Continue only model interpretation explicitly:

```bash
python3 discovery.py resume-interpretation --project /absolute/path/study --round ROUND_ID --execute
```

Both commands support `--config /path/to/discovery.toml`. Recovery verifies the
frozen protocol/inputs, pending receipt when present, terminal lab verdict,
sealed source, numerical artifacts and exact model task chain. Existing
diagnostic snapshots must match their recorded hashes. An accepted postmortem
uses no further model calls. A complete response saved before acceptance can
be finalized without new inference. No proposal, adoption or numerical run is
performed by this command.

Use [`resume-review`](BOUNDED_REVIEW.md#checkpoints-and-continuation) when the
failure is still in implementation review. Its saved workflow/task/finding and
explicit resume allowances are separate from the per-work-item continuation
allowance above. Authoring, compaction and design-amendment allowances also
remain explicit; continuing a model answer does not grant a new numerical trial.

## Validation scope

Tests exercise scripted local HTTP responses, saved length failures, task
continuation, exact obligation coverage, protocol-defect classification and
interpretation recovery after an actually executed negative arithmetic fixture.
They check that accepted work and numerical artifacts survive recovery. They
do not establish the private endpoint's behavior, resolve the real Q5 protocol,
or supply a fungal scientific result.
