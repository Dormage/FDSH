# Streaming and bounded implementation review

The November 29 handoff reports that source compaction now works, but long
review generations end at `finish_reason=length`, often with reasoning and no
JSON answer. Transport, task size and correctness are separate checks. Streaming
can keep a response connection active; it cannot make a truncated answer valid.
The harness does not disable reasoning and divides review into explicit work items.

## Configure the served endpoint

Merge these settings into the existing tables. Keep the deployment's actual
endpoint, model ID and API-key environment-variable name.

```toml
[model]
max_parallel = 3
stream = true
timeout_s = 900
stream_total_timeout_s = 3600
max_tokens = 32768
max_tokens_limit = 65536
schema_retries = 2
http_retries = 2

[model.review]
max_tokens = 65536
# Leave reasoning_effort unset to preserve the endpoint's default reasoning.

[research]
implementation_review = "bounded"
# task_continuation_limit = 8  # optional pause; omit for unlimited continuation requests per work item
max_design_revisions = 1
max_implementation_revisions = 1
max_implementation_compactions = 1
data_contract = "data_contract.json"

[research.review]
finding_batch_size = 3
max_tasks = 128
max_findings = 128
max_resumes = 2
```

The configuration above preserves the endpoint's default reasoning and reserves
65,536 output tokens per review request. Task decomposition and source-evidence
validation remain necessary at that budget: a larger allowance does not ensure
a faithful quotation. Explicit effort options must be supported by the served
endpoint; public API behavior alone does not establish private-gateway support.
The harness never automatically falls back to non-thinking mode. Remove the diagnostic `thinking=false` and
`chat_template_kwargs` settings; they are rejected rather than silently ignored.
Choose the effort setting before a new round. For `resume-review`, preserve the
original global and reviewer effort settings exactly, including whether they
were omitted; adding `"low"` later changes the frozen review configuration.

`timeout_s` is the socket/idle limit (1–3,600 seconds). The streaming total
deadline is separate (1–86,400 seconds). A stream can fail at either bound;
increasing the total deadline does not change an idle timeout. HTTP retries stay
at 0–2 for explicit 429/500/502/503 responses. An interrupted stream, read timeout
or 504 is not automatically repeated. A gateway response cannot prove that
upstream work stopped, so even bounded HTTP retries can duplicate backend work.

The former 196,608-token harness ceiling was not a measured server limit. Larger
operator ceilings now require declarations for the shared context. For example,
the reported private deployment can be configured as follows if the operator
has verified that deployment:

```toml
# In the existing [model] table:
max_tokens = 262144
max_tokens_limit = 262144
context_window_tokens = 326000
input_token_reserve = 60000
```

The declared output ceiling plus reserve must fit the declared context window.
The harness permits an operator ceiling up to 1,048,576; it does not assert that
any provider supports that value. The reserve is not a tokenizer measurement.
A short prompt accepted with a large maximum does not demonstrate that a large
prompt can actually generate that many tokens. Review overrides remain separate
from the global planning budget; a larger ceiling is not a reason to spend it
on every review item.

## What the reviewer does

New rounds default to `bounded`. The `whole` strategy remains available for
legacy behavior, and old frozen rounds retain their original strategy.

There are six initial work items, each with two explicit obligations:

| Role | Work items | Complete source supplied |
| --- | --- | --- |
| Protocol reviewer | Input/procedure fidelity; verifier decision/claim scope | Code or verifier, respectively |
| Algorithm reviewer | Derivation math/exact cases; reference math/result logic | Code or verifier, respectively |
| Verification reviewer | Independent endpoint/lineage; replication/null/selection scope | Both scripts |

Every item receives the selected frozen hypothesis, specification and declared
data contract/profile. It does not receive every unrelated hypothesis or the
full accumulated prose of all earlier reviews. The named scripts are complete,
hash-bound and subject to the existing 60,000-byte per-file source limit. Review
is divided by obligation, not by silently truncating source or removing
cross-file verification.

