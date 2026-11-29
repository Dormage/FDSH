# Reviewing the 2026-11-29 failure handoff

This note evaluates the operator's report of approximately 30 unsuccessful
rounds. The original private programs, gateway logs and fungal inputs were not
available to the repository maintainer. Counts and endpoint measurements below
remain operator-reported. The report is useful diagnostic evidence, but some of
its conclusions are stronger than the observations support.

## Separate three resource problems

The report describes three different limits:

1. **Input context:** the task, protocol, source and previous findings sent to
   the model.
2. **Generated output:** reasoning plus the final answer, according to the
   served endpoint's accounting.
3. **Transport and elapsed time:** whether the client receives a complete
   response before a client, proxy or upstream timeout.

Streaming addresses delivery during a long generation. It does not itself bound
reasoning or make an incomplete answer valid. Reducing source size addresses
reviewability and input size. It may also reduce the work a reviewer attempts,
but it is not a guarantee that reasoning will terminate. Structuring a review
into finite, separately recorded obligations addresses how much the model is
asked to resolve in one response. Each layer needs its own evidence and stop
condition.

The handoff's claim that every model call uses `discovery.ModelClient` is also
too broad. Direct planning and implementation-review calls use that client.
DSH authoring and the optional required contribution critic in `lab.review_claim`
use DSH's own profile and invocation path. A direct-client streaming or reasoning
setting does not establish how those separate DSH calls are configured.

| Reported observation | Supported conclusion | What remains unestablished |
| --- | --- | --- |
| Repeated `finish_reason=length`, with much reasoning and little final content | Those responses exhausted their output allowance before producing a usable answer. | That every failure has this cause, or that reducing task scope can never help. |
| Empty nginx 502 responses after roughly 311–327 seconds; later streamed calls complete | A proxy/upstream timeout is a strong explanation, and streaming worked in the reported probes. | The precise nginx failure path without its error/upstream logs; an empty 502 and timing alone are not definitive proof. |
| A near-empty streamed request accepts `max_tokens` above 196,608 | The endpoint did not immediately reject those requested values in those probes. | That the same budget is usable with the real prompt, that the server honors the whole allowance, or that a short answer tests maximum output capacity. |
| Disabling thinking produces an answer quickly | The thinking path materially affects this diagnostic's cost and completion. | That disabling reasoning is an acceptable research workflow. The operator explicitly rejected it. |
| Compaction reduces scripts to 21–36 kB | The source-size intervention solved the reported source-budget failure. | That every remaining request is sufficiently scoped or scientifically correct. |

The client-side 196,608 ceiling was an operator-safety policy, not verified
provider capacity. It should be described that way. The reported 326,000-token
window also comes from a local profile/comment, not a demonstrated long-request
capacity test. Input and requested output must be accounted for together when
the provider shares a context window. Even the arithmetic is only provisional
without the provider's tokenizer and actual usage: a 35,000-token input plus a
327,680-token requested output exceeds 326,000, whereas a short successful
response may use far less than its requested allowance.

The practical response is to preserve reasoning and make reviewer tasks finite,
with explicit coverage and independently retained results. Raising a limit or
adding six retries to the same expensive request cannot substitute for that
structure. An interrupted stream is not a completed response, and an ambiguous
timeout must not silently replay work that may still be running upstream.

## Preserve review obligations instead of discarding them

The carried-finding repair error needs a precise software fix. The repository's
[schema guard](../../discovery_contracts.py) already has partial support for
schema-declared identity fields; malformed or missing identities and reordered
arrays must be handled consistently. Stable identified entries must retain
their valid values while missing or invalid entries are repaired.

The guard should not be disabled for reviewers. Their decisions gate adoption
and execution, so a repaired answer that silently changes a prior `unresolved`
finding to `resolved` can change what code is allowed to run. Array order is not
scientific identity, but a valid finding decision is meaningful state.

Likewise, giving a reviewer only 12 of 40 carried findings cannot establish that
all 40 have been resolved. Batching is acceptable when the full original
obligation set is recorded, every item is assigned, and the merged result
accounts for every required identity. A missing, truncated or contradictory
batch must remain incomplete. Three simultaneous contexts remain three views
from the same underlying model; agreement is review coverage, not independent
scientific replication.

## Make gates informative without removing them

