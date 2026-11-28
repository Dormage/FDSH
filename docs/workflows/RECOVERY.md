# Recovering a failed discovery run

An endpoint response can contain useful scientific reasoning and still fail the
runner's contract. Preserve that response, explain the exact failure to the
model, and require a complete validated replacement before proceeding. Do not
turn omitted hypotheses into implicit rejections or turn an incomplete response
into an experiment.

This guide covers the initial runner at commit `60297ac` and the DeepSeek study
handoff reported against it. The code changes address response handling and
setup checks; they do not establish a numeric result on that private dataset.
The endpoint, original images and study directory are local to the operator.

## Preserve local changes before updating the worktree

The reported local patch raised the token cap to 262,144 and changed the runtime
error message to 86,400 seconds while leaving its condition at 7,200. Keep a
record of that patch before taking the updated branch. The runtime condition and
message must agree; increasing a message alone cannot change a budget.

For the paths in the handoff:

```bash
harness_dir=/home/dormage/Documents/Research/FDSH-work
study_dir=/home/dormage/Documents/Research/FungiDSH/study
git -C "$harness_dir" status --short
git -C "$harness_dir" diff -- discovery.py
git -C "$harness_dir" stash push -m "Preserve local discovery budget patch before recovery update" -- discovery.py
git -C "$harness_dir" fetch origin research/fungal-discovery-evidence
git -C "$harness_dir" merge --ff-only origin/research/fungal-discovery-evidence
```

This preserves the edit in Git's stash and updates only the existing worktree
branch. Do not reapply the old bounds patch. If the fast-forward is refused,
inspect the local divergence; do not reset or discard other work. No bootstrap,
unzip or replacement of the study is needed, and existing round directories
should remain intact.

## Set budgets in the study configuration

Edit the existing `discovery.toml`; retain its endpoint, model ID and API-key
environment-variable name:

```toml
[model]
base_url = "https://hivecore.famnit.upr.si/v1"
name = "DeepSeek-V4.1-Flash"
api_key_env = "DEEPSEEKV4_API_KEY"
max_parallel = 3
timeout_s = 900
max_tokens = 32768
temperature = 0.2
schema_retries = 2

[research]
image_derived_graphs = true
```

These endpoint values come from the operator's configuration. The repository
does not certify the endpoint's availability or model identity. Keep secrets in
the named environment variable; never place a key in the TOML file or a run log.

The maximum accepted completion budget remains 32,768 tokens. The reported
32,768-token proposal completed, while the larger-budget request timed out; that
evidence supports first increasing the HTTP timeout rather than removing bounds.
The server may count reasoning and visible output against one token budget.
Raising `max_tokens` cannot repair a missing field or missing candidate, and a
longer timeout cannot repair a truncated response. A schema repair is a separate
recorded model call, so its cost is additional to the original call.

The per-experiment `execution_parameters.runtime_seconds` remains an integer in
1–7,200. The model must propose a computation that fits this limit or explicitly
request a different study design. The harness must not silently shorten a
registered simulation or accept a budget that it cannot enforce. `--timeout`
controls DSH authoring work; `model.timeout_s` controls endpoint reads.

## How the three inference slots are used

The runner uses three concurrent roles at two points in an executable cycle:

1. The proposer, skeptic and vision/measurement auditor examine the study in
   separate contexts at the same time.
2. After a subsequent adjudication call freezes one candidate, DSH writes the
   implementation and verifier while holding one reserved inference slot.
3. Three fresh contexts review the generated source concurrently, focusing on
   protocol fidelity, algorithm correctness and verifier/statistical validity.
4. If all three reviews complete without a blocking issue, `lab` runs the
   numerical experiment. A subsequent interpretation call reads its recorded
   outcome and proposes the next informative step.

The endpoint-wide cap remains three, including schema repairs and the reserved
DSH slot. Configure the DSH profile to make one inference at a time; independently
started clients do not participate in the runner's file-lock pool. Adjudication
and interpretation follow their inputs, so they do not start while those inputs
are still being produced.

A full cycle has eight direct calls before repairs: three initial roles, one
adjudicator, three source reviewers and one interpreter. DSH authoring adds its
own bounded model/tool turns, and `schema_retries` adds up to two calls per
structured role. This is the expected schedule, not a promise that every cycle
will reach execution: a single reviewer's concrete blocking issue or veto stops
adoption. The harness cannot overrule it with two favorable votes. These roles
share the same model, so agreement is review evidence rather than independent
scientific confirmation.

## Verify what the image packet actually contains

The older builder recognized `raw_image`, `mask_image` and `graph_overlay`.
The handoff mentions `mask_file` and `skeleton_file`; those names are insufficient
to establish that masks or graph overlays reached vision. A successful packet
build or a successful red-square probe does not answer that question.