Each response accounts for its assigned obligations with source excerpts and
can name at most three concrete findings. `more_findings=true` explicitly
prevents that scope from being treated as complete. A multi-obligation task can
split into its fixed individual obligations; a carried-finding batch can split
into individual IDs. A received terminal `length` response can trigger the
same finite split. Its content is never accepted as a completed answer. An
atomic task that exhausts its generation budget now continues through durable
requests for that same obligation; reaching the final split no longer creates
an unrecoverable model-output failure. The source files and evidence checks
remain binding throughout the continuation.

There is no default count ceiling on these continuation requests. The optional
`research.task_continuation_limit` is a per-work-item, per-invocation allowance
for new continuation calls. Exhausting it pauses work with completed tasks
retained. It is separate from the frozen review task/finding policy and the
explicit `resume-review` grants below. The latest unfinished reasoning/content
contributes only a bounded, labelled unverified working note; it cannot establish
a finding or overwrite an earlier valid answer. The full response stays in the
transcript. See [durable task continuation](SCALABLE_DECISIONS.md#what-survives-a-long-response).

A complete atomic answer that discloses additional blockers is different from
an incomplete model response. Its concrete findings now produce an actionable
`revise` report with `review_complete=false` and named
`additional_findings_tasks`. The author can fix the known defects immediately;
review does not need to enumerate every defect in already incorrect code before
allowing that repair. All reported findings remain in the registry, and the
revised implementation receives the complete checklist and every carried ID.
Such a partial review can never authorize execution. A terminal `length` with
no complete answer still needs continuation because it supplies no trustworthy
review decision.

Carried findings are assigned in small batches to fresh contexts of their
original reviewer role. Every ID must be accounted for exactly once. There is
no top-12 selection or silent omission. Unresolved findings retain a veto, and
new findings remain reportable. The default registry holds 128 findings. An
operator can explicitly configure a larger finite integer allowance for the
registry, task count or resume count; the defaults are not universal ceilings.
The minimum task count is six to cover the initial checklist, the minimum
registry size is one, and zero resumes disables continuation. Carried-finding
batches remain limited to one through four IDs so individual calls stay small.
Exceeding a frozen allowance blocks execution with the task outputs
retained; it never discards inconvenient findings.

Up to three tasks run in each wave. After a transport or contract failure, no
new wave starts; completed peer replies remain saved. A normal continuation
allowance pause lets already-sent peers finish and checkpoint. Local cancellation
prevents further requests and may interrupt open streams; waiting for HTTP
headers can still take the configured timeout. A cancelled or timed-out client
does not establish remote endpoint idleness. One role's blocker cannot be
outvoted by the other roles.

## Checkpoints and continuation

Before reviewing a proposal, the round writes
`implementation_pending_<revision>.json`, binding the source/specification,
previous reviews, source-size and authoring receipts, used authoring/compaction
budgets, frozen inputs and ledger.
Each stage also retains:

- `implementation_tasks_<revision>/plan.json`: exact task census and policy.
- Individual accepted task responses, split receipts and durable continuation chains.
- `progress-*.json`: completed, split, failed and queued work items.
- The normal `calls/*.request.json`, response and acceptance receipts.

If a bounded review is interrupted, first check eligibility without inference:

```bash
python3 discovery.py resume-review --project /absolute/path/study --round ROUND_ID
```

Then continue it explicitly once the endpoint is idle:

```bash
python3 discovery.py resume-review --project /absolute/path/study --round ROUND_ID \
  --dsh-profile headless --timeout 900 --execute
```

Accepted task checkpoints are reused; failed/unstarted tasks continue. Planning
and the existing code authoring are not repeated. The original correctness and
compaction budgets remain spent. If review subsequently requires a code repair,
only the original remaining repair allowance applies. Adoption and execution
still require a completed review without blockers.

Eligibility now checks the exact task plan, every saved request and accepted
response, source evidence and split receipts before any inference or resume
grant is consumed. The `checkpoint_compatibility` inspection lists accepted and
pending tasks. A contract mismatch is therefore reported during the read-only
check rather than after a new model request.

The documented local edit changing the finding allowance from three to eight
does not require reauthoring. For an existing task, the harness can replay its
original instruction and findings-array allowance, preserving the original
request binding. Only this count and its corresponding array maximum can
differ; source bytes, protocol, obligations, evidence, all other schema fields,
model identity and scientific instructions must still match. This compatibility
rule does not treat arbitrary prompt edits as harmless or relabel an old answer
as having satisfied a new contract.

The default permits two explicit review continuations across the round. Each
grant is durable before inference. An operator can explicitly extend the saved
round's operational allowance. Inspect the additional allowance first:

```bash
python3 discovery.py resume-review --project /absolute/path/study --round ROUND_ID \
  --additional-resumes 2
```

This command verifies the existing checkpoints and reports the effective budget
without writing an extension or making an inference. To persist that allowance
and continue the same pending review:

```bash
python3 discovery.py resume-review --project /absolute/path/study --round ROUND_ID \
  --additional-resumes 2 --dsh-profile headless --timeout 900 --execute
```

The extension is saved before inference and remains available after an
interruption. Future resumes use its remaining allowance without repeating
`--additional-resumes`; supplying that option again grants further attempts.
The extension receipt binds to the original protocol. The original policy,
source hashes, accepted task contracts, numerical-trial history and spent
authoring budgets remain intact. A checkpoint incompatibility consumes no
extension and no resume attempt.

A prior grant without a terminal receipt,
changed evidence, new authoring, adoption or any execution evidence prevents
automatic continuation. A numerical trial is never retried by this command.
Source, context and earlier accepted findings must remain unchanged. The token
budget or streaming transport may be adjusted for a pending request, but the
model identity and declared reasoning effort remain fixed.

Runtime inspection measures installed distributions and available common
modules in the configured execution interpreter. Adding a distribution or
making an optional module available can preserve a pending review, provided
every previously measured package version remains unchanged, previously
available modules remain available, and the interpreter and declared
requirements retain their commitments. Changed measured versions fail the
preflight. Older manifests that recorded only declared requirements are
compared against that narrower observation; an empty requirement list is not
evidence of an empty environment. The original preflight remains saved, and
the resume receipt records the newly observed environment.

This continuation format applies to newly checkpointed bounded reviews. It does
not invent missing checkpoints for older locally modified runs. Preserve those
rounds and the uncommitted patch before updating; do not use `lab init --force`
as a recovery step. The separate `recover-implementation` command retains its
narrow legacy size-failure scope.

If review and numerical execution already finished, recover only interpretation
instead:

```bash
python3 discovery.py resume-interpretation --project /absolute/path/study --round ROUND_ID
python3 discovery.py resume-interpretation --project /absolute/path/study --round ROUND_ID --execute
```

The first command is read-only. The second verifies the recorded numerical
verdict, sealed protocol, artifacts and model transcripts before continuing
postmortem inference. It never repeats code authoring or a numerical attempt.
An ambiguous model request remains ineligible for automatic replay. See the
[interpretation recovery contract](SCALABLE_DECISIONS.md#resume-interpretation-after-numerical-execution).

### Source quotation failures

Fresh review stages now use numbered single-line evidence anchors. Existing v1
plans retain their exact original prompts and schemas so accepted tasks can be
reused. Safe formatting differences can be grounded deterministically; other
citation mismatches receive field-level diagnostics and a bounded citation-only
repair that preserves decisions and findings. See [source evidence and existing
round continuation](REVIEW_EVIDENCE.md) for the matching policy, evidence receipts
and the PR6 migration path.

## Streaming evidence

The SSE parser follows the [WHATWG framing rules](https://html.spec.whatwg.org/multipage/server-sent-events.html):
UTF-8, line endings, comments and multiline event data. A completed chat response
additionally needs a terminal finish reason and `[DONE]`. Usage can arrive on
the final choice or a separate usage-only frame. Tool calls, malformed frames,
identity changes and incomplete termination fail closed.

Wire, answer and reasoning budgets are separate: 64 MiB wire, 4 MiB answer,
4 MiB reasoning, and 256 KiB per frame. Stream progress receipts contain counts,
hashes and timing. Failed streams retain an explicitly incomplete partial
response; it is never an accepted answer. These measurements distinguish a
long reasoning trace, a missing final JSON object and a transport interruption.

The implementation uses more small calls than the legacy three-call review.
An initial review has six work items; carried batches and finite splits add
explicitly counted calls. Cached tasks add no inference on continuation.
Checkpointing improves recovery and narrows each task; it does not guarantee
that the model will find every defect or that every atomic task will finish.
