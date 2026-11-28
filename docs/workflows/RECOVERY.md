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

The discovery and prompt-transport PRs have been merged. The current follow-up
branch is `fix/revise-missing-controls`, based on `main`; it adds bounded design
revision and a separate DSH diagnostic. Fetching an older research or transport
branch is insufficient for this follow-up. For the paths in the handoff, when
creating the new local branch for the first time:

```bash
harness_dir=/home/dormage/Documents/Research/FDSH-work
study_dir=/home/dormage/Documents/Research/FungiDSH/study
git -C "$harness_dir" status --short
git -C "$harness_dir" diff -- discovery.py
git -C "$harness_dir" stash push -m "Preserve local discovery budget patch before recovery update" -- discovery.py
git -C "$harness_dir" fetch origin main fix/revise-missing-controls
git -C "$harness_dir" switch --create fix/revise-missing-controls \
  --track origin/fix/revise-missing-controls
```

This preserves the reported edit in Git's stash and switches the existing
worktree to the follow-up branch; the prior branch remains available. Do not
reapply the old bounds patch. If the new branch already exists, use its worktree
and update it with a normal fast-forward. If Git refuses a switch or update,
inspect the local changes or divergence; do not force it or discard other work.
No bootstrap, unzip or replacement of the study is needed, and existing round
directories should remain intact.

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
max_design_revisions = 1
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

## Recover from an oversized DSH prompt (`E2BIG`)

The later handoff reported a `prompt.md` of **30,903,187 bytes** and a failed
`subprocess.run([DSH_BIN, "--profile", profile, prompt])`. On that Linux system,
the per-argument limit was 131,072 bytes. The larger aggregate `ARG_MAX` does not
permit one argument to exceed its own limit. The kernel rejects this launch
before DSH starts; changing API token budgets, waiting longer or adjusting
filesystem permissions cannot repair that invocation.

There are two separate corrections: bounded prompt construction and a supported
transport that does not place the prompt in an argument. Both are implemented.

### What was filling the prompt

The old full-disclosure renderer could paste up to 2,000 rows **from each text
file**, with no aggregate byte budget. It also placed no bound on an individual
CSV field, header or physical text line. Hundreds of tables, wide coordinate
columns, or large `.txt`/`.jsonl` records could therefore produce a large prompt
even when the nominal row count looked modest. Ordinary `.json` graphs are
classified as opaque whole objects, and were not pasted as text rows. TIFF and
other opaque files were also described by metadata; their image pixels were not
the text payload responsible for this failure.

Changing only `problem.toml` to `exposure = "sampled"` does not fix discovery's
handoff: `discovery.py` deliberately invokes `lab propose --exposure full` because
its hypotheses already used development evidence. A smaller presentation must
not make that exposure appear blind or restore an independent confirmation claim.

The corrected renderer has a **24 KiB aggregate disclosure budget** and bounds
individual excerpts. The complete initial DSH prompt is limited to **96 KiB of
UTF-8 bytes**, including instructions and the selected protocol. The permitted
input view remains available to the coding agent's tools. `input_manifest.json`
provides the complete permitted file inventory, and supporting material that
does not fit inline is available under `context/*.md`. The prompt identifies
these files and marks omitted excerpts. This changes presentation, while
retaining the recorded exposure, split and reachable-data facts.

Each new proposal retains a `prompt_budget.json` receipt beside `prompt.md`.
It records the exact UTF-8 byte count, budget, prompt SHA-256, selected transport,
mandatory-text and input-preview sizes, and each supporting section's original
size, rendered size, source hash and omission status. The complete supporting
files and `input_manifest.json` are also retained with the proposal. Inspect
these records to distinguish inline excerpts from data the agent could reach
with its tools.

The exact selected hypothesis, falsifier, executable parameters and decision
rule are not silently shortened to fit. If the mandatory task and protocol alone
exceed the prompt budget, the handoff fails explicitly before an agent call.
Review that unusually large task and prepare a deliberately scoped protocol.
Moving the same unbounded data dump to stdin would only move the failure from
process launch to the model's input context.