For every selected sample, inspect these fields in `packet.json`:

| Field | Meaning |
| --- | --- |
| `samples[].sources.raw`, `.mask`, `.overlay` | Which source layers were actually converted into views. |
| `views[].kind` and `views[].bbox_pixels` | Which layers and aligned pixel regions are available to the model. |
| `samples[].graph_source.sha256` | Identity of the graph file included in the manifest. |
| `samples[].graph_source.l0_path` | Relative path of that graph inside the L0 directory. |
| `samples[].graph_binding` | Whether the packet has a matching renderer receipt, only a graph hash, or no graph binding. |

`graph_hashed_overlay_unverified` means that a graph was hashed. It does not mean
that a displayed skeleton was derived from that graph. The stronger
`renderer_receipt_matches` state requires a receipt produced when the renderer
consumed the raw image and final graph and wrote the overlay. Do not manufacture
a receipt later for an unverified image. Raw/mask quality audits can still be
useful with incomplete graph evidence; they cannot certify the final graph.

Correct the manifest using the [documented fields](DISCOVERY.md#supply-image-evidence-that-corresponds-to-the-graphs).
If the packet needs rebuilding, use a new destination:

```bash
python3 "$harness_dir/discovery.py" packet \
  --manifest "$study_dir/images.json" \
  --out "$study_dir/packet_qc_v2" --count 3 --crops 2
```

Do not overwrite the old packet or failed rounds. A changed packet is different
evidence and should be used in a new round, with its own hashes.

## Prepare execution before spending model calls

The handoff had not initialized `lab`. A `problem.toml` created by bootstrap is
configuration, not an L0 lock. Also check the exact Python environment:

```bash
python3 -c 'import sys; print(sys.executable)'
```

Set that interpreter's absolute path in the existing `problem.toml`, listing
only distributions installed in it. For an environment containing the three
reported dependencies:

```toml
[execution]
python = "/absolute/path/reported/by/the/command/above"
packages = ["numpy", "scipy", "Pillow"]
```

NetworkX is optional unless a proposed implementation needs it. Install it in
the chosen environment before adding `"networkx"` to this list, or constrain
the brief to the currently available packages. The harness records installed
versions and refuses a missing declared distribution; it does not install one
on demand. Confirm that the existing DSH `headless` profile uses the intended
endpoint and that it performs one inference at a time inside the reserved slot.

Before locking, finish any necessary graph-overlay rendering and provenance
receipts under L0. Hard links do not isolate inputs: changing a file through the
original path changes its linked L0 path too. Keep original archives and use
copies, reflinks or restricted mounts for any data that an agent could write.
The hash lock detects changed inputs; it does not provide filesystem isolation.

Then initialize the study and import the supplied claim table:

```bash
python3 "$harness_dir/lab" --project "$study_dir" init --l0 l0
python3 "$harness_dir/lab" --project "$study_dir" claims add \
  --file "$study_dir/l0/papers/fungal_networks/curated_claims.json"
python3 "$harness_dir/lab" --project "$study_dir" claims verify
python3 "$harness_dir/lab" --project "$study_dir" check
```

Run `init` once for this initial setup. If a lock already exists, check it and
inspect its state instead of adding `--force`. A relative `--l0 l0` resolves
inside `--project`; `lab init --l0 study/l0` run from the harness worktree would
target the wrong project. Since `problem.toml` already exists, `init` preserves
it; edit its question there if needed. The copied corpus and imported `kc-*`
claim records are separate artifacts, and executable proposals require the
claim mapping.

Keep `holdout = 0.0` for the already explored cohort. A successful computational
test can be useful evidence for an algorithm or a structural claim while still
being exploratory. Repeated attempts, permutation draws, image crops and graph
edges do not create new independent biological replicates.

Run the new offline preflight using the packet you intend to supply:

```bash
python3 "$harness_dir/discovery.py" check --project "$study_dir" \
  --packet "$study_dir/packet_qc_v2/packet.json" --execute
```

Use `packet_qc/packet.json` instead if inspection establishes that the original
packet is complete and correctly bound. This command validates setup without
calling the model. `--execute` checks the frozen data, runtime, DSH executable and
imported claims. DSH can be on `PATH` or selected through the existing `DSH_BIN`
environment variable. Planning-only preflight can report an uninitialized study
without blocking work that does not execute an experiment. Missing image layers
or graph receipts appear as warnings because their consequences depend on the
selected experiment; a warning is not an assertion that graph validation passed.

## Resume a failed planning round without repeating completed roles

Use `resume` when the round failed before `round.json` and still has the intended
question and evidence. For the reported round whose adjudicator omitted H2/H3:

```bash
python3 "$harness_dir/discovery.py" resume --project "$study_dir" \
  --round r20261128T102154-31658526 --execute \
  --dsh-profile headless --timeout 900
```

This reads the archived question, brief, literature retrieval, history and image
packet. It reuses validated completed roles and repairs or reruns the failing
stage. The initial three roles therefore do not have to be recomputed merely
because the adjudicator omitted a candidate. Resume does not replace archived
evidence with edits to the current brief or manifest. If the packet, scientific
question or other research inputs need changing, start a new round instead.

The original runner did not write accepted-stage checkpoints. Its failed
planning rounds can be imported only when the original request context and image
digests match the saved snapshots, and saved role outputs match complete raw
responses. A complete-looking JSON file by itself is insufficient. If these
records are missing or inconsistent, preserve the directory and start a new
round; do not edit the old transcripts to make them pass.

`resume` allows operational changes to `timeout_s`, `max_tokens`,
`schema_retries`, `max_parallel` and the API-key environment-variable name.
The endpoint, served model name, temperature and image-derived-graph setting stay
fixed. Each structured role can use at most the configured number of schema
repairs, never more than two across its recorded history. Repeatedly invoking
`resume` does not reset that budget. Repair preserves previously valid fields
and must supply a complete answer that passes every validator. It cannot change
a valid hypothesis or falsifier to make a scientific rejection disappear.

A timeout or `finish_reason=length` is not automatically retried. After a client
timeout the server may still be generating; check the server or queue and wait
until that request is idle before explicitly resuming. Client-side locks cannot
prove cancellation of a remote request. Increasing the timeout to 900 seconds
reduces this failure mode but does not itself cancel old work.

Do not resume a round that already wrote `round.json` or began execution. This
command is deliberately limited to interrupted planning: it must not launch a
second numerical test while the first one's status is ambiguous. Inspect
`execution.json`, the lab ledger, subprocess logs and the attempt directory for
any failure after execution started. A completed planning-only round is also
complete; `resume --execute` does not convert it into a new execution.

## Run a fresh cycle when the evidence changed

If the manifest or packet needed correction, use the corrected packet and a new
round. For example:

```bash
python3 "$harness_dir/discovery.py" round --project "$study_dir" \
  --question "Develop and test algorithms that distinguish fungal-network structure from reconstruction artifacts" \
  --packet "$study_dir/packet_qc_v2/packet.json" \
  --dsh-profile headless --timeout 900 --execute
```

Inspect its recorded setup, selected protocol, actual execution status and
numerical verifier result. A role's statement that an experiment would be useful
is still a plan. Once a first complete cycle establishes that the local DSH and
execution environment work together, run a bounded continuation:

```bash
python3 "$harness_dir/discovery.py" campaign --project "$study_dir" \
  --question "Develop and test algorithms that distinguish fungal-network structure from reconstruction artifacts" \
  --packet "$study_dir/packet_qc_v2/packet.json" \
  --cycles 3 --max-stalled 2 --dsh-profile headless --timeout 900 --execute
```

Choose the research question deliberately; the example is a starting objective,
not a discovered fact or a required topic. Subsequent cycles use the previous
outcomes and should propose the next informative experiment rather than rerun a
completed protocol until it gives a desirable answer.

## Distinguish recovery from a scientific result

| Failure | Meaning | Correct recovery |
| --- | --- | --- |
| `finish_reason=length` | The server stopped before completing the response. | Preserve the response; use a bounded, adequate completion budget and retry the failed stage explicitly. Do not parse its visible JSON as accepted output. |
| A required field is missing or too short | The complete response violates its output contract. | Send the exact validation issue and original content back for bounded repair; revalidate every required field. |
| The adjudicator omits H2/H3 | Some proposed hypotheses have no recorded disposition. | Require one candidate per proposed ID, including explicit `reject`, `revise` or `needs_new_data` decisions. A mention in `stop_reason` is insufficient. |
| `runtime_seconds` exceeds 7,200 | The proposed computation exceeds the execution contract. | Ask the model to produce a feasible plan; do not silently clamp the time or relax the validator. |
| HTTP read timeout | No complete response was received before the configured wait expired. | Retain the failed call, check the endpoint and timeout, and explicitly retry that stage. It is not evidence against the hypothesis. |
| Missing lock, claims or dependency | The study cannot run the proposed experiment yet. | Finish local setup before making expensive planning calls with `--execute`. |

Valid scientific rejection, uncertainty or a request for new data is not a schema
failure. Do not repeatedly repair those answers until they advance a hypothesis.
Likewise, model agreement after repair is still model review, not independent
verification of an experiment's numerical result.
