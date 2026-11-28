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

A subsequent context evaluates candidate-specific controls and risk responses.
A measurement-validation experiment may directly investigate an uncertainty
that would invalidate a biological inference; synthetic algorithm tests can
proceed without pretending to validate microscopy. Only one candidate advances.
Its full scientific specification, executable parameters, scalar decision rule
and time budget are frozen before the coding agent works on it.

With `--execute`, DSH writes the implementation and verifier. The companion
checks protocol identity, exact parameters, decision rule and time budget,
then another fresh context reviews the source against the registered design.
An aligned implementation is adopted and executed through `lab`. A failed test
stays in the record. A crash is an implementation failure, not a scientific
rejection. The result interpreter sees the recorded verdict, bounded result
artifacts, execution logs, source snapshots and declared diagnostic images.

Later cycles receive earlier hypotheses, failures, numerical results and proposed
next tests. They may revise an algorithm or choose a different explanation, but
cannot rewrite an earlier protocol or turn the same adaptive trials into
independent confirmation. The model roles use the same underlying model and are
not independent replications. A fixed decision rule constrains how a returned
metric is classified; a trusted checker is still necessary to establish that
the metric was correctly computed.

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
timeout_s = 180
max_tokens = 4096
temperature = 0.2

[research]
image_derived_graphs = true
```

The client submits `/chat/completions` requests with `image_url` data blocks. A
server accepting text while silently ignoring images is not a validated vision
deployment. Check the first real image response against a small human-reviewed
packet. The test suite checks actual byte delivery to a local fixture server;
it cannot establish that your particular model interprets those bytes correctly.

The program uses three endpoint-wide file-lock slots across its processes and
reserves one for DSH authoring/review. Use the same base URL in all study
configurations. Configure the DSH profile to make one inference at a time;
unrelated model clients and independently launched DSH processes do not use this
slot pool. Configure the existing DSH `headless` profile for the same model.
The bootstrap does not overwrite your DSH configuration or model credentials.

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

The cycle budget bounds candidate attempts; each cycle uses three initial model
calls, an adjudication call when candidates exist, and up to two more calls for
source review and result interpretation when execution proceeds. DSH performs
its own tool/model turns inside a bounded subprocess timeout. Token usage and
responses returned by the local endpoint are retained. There is no claim that a
six-cycle campaign equals six statistically independent tests.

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
- source-ID mappings and the exact coding prompt;
- implementation review, lab handoff logs and the actual attempt verdict;
- result interpretation and any snapshotted diagnostic images.

API keys are read from the named environment variable and are not stored in
transcripts. Text prompts are stored exactly. Base64 payloads are represented by
their byte hashes, with corresponding packet/diagnostic files retained so the
request can be reconstructed. Outputs may contain your research data; these run
directories are ignored by Git and should not be published accidentally.

The numerical evidence remains in `.lab/ledger.jsonl` and `.lab/runs/`. Use
`lab report`, `lab audit` and `lab reproduce` to inspect it. Earlier histories are
included whether they succeeded or failed; deleting unsuccessful runs would
destroy the interpretation of the campaign.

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