### DSH already supports stdin

The official headless interface accepts the complete task on stdin when the
positional task is omitted or is a lone `-`. A supplied positional task takes
precedence and prevents stdin from supplying the task. This behavior was checked
against the official [headless documentation](https://github.com/deepseek-ai/deepseek-harness/blob/4b399c39a6d1479cd84ca591b4d7c88e24d38a96/packages/bundle/headless/README.md)
and [runner source](https://github.com/deepseek-ai/deepseek-harness/blob/4b399c39a6d1479cd84ca591b4d7c88e24d38a96/packages/bundle/headless/src/index.ts)
at commit `4b399c39a6d1479cd84ca591b4d7c88e24d38a96` (package
`0.2.3-alpha.2`). It does not require an invented `--prompt-file` option or a
separate stdin wrapper.

The updated `lab` uses the equivalent of:

```python
subprocess.run(
    [DSH_BIN, "--profile", profile, "-"],
    input=prompt,
    text=True,
    encoding="utf-8",
    # The existing working directory, timeout and output capture also apply.
)
```

The same transport is used for proposal creation, missing-file nudges, claim
review and literature claim extraction. Prompt bytes are sent as data, without
shell expansion, and the saved prompt remains available for inspection.

The outer handoff is protected too: `discovery.py` now calls
`lab propose --problem-file <round>/lab_question.txt`. That **lab** option reads
the exact frozen UTF-8 task from a bounded file, so the discovery-to-lab subprocess
does not put it in one large argument either. It is separate from the DSH stdin
interface; `--problem-file` is not passed to DSH.

The installed DSH version on the study machine has not been inspected here.
Check its interface without requesting an inference:

```bash
dsh --profile headless --help
```

For a custom `DSH_BIN` wrapper, ensure it forwards `-` and stdin correctly. An
explicit compatibility setting, `DSH_PROMPT_TRANSPORT=argv`, retains positional
transport for wrappers that require it, subject to the same 96 KiB prompt limit.
It is not a way to send the old 30 MB payload. The harness does not automatically
retry through another transport after a failed invocation: a process may have
already acted, and an automatic fallback could duplicate its work.

Launch failures after a recorded proposal starts now produce a terminal
`proposal_finished` event and retain `agent.log` and `launch_error.json`.
The error identifies argument/environment size, missing executable/interpreter,
or access failure as appropriate. It no longer presents every launch failure as
an instruction to fix `PATH`. A timed-out DSH invocation is terminated as a
process group, and captured output is retained, so ordinary child processes
cannot continue writing after the proposal's scratch workspace is cleaned up.

### Continue the local study

Update the existing worktree and preserve the failed proposal and round records.
Keep the study's exposure and holdout settings truthful; no data re-extraction,
unzip, or L0 reset is required for this transport fix. Inspect the relevant
`lab-propose.json`, `.lab/proposals/<id>/prompt.md`, `prompt_budget.json`,
`agent.log`, any `launch_error.json`, and the ledger before deciding which
operation to repeat. An `E2BIG` launch failure is not a numerical test or evidence
against a hypothesis.

Planning-only `discovery.py resume` still does not replay a round that reached
the execution handoff. Start a new recorded cycle after the setup check below.
The duplicate-protocol gate now recognizes a narrow exception for a proven
agent launch failure. It checks the current lab ledger, the exact frozen task,
the proposal's identity and the failure evidence. For the older code, that
evidence must include the harness's own `E2BIG` launch error in
`lab-propose.json`; new failures carry an explicit `agent_started: false`
receipt. A missing numerical result alone is insufficient.

Any related adoption, generated experiment files, numerical attempt, downstream
run record or ambiguous execution state blocks this exception. A timeout or a
failed scientific test cannot be relabelled as a launch failure. The current
ledger is checked again when selecting the new cycle, so a saved historical
retry flag cannot override a later execution. The new round records
`retry_of_launch_failures`, and the original round and proposal remain intact.
The new cycle must still pass the normal scientific and implementation reviews.
Do not delete old attempts or change the scientific decision rule merely to
make a repeated run advance.

## Recover from unresolved candidate controls

The reported round `r20261128T113917-88557176` completed its four planning calls
without schema repair, but H1 still had four `missing_controls`. The resulting
`needs_revision_or_data` status is a scientific-design stop. It did not call
DSH, did not test stdin, and did not execute a numerical experiment. An empty
`retry_of_launch_failures` is expected for a different protocol.

The runner now retains each candidate's missing controls, reasons and risk
responses in the history supplied to later cycles. A generic blocker saying
only that required controls were missing was insufficient feedback. Existing
completed rounds can supply this information from their `adjudication.json`
without rewriting them.

New rounds may make one bounded design amendment followed by a fresh control
review before freezing. The `[research].max_design_revisions` setting defaults
to 1, accepts 0 to disable it, and is capped at 2. The value is frozen for that
round. Each completed amendment/review pair costs two additional direct model
calls; it does not repeat the three initial research roles. It is distinct from
schema repair and does not change protected hypotheses, endpoints, decision
rules, parameters or stopping rules. The normal scientific gates remain.

Do not paste those four controls into the brief as mandatory operations for
every future experiment. Use the
[corrected example brief](../research/examples/fungal_development_brief.md) and
[scoped explanation](../research/CONTROL_REVIEW.md) to review the study's data
description. In particular, unknown plate identity does not establish colony
independence, unit conversion is not independent measurement validation, and
human QC can retain ambiguous/localized observations without becoming a
biological replicate. A sensitivity audit is allowed to find instability.
Conditional simulations and structural graph studies can be legitimate; their
claims must remain within the observations and model assumptions.

The completed round above is not reopened by `resume`. After updating the study
brief as appropriate, start a new round. If a control requires unavailable data
or a change to a protected scientific commitment, the limited amendment stops
and explains why a new protocol is needed. The design budget cannot be reset by
repeatedly resuming an incomplete planning stage.

To exercise the DSH launch path first, use the separate diagnostic:

```bash
python3 "$harness_dir/tools/check_dsh.py" \
  --project "$study_dir" --profile headless --timeout 900
```

This is one DSH session, which may involve multiple model/tool turns. It uses
the production stdin handoff in an empty temporary workspace, verifies an
exact UTF-8 file written by the agent, and records `diagnostic_not_science`.
It supplies no study data and creates no scientific attempt. A pass checks
launch and tool writing; it does not validate vision, fungal analysis or the
whole execution pipeline. See [DSH diagnostic details](DSH_PROBE.md).

## How the three inference slots are used

The runner uses three concurrent roles at two points in an executable cycle:

1. The proposer, skeptic and vision/measurement auditor examine the study in
   separate contexts at the same time.
2. A subsequent adjudication selects a candidate; any permitted design
   amendment and control review follow sequentially before freezing. DSH then
   writes the implementation and verifier while holding one reserved slot.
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

A full cycle without a design amendment has eight direct calls before schema
repairs: three initial roles, one adjudicator, three source reviewers and one
interpreter. Each completed design amendment adds two direct calls, with one
pair allowed by default. DSH authoring adds its own bounded model/tool turns,
and `schema_retries` adds up to two calls per structured role. These are expected
call counts, not a promise that every cycle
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

## Run a fresh cycle

After fixing a launch failure, start a new round using the existing validated
packet. If the manifest or packet also needed correction, use the corrected
packet instead. The example below uses the `packet_qc_v2` built earlier in this
guide; substitute the actual validated packet path for your study:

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
| `Argument list too long` / `E2BIG` at DSH launch | The prompt exceeded the operating system's argument limit before the agent started. | Update the bounded disclosure and stdin handoff; retain full-exposure provenance and the failed record. |

Valid scientific rejection, uncertainty or a request for new data is not a schema
failure. Do not repeatedly repair those answers until they advance a hypothesis.
Likewise, model agreement after repair is still model review, not independent
verification of an experiment's numerical result.
