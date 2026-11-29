# Running an offline scientific discovery campaign

The goal is a loop that develops and tests explanations or algorithms, learns
from the outcomes, and chooses the next informative experiment. `discovery.py`
provides planning, retrieval, vision and evidence interpretation. The existing
`lab` spine provides code execution, numerical verdicts and a durable attempt
record. DSH remains the coding agent. The local model needs an OpenAI-compatible
chat-completions endpoint with image inputs; no web-search capability is needed.

The implemented workflow can produce a useful algorithm, a counterexample, a
failed hypothesis, a measurement correction or a promising biological candidate.
Scientific importance and independent confirmation remain separate questions.
Do not optimize the campaign for the number of positive p-values.

## What happens in a cycle

Three fresh contexts run concurrently: a proposer, a skeptic and a measurement
auditor. The proposer may invent a computational method or a discriminating
experiment. The skeptic searches for circular arguments and alternative
explanations. The measurement auditor receives actual image bytes when a visual
packet is supplied, and otherwise records that it has no image evidence.

A separate work item evaluates each core scientific obligation, original risk
and candidate-specific control. Up to three run concurrently. Code combines the
complete set into an advance, revision, missing-observation or rejection outcome;
there is no final model vote over the entire debate. A correctable protocol
defect must specify its repair. A data block must identify the actual absent
observation needed for the declared answer and account for the supplied evidence.
A measurement-validation experiment may directly investigate an uncertainty
that would invalidate a biological inference; synthetic algorithm tests can
proceed without pretending to validate microscopy. Only one candidate advances.
Its full scientific specification, executable parameters, scalar decision rule
and time budget are frozen before the coding agent works on it.