The [lab gate](../../lab) already distinguishes discovery from declared
replication, negative control and measurement validation/audit. Its review
prompt explicitly allows a necessary diagnostic with an expected result.
The report alone does not establish that the model received the right purpose,
or that every `trivial` judgment violated that distinction. The actual prompt,
specification and review are needed to assess each rejection.

One deterministic message was wrong: after any negative contribution review,
the code said that a claim a specialist would expect was not worth a run. That
overgeneralized a discovery criterion to diagnostics. The revised message keeps
the rejection, preserves the critic's reason, and supplies a purpose-aware
remedy. A diagnostic should identify the uncertainty it checks and the reason
its verification is independent; it should not invent surprise to satisfy a
novelty gate.

Proposals now retain structured `gate_remedies` beside their original
`problems`. Each remedy identifies the relevant problem indices, the scientific
purpose, a proposed response and the fact that it grants no automatic retry or
execution. Optional critic advice is marked separately as `reviewer_next_step`.
The next authoring prompt includes recorded refusal remedies. A changed
hypothesis, purpose, input definition or decision rule still needs review as a
new protocol.

The offline citation workaround in the handoff should not be retained:

```python
if bad_sources and gate_claim.has_web:
    ...
```

Being offline does not make a malformed claimed source acceptable. URLs and
quoted text can already be present in the permitted corpus. When a genuine
publisher excerpt is unavailable, a curator's summary must not be attributed as
the publisher's words. The supplied corpus records that distinction.

An offline agent also does not have to manufacture a web-search report:
optional `[novelty].queries` and `sources` can be empty. It can use the validated
local `kc-*` prior-claim IDs and state how its question differs. Under the
existing rules, a valid local-corpus comparison can satisfy an offline
corpus-based literature check. This remains a bounded local check, not evidence
of worldwide novelty. `record` mode can retain unsupported declarations as
unverified; it cannot turn them into searches that happened.

## Treat input filtering as a scientific decision

The report changes the graph description from a nonexistent `metadata.edge_role`
selector to all exported edges, then applies an inoculum-connectivity filter.
Those are separate choices. If a protocol analyzes only components contacting a
dilated inoculum mask, the selector and its 50-pixel dilation must appear in the
frozen input definition or explicit registered procedure. A contract saying
"all edges" cannot silently mean "the subset surviving an extra filter."

Retaining a reported 98.12% of edges measures retention, not accuracy. Removing
components disconnected from the selected inoculum region cannot demonstrate
that false bridges inside retained components were removed. Conversely, a
disconnected component could reflect an extraction gap rather than debris.
Those alternatives need appropriate image evidence or a stated sensitivity
analysis. The filter's effect on the later statistic is an observable outcome;
passing a model's image-QC discussion is not independent ground truth.

For the proposed bridge-versus-cycle radial comparison, useful protocol questions
include whether the connectivity selection changes the target population,
whether label permutations respect the intended exchangeability assumptions,
and which independently acquired units support population inference. The actual
plate/colony provenance determines that last question. These are questions to
resolve with a concrete design, not a new blanket demand for biological flow or
growth measurements. A narrow structural association can be a valid exploratory
result without claiming a causal growth mechanism.

Uniform `active=false` invalidates an `active==true` selector when a nonempty
graph is required. It does not reveal the exporter's intended meaning for that
field. The harness should record the chosen graph definition and its provenance
instead of inventing semantics from a field name or changing selectors to get
through review.

## Preserve the study record during repair

The reproduction command's routine `lab init --force` should not become a
recovery step. Re-locking changed inputs cannot make an earlier round's frozen
eligibility facts or protocol binding apply to the new data. Preserve old
rounds, proposals, accepted and incomplete calls, input hashes and exposure
history. An intentional data correction belongs to a new recorded input version
and protocol where appropriate.

Finally, distinguish a **numeric verdict** from an **execution metadata file**.
`execution.json` can validly record `tested=false` and an implementation stop.
Its existence alone does not prove an experiment ran; its absence alone does
not establish that no execution occurred. The attempt ledger, adopted/source snapshots and
independent verifier record determine what was actually tested. The operator
reports no numeric fungal result so far, and this handoff supplies none.

A useful next run should make separately checkable progress: complete and
bounded review obligations, preserved negative findings, source/data bindings,
one recorded execution when eligible, and an independently computed result.
Infrastructure success, valid JSON and model agreement should remain distinct
from scientific validity or field-level impact.