If that candidate has specific missing controls, the runner can ask for a
draft amendment and fresh obligation assessments before freezing, with two
amendments permitted by default. The reviser
must address every carried control explicitly; only the reviewer can judge its
resolution. Earlier proposals and reviews remain intact. A control may be
specifically inapplicable to the endpoint, but it cannot disappear from the
record. See [design revision](#resolve-specific-controls-before-execution).

With `--execute`, DSH writes the implementation and verifier. The companion
checks protocol identity, exact parameters, decision rule and time budget,
then checks that both complete scripts fit the declared source budget. The
default `bounded` review assigns six focused tasks to protocol, algorithm and
verification reviewers, in waves of up to three calls. Every task receives its
complete named scripts. All obligations and carried finding IDs must be
accounted for; a concrete blocking issue from any reviewer stops adoption.
Accepted tasks are checkpointed, and a completed length-limited response can
split a multi-obligation task into smaller tasks. Atomic tasks also continue
through durable requests without accepting their truncated answers. See
[bounded review and continuation](BOUNDED_REVIEW.md).

A `revise` decision can trigger one bounded code-repair pass: DSH receives the
previous authored files and exact feedback, writes a new proposal, and fresh
tasks review it. Earlier findings are assigned in small batches to their
original reviewer role, with every ID retained. The frozen scientific
specification stays unchanged.
An explicit protocol/data contradiction or `reject` requires a new protocol;
it is not repaired by changing code until a reviewer approves it.

Each script must fit **60,000 UTF-8 bytes**, including comments and whitespace.
The author sees this limit up front, with soft readability targets of about
400 code lines and 200 verifier lines. The line targets do not override the
frozen protocol or independent verification. Oversized output enters a separate
bounded compaction step before any reviewer sees it; sources are never silently
truncated. See [source size and compaction](#keep-generated-source-reviewable).

The DSH handoff uses stdin and a 96 KiB UTF-8 prompt budget; discovery supplies
the frozen task to `lab` through `--problem-file`. Bounded excerpts point to the
permitted input view and supporting context, with sizes and hashes recorded in
`prompt_budget.json`. Exposure remains unchanged. See [oversized prompt recovery](RECOVERY.md#recover-from-an-oversized-dsh-prompt-e2big).

An implementation that passes these checks is adopted and executed through
`lab`. A failed test stays in the record. A crash is an implementation failure,
not a scientific rejection. The result interpreter sees the recorded verdict,
bounded result artifacts, execution logs, source snapshots and declared
diagnostic images.

With `max_parallel = 3`, independent planning, decision and review work uses the
available inference slots:

| Stage | Inference schedule | Required result before proceeding |
| --- | --- | --- |
| Research planning | Proposer, skeptic and vision/measurement auditor run together, using up to three slots. | Validated plans, criticisms and image findings. |
| Adjudication | Seven core obligations plus original risks and controls, up to three calls at once; code reduces the results. | Every obligation accounted for and one eligible candidate. |
| Design revision, when needed | One amendment call followed by fresh obligation assessments; default maximum two amendments. | Explicit resolution of every carried control, with protected scientific commitments unchanged. |
| DSH authoring | One reserved slot while the coding agent writes the implementation and checker. | Code and an experiment specification bound to the frozen protocol. |
| Source compaction, when needed | One new DSH session before source review; default maximum one per round. | Complete readable scripts within the byte limit, with the specification and unresolved findings preserved. |
| Implementation review | Six core tasks, with up to three simultaneous calls; scope splits and durable continuation when needed. | All assigned checks complete, with no blocking issue or veto. |
| Code revision, when eligible | One new DSH session followed by six core tasks and small carried-finding batches; default maximum one revision. | Unchanged scientific specification and explicit resolution of every carried finding. |
| Numerical experiment | `lab` executes the code and verifier; no planning inference is needed for the calculation. | Recorded artifacts and an actual numerical verdict, or a recorded execution failure. |
| Interpretation | A subsequent work item, including declared diagnostic images; durable continuation if needed. | An evidence-grounded assessment and proposed next experiment. |

Lower values of `max_parallel` queue these calls within the configured cap.
Schema repairs use the same slots. Scheduling several review contexts increases
the coverage of the review; using the same model for all of them does not supply
independent scientific confirmation.

Before planning, an optional [data contract](DATA_CONTRACT.md) can enumerate
the development colonies, graph selector and explicit width-ID join. Its
deterministic profile exposes empty selectors, missing fields and undefined or
insufficient width coverage before authoring. It preserves the operator's
declared graph meaning and does not invent one from a field name.

## Resolve specific controls before execution

The planning brief states available observations and provenance. The protocol
states the actual control procedures, inputs and outputs. Adding a reviewer's
checklist to every future brief does not implement those controls.

The default is:

```toml
[research]
image_derived_graphs = true
planning_mode = "single"  # one complete next experiment
decision_strategy = "obligations"  # separate assessments, combined in code
implementation_review = "bounded"  # "whole" retains the legacy three-call review
max_design_revisions = 2  # pre-execution amendments; 0 disables
max_implementation_revisions = 1  # code repair after review; 0 disables
max_implementation_compactions = 1  # source-size repair before review; 0 disables
# max_runtime_seconds = 18000  # optional operator ceiling per numerical stage
```

An advanced candidate with missing controls, or a candidate explicitly marked
`revise` when none advances, may enter this stage. The typed obligation ledger
distinguishes a correctable definition or procedure from a required absent
observation. A mistaken availability flag can be corrected in a recorded draft
amendment when no missing observation is established; the old value remains in
the original proposal. Genuine data requirements and rejected formulations
remain stops. The runner nominates one candidate, assigns stable control IDs,
and retains newly identified controls across the bounded stages.

For a new draft, the reviser may correct the method, null/baseline, executable
parameters and decision definition before any numerical execution. It retains
the question, prediction, falsifier, declared inputs and their meaning. Every
changed field and control disposition is recorded. After the protocol is frozen,
implementation repair cannot change scientific commitments. Older saved rounds
retain their original amendment contract; updating the harness does not rewrite
their checkpoints. See [planning and sufficiency](PLANNING_RECOVERY.md).

The subsequent obligation assessments see the original critiques, amended
candidate and every carried control. Each control needs an explicit assessment tied to named
protocol fields. Clearing `missing_controls` alone cannot advance an unresolved
check. Missing evidence, an unhandled fatal risk, image-QC or graph-binding
problems, and an exhausted revision budget still prevent execution. Review
agreement assesses a design; it does not establish that its controls succeeded.

The round keeps `proposer.json` and `adjudication.json` unchanged, then adds
`protocol_reviser_01.json`, `control_adjudicator_01.json` and
`design_revision_01.json` when this stage runs. The final reviewed candidate and
adjudication appear in `round.json`. DSH and the implementation reviewers receive
the final control assessments with the frozen protocol.

The design budget and planning-policy text are frozen in `settings.json`.
Planning resume reuses accepted stage checkpoints and cannot increase that
round's budget. Old rounds without a design budget retain zero; completed rounds
are not reopened. Candidate-specific controls and reasons from older
`adjudication.json` files now enter later cycles' history automatically.

Static observations can support structural comparisons, declared graph models,
algorithm tests and uncertainty audits. Actual flow, causal growth or biological
damage-tolerance claims need their corresponding evidence. Sensitivity or
disagreement may be an informative outcome; a protocol need not promise stable
or favorable results to run. The [control-review note](../research/CONTROL_REVIEW.md)
and [example study brief](../research/examples/fungal_development_brief.md)
explain these distinctions for the reported fungal dataset.

To test DSH itself before spending research-planning calls, use the separate
[launch and tool-writing diagnostic](DSH_PROBE.md).

Later cycles receive earlier hypotheses, failures, numerical results and proposed
next tests. They may revise an algorithm or choose a different explanation, but
cannot rewrite an earlier protocol or turn the same adaptive trials into
independent confirmation. The model roles use the same underlying model and are
not independent replications. A fixed decision rule constrains how a returned
metric is classified; a trusted checker is still necessary to establish that
the metric was correctly computed.

## Keep generated source reviewable

The shared [source-budget module](../../discovery_budget.py) defines the
60,000-byte limit and the author instructions. Use straightforward functions
and declared libraries, avoid speculative frameworks and redundant wrappers,
and retain the checks required by the actual contract: ID joins, units, finite
values, coverage, stopping conditions and small exact cases. Do not minify code,
hide executable helpers outside the reviewed scripts, or remove independent
verification to fit.

`[research].max_implementation_compactions` defaults to 1 and accepts a nonnegative integer. It is
a total per-round budget, frozen separately from `max_implementation_revisions`.
A size failure consumes no source-review calls. If compaction is available, DSH
receives the exact sizes and overages plus the complete previous code, verifier,
specification and findings through a hash-bound `implementation_compaction`
context. The file handoff permits at most 512 KiB per file and 1 MiB in total;
larger contexts stop explicitly. The original proposal stays intact. Every
specification field except the code/verifier paths remains fixed, and earlier
review findings remain explicit obligations for the replacement's review tasks.

The runner records `implementation_size_00.json` and subsequent
`implementation_size_<revision>_compaction_<count>.json` receipts, with two-digit
indices, full hashes, byte and line counts, and per-file overages. Compaction
does not reset the correctness-revision budget or authorize another vote on
previously reviewed unchanged code. If size recovery cannot proceed, the round
records `execution.json` with `tested: false`, `source_budget` and a
`repair_stop_reason`, plus a deterministic postmortem without another model call.
This is an authoring failure, not a test of the hypothesis.

For the narrow recovery of an older round that failed at the former size guard,
see [recovering oversized generated source](RECOVERY.md#recover-from-oversized-generated-source).

## Prepare a new study

Use a new directory so existing configurations and previously frozen studies
remain intact:

```bash
python3 discovery.py bootstrap --project /absolute/path/fungal-study
```

This copies the literature corpus under `l0/papers/fungal_networks`, creates a
fungal research profile, and writes a model configuration and development-brief
template. It refuses to overwrite those files or modify a locked study.

Add the real data before freezing L0. A useful layout is:

```text
fungal-study/
  discovery.toml
  problem.toml
  development_brief.md
  images.json
  l0/
    graphs/
    raw/
    masks/
    overlays/
    tables/
    papers/fungal_networks/
```

The graph-extraction code and original exports were not part of this repository.
Do not guess their schema or silently reconstruct accepted repairs. Describe the
existing graph format in `development_brief.md`, and use a deliberate adapter if
you want the supplied [graph audit](../research/GRAPH_CONTRACT.md). Preserve
original node/edge IDs, ordered polylines, physical calibration, root contacts,
virtual-root edges, and accepted human decisions.

The brief should state the available observations, replication hierarchy,
uncertainties, previously explored outcomes and computational limits. Include
schema examples, not future confirmation outcomes. If plate identity is unknown,
say so. A crop, graph edge or repeated permutation is not a new biological
replicate. A static graph cannot supply an unobserved growth trajectory or a
measurement of cytoplasmic flow.

## Configure the local model and scientific environment

Edit the new `discovery.toml` using the real endpoint and served model identifier:

```toml
[model]
base_url = "http://127.0.0.1:8000/v1"
name = "YOUR_EXISTING_VISION_MODEL_ID"
api_key_env = ""  # or the NAME of an existing environment variable
max_parallel = 3
stream = true
timeout_s = 900
stream_total_timeout_s = 3600
max_tokens = 32768
max_tokens_limit = 65536
temperature = 0.2
schema_retries = 2
http_retries = 2

[model.review]
max_tokens = 65536
# Omit reasoning_effort to retain the served model's default reasoning policy.

[research]
image_derived_graphs = true
planning_mode = "single"
decision_strategy = "obligations"
# task_continuation_limit = 8  # optional operational pause; omit to keep continuing completed work
implementation_review = "bounded"
max_design_revisions = 2
max_implementation_revisions = 1
max_implementation_compactions = 1
# data_contract = "data_contract.json"

[research.review]
finding_batch_size = 3
max_tasks = 128
max_findings = 128
max_resumes = 2
```

The client submits `/chat/completions` requests with `image_url` data blocks. A
server accepting text while silently ignoring images is not a validated vision
deployment. Check the first real image response against a small human-reviewed
packet. The test suite checks actual byte delivery to a local fixture server;
it cannot establish that your particular model interprets those bytes correctly.

The program uses three endpoint-wide file-lock slots across its processes and
reserves one while DSH authors code. The subsequent implementation review tasks
share that same slot pool. Use the same base URL in all study
configurations. Configure the DSH profile to make one inference at a time;
unrelated model clients and independently launched DSH processes do not use this
slot pool. Configure the existing DSH `headless` profile for the same model.
The bootstrap does not overwrite your DSH configuration or model credentials.

The completion budget also has to accommodate any reasoning tokens counted by
the server. The defaults allow a longer response and a longer HTTP read than the
original 4,096-token/180-second configuration. They are starting budgets, not a
guarantee that every model response will finish. `max_tokens_limit` defaults to
32,768; `max_tokens` must be between 128 and that operator-declared limit. A
ceiling above 196,608 additionally requires `context_window_tokens` and
`input_token_reserve`; the ceiling plus reserve must fit the declared context.
The maximum configurable ceiling is 1,048,576; this is not a measured provider
capacity. See the [deployment budget example](BOUNDED_REVIEW.md#configure-the-served-endpoint).
Keep `timeout_s` within 1–3,600 seconds. Streaming has a separate
`stream_total_timeout_s` deadline of 1–86,400 seconds. A response ending with
`finish_reason=length` is incomplete even if its visible text happens to contain
valid JSON; it is never accepted as a scientific plan. The separate `--timeout`
option below limits DSH subprocess work, not these HTTP reads.

`schema_retries` accepts 0–2 and defaults to 2. A completed response that violates
the JSON contract can receive that many bounded repair calls with the exact
validation issues. Previously valid scientific fields remain fixed during
repair. An incomplete response, a refusal or a transport failure does not enter
automatic schema repair. All attempts stay in the transcript, and repairs use
the same three inference slots as initial calls.

New structured work items can continue completed length or contract failures
after those initial repair attempts, preserving earlier valid fields. There is
no default continuation-request count ceiling. An optional
`research.task_continuation_limit` pauses after the declared number of new
continuation requests per work item per invocation; saved work remains reusable.
It does not grant new numerical trials or change the scientific protocol. See
[scalable decisions](SCALABLE_DECISIONS.md).

Transport retries are separate: `http_retries` allows 0–2 additional attempts
for explicit 429/500/502/503 responses, with bounded backoff and receipts for
each attempt. Read timeouts, 504, refusals and incomplete responses are not
automatically retried. A terminal length response can instead enter a separately
checkpointed split or continuation of the same work item. An interrupted stream
does not authorize that continuation. A gateway response cannot prove that its upstream work
stopped, so the client slot cap is not an exactly-once backend guarantee. See
[transport recovery](RECOVERY.md#transient-http-responses).

For numerical experiments, use an existing scientific environment in
`problem.toml`:

```toml
[execution]
python = "/absolute/path/to/venv/bin/python"
packages = ["numpy", "scipy", "networkx", "Pillow"]
```

Only list installed distributions you intend to permit. The harness checks and
records their versions and the interpreter identity; it does not install
packages. The experiment spine itself remains standard-library Python. Scripts
must be self-contained: importing mutable project helper files is not covered by
the source snapshot. Use a frozen environment or container if reproducible native
libraries, GPU kernels or compiled dependencies are part of the experiment.

Use the interpreter that actually contains those distributions. For example,
`python3 -c 'import sys; print(sys.executable)'` identifies the active Python;
`/usr/bin/python3` may identify another environment. If NetworkX is absent, omit
it from `packages` and describe that limit in the brief, or install it in the
chosen environment before declaring it. A model's suggestion that it could
install a dependency does not make that dependency available to an experiment.

## Supply image evidence that corresponds to the graphs

Image filenames alone do not invoke model vision. Build a packet that contains
aligned raw, mask and graph-overlay images, full-field views and native-resolution
crops. The sample is selected deterministically from development images before
effect sizes are considered. Optional targeted regions are recorded separately;
they are diagnostic examples and cannot estimate the overall error rate.

An `images.json` record has this structure. The paths are relative to the manifest
directory; paths escaping that directory are refused:

```json
{
  "samples": [
    {
      "sample_id": "colony_001",
      "unit_id": "colony_001",
      "plate_id": null,
      "split": "development",
      "raw_image": "l0/raw/colony_001.tif",
      "mask_image": "l0/masks/colony_001.png",
      "graph_overlay": "l0/overlays/colony_001.png",
      "graph_file": "l0/graphs/colony_001.json",
      "l0_graph_path": "graphs/colony_001.json",
      "overlay_provenance": "l0/overlays/colony_001.provenance.json",
      "human_reviewed_connections": ["existing_bridge_17"],
      "regions": [
        {"bbox_pixels": [200, 300, 712, 812], "reason": "ambiguous crossing"}
      ]
    }
  ]
}
```

Use real plate IDs when known. Never invent them to satisfy a test. Every sample
must explicitly be `development` or `holdout`; holdout images are never selected.
The manifest validator refuses the same unit or known plate appearing on both
sides. This is a contract check, not an operating-system access-control boundary.

Use these image field names exactly. `mask_file` and `skeleton_file` are not
aliases for `mask_image` and `graph_overlay`. A skeleton export may differ from
the final graph after pruning or accepted repairs, so renaming a skeleton field
cannot establish graph correspondence. Render the graph that will actually be
tested onto the registered raw image and record its provenance. A packet made
by an older harness may contain raw images while silently omitting unrecognized
image fields; inspect the packet's `samples[].sources`, `views[].kind` and
`graph_binding` before reusing it.

The overlay renderer should emit a provenance receipt **at rendering time**:

```json
{
  "graph_sha256": "SHA256_OF_THE_GRAPH_RENDERED",
  "raw_sha256": "SHA256_OF_THE_RAW_IMAGE_USED",
  "overlay_sha256": "SHA256_OF_THE_OVERLAY_WRITTEN"
}
```

The receipt asserts what the renderer consumed; writing a receipt retrospectively
does not establish that an arbitrary overlay represents that graph. The packet
checks the receipt against bytes and later checks the reviewed graph against L0.
This catches stale/mismatched artifacts while leaving the rendering algorithm
open to inspection. Missing provenance remains an explicit block for real graph
experiments; a planning-only or synthetic algorithm task can still proceed.

```bash
python3 discovery.py packet \
  --manifest /absolute/path/fungal-study/images.json \
  --out /absolute/path/fungal-study/qc-packet-001 \
  --count 3 --crops 2 --crop-size 512 --seed 1729
```

Packet generation requires Pillow. The source files are not edited. Each view
records its crop rectangle, scale, source hash and rendered-image hash. Overviews
are limited to 1536 pixels per side; random crops preserve native pixel detail.
The model must account for every supplied view and locate findings within the
actual raw-pixel coordinates. It can flag uncertainty, but cannot certify a
biological fusion or modify a human-accepted connection. See the
[visual-QC protocol](../research/VISION_QC_PROTOCOL.md).

Binary 0/1 and 0/255 masks are displayed with a recorded black/white transform.
For a multiclass indexed mask, declare its actual palette explicitly, for example
`"mask_values": {"0": [0, 0, 0], "1": [255, 140, 0], "2": [255, 255, 255]}`
in the sample record. Those values define display colors, not inferred biological
class meanings. High-bit or floating-point images require a documented display
derivative; transparent overlays require explicit compositing against the raw
image. The packet refuses silent clipping or alpha removal. Native pixel
coordinates are retained without independent EXIF rotations of the layers.

## Freeze data and import the corpus

After adding all inputs and choosing your profile:

```bash
./lab --project /absolute/path/fungal-study init \
  --l0 /absolute/path/fungal-study/l0
./lab --project /absolute/path/fungal-study claims add \
  --file /absolute/path/fungal-study/l0/papers/fungal_networks/curated_claims.json
./lab --project /absolute/path/fungal-study claims verify
./lab --project /absolute/path/fungal-study check
```

`--project` selects the study receiving the lock and ledger. A relative `--l0`
path is resolved inside that study, so `--project /absolute/path/fungal-study
init --l0 l0` is equivalent to the first command above. Running `lab init` from
the harness checkout without `--project` initializes that checkout instead.
When `problem.toml` already exists, initialization preserves it; edit the
question and execution environment there rather than expecting `init --question`
to replace them. Copying the corpus during bootstrap does not import the claim
table: the `claims add` step is also required for an executable corpus-backed
proposal.

The lock hashes the files; it does not make them physically read-only.
Hard-linked study files share storage with their other names, so a write through
either path changes the same input. Keep the original archives, and use separate
copies, filesystem reflinks or suitably restricted mounts when protecting the
originals. Changing permissions on a hard link also changes the permissions of
the shared inode. Do not let an agent edit input files to repair a failing test;
write named derivatives outside frozen L0 and register a deliberate new input
version when needed.

The included profile uses `holdout = 0.0` for retrospective exploration of the
already studied cohort. Future confirmation needs genuinely new or previously
inaccessible observations, an appropriate replication unit and a reviewed
checker. Do not re-label the existing manuscript's observations as a blind test.

Local literature retrieval is also usable without inference:

```bash
python3 discovery.py search "material allocation radial null transport" --limit 8
./lab --project /absolute/path/fungal-study claims search "material allocation"
```

`FNG-*` identifies a source in the corpus; `kc-*` identifies an imported claim in
one project. The execution handoff records the mapping. All source-card excerpts
are explicitly curator summaries, not quotations from the original authors.

## Run one cycle, then a campaign

Run the offline setup check before a first inference:

```bash
python3 discovery.py check --project /absolute/path/fungal-study \
  --packet /absolute/path/fungal-study/qc-packet-001/packet.json --execute
```

With `--execute`, the check requires an initialized, unchanged L0, an available
DSH executable, the declared runtime and imported corpus claims. It makes no
model request and does not install packages or modify the study. Without
`--execute`, absent execution setup is reported for planning. Image-layer and
graph-provenance gaps remain explicit warnings at this stage because a
synthetic algorithm test or a measurement audit may still be appropriate. The
candidate-specific scientific gates decide what a later experiment can claim.

Inspect a first planning cycle before spending a larger compute budget:

```bash
python3 discovery.py round --project /absolute/path/fungal-study \
  --question "Which local allocation rules explain width placement beyond radial position?" \
  --packet /absolute/path/fungal-study/qc-packet-001/packet.json
```

For autonomous implementation, execution and feedback:

```bash
python3 discovery.py campaign --project /absolute/path/fungal-study \
  --question "Develop and test algorithms that distinguish allocation mechanisms under graph uncertainty" \
  --packet /absolute/path/fungal-study/qc-packet-001/packet.json \
  --cycles 6 --max-stalled 2 --dsh-profile headless --timeout 900 --execute
```

The cycle budget bounds candidate attempts. With single-experiment planning,
obligation decisions and bounded implementation review, a full executable cycle
starts with three planning calls, seven core decision calls plus a call for each
original risk/control, six implementation-review calls and one interpretation
call. Thus seventeen calls is the baseline before risks, controls, amendments,
repairs or continuation. Each design amendment adds its authoring call and fresh
obligation assessments. Explicit legacy planning and `whole` review use different
task schedules.
Each eligible code revision adds a DSH authoring session, six new core review
tasks and a census of carried findings grouped by reviewer role into small
batches. Scope splits and continuation add explicitly recorded tasks. Accepted checkpoints add
no model calls when reused by `resume-review`.
Each source compaction adds a bounded DSH session before the affected source
review; an oversized draft itself receives no review calls. A final size stop
uses a deterministic postmortem instead of a result-interpretation call.
Early stops can use fewer calls. DSH performs its own additional tool/model turns
inside a bounded subprocess timeout. Token usage and responses returned by the
local endpoint are retained. Initial schema repair adds up to `schema_retries`
calls per structured role; continuation can then finish remaining work across
additional requests. Transient HTTP responses may cause separately recorded
transport attempts, so these counts are not a total token or request budget. There is no
claim that a six-cycle campaign equals six statistically independent tests.

The campaign stops when it reaches its budget, repeatedly fails to produce an
evaluable experiment, explicitly needs new observations, or encounters an
infrastructure error. A recorded negative result is progress. A need for new
data is not evidence that the research space is exhausted.

## Inspect results and continue

Each `.discovery/rounds/<id>/` contains:

- the exact brief, retrieval results, source hashes and earlier-result context;
- request transcripts, endpoint responses, model settings and image references;
- source-image packets and auditable model findings;
- proposed hypotheses, candidate reviews and the frozen selected specification;
- per-obligation decision receipts, typed blockers and deterministic reduction;
- the frozen data contract and measured profile when configured;
- source-ID mappings and the exact coding prompt;
- indexed implementation reviews and prior-source feedback files for any code repairs;
- bounded task plans, accepted task checkpoints, progress and pending-review receipts;
- durable task continuation/repair chains and any postmortem pending receipt;
- streaming progress, usage and explicitly incomplete partial-response receipts;
- source-size receipts, original oversized proposals and any compaction handoffs;
- lab handoff logs and the actual attempt verdict when execution occurred;
- result interpretation and any snapshotted diagnostic images.

An interrupted bounded review can be inspected with `resume-review --project
/absolute/path/study --round ROUND_ID` and explicitly continued with `--execute`.
The command retains consumed authoring budgets and verifies the original
sources, inputs and ledger before any inference. It does not retry an existing
numerical attempt. See the [continuation rules](BOUNDED_REVIEW.md#checkpoints-and-continuation).

When `execution.json` already exists and only interpretation failed:

```bash
python3 discovery.py resume-interpretation --project /absolute/path/study --round ROUND_ID
python3 discovery.py resume-interpretation --project /absolute/path/study --round ROUND_ID --execute
```

The first command verifies eligibility without writes or inference. The second
continues only model interpretation after checking the frozen inputs, protocol,
terminal lab verdict, sealed sources, artifacts and task chain. An accepted
postmortem is reused with no new model calls. The numerical experiment is never
rerun. See [decision and interpretation recovery](SCALABLE_DECISIONS.md) for the
saved v2 Q5 planning path and stage-specific commands.

API keys are read from the named environment variable and are not stored in
transcripts. Text prompts are stored exactly. Base64 payloads are represented by
their byte hashes, with corresponding packet/diagnostic files retained so the
request can be reconstructed. Outputs may contain your research data; these run
directories are ignored by Git and should not be published accidentally.

The numerical evidence remains in `.lab/ledger.jsonl` and `.lab/runs/`. Use
`lab report`, `lab audit` and `lab reproduce` to inspect it. Earlier histories are
included whether they succeeded or failed; deleting unsuccessful runs would
destroy the interpretation of the campaign.

For model-output failures or a study prepared with the initial runner, see
[recovering a failed discovery run](RECOVERY.md). Preserve failed rounds: a
truncated response, invalid schema or transport timeout is an infrastructure
failure, not a negative scientific result.

To inspect computed figures, a JSON primary result may contain:

```json
{
  "metrics": {"primary_gap": 0.0},
  "visual_evidence": [
    {"path": "diagnostic.png", "sha256": "ACTUAL_HASH", "description": "Residuals by colony"}
  ]
}
```

The post-experiment vision call receives those bytes as **agent-generated
diagnostics**. It never relabels them as raw microscopy. A CSV-only result is also
supported, with a bounded text preview for interpretation.

## Choose research goals that can produce information

The harness should select between competing explanations and discover where
their predictions differ. Suitable starting tasks include developing an
uncertainty-aware graph algorithm, finding a representation-invariant structural
observable, comparing spatially constrained generative models, or identifying
the perturbation whose outcomes would best distinguish two transport hypotheses.

The [research programme](../research/RESEARCH_PROGRAM.md) gives concrete
predictions, null models, failure criteria and data requirements. The existing
static graphs can support computational and structural discoveries. Claims about
growth rules, actual flow, damage recovery or causal environmental effects need
appropriate additional observations. The campaign should propose those
experiments explicitly instead of manufacturing their missing measurements.
