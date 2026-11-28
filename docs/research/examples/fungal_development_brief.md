# Data available for exploration

This example adapts the operator-provided study brief. The inventory, export
descriptions and previous results below are operator-reported; they have not
been independently revalidated by writing this document. Check the actual
registered files and metadata before implementing a protocol. This brief is
development context, not evidence that an experiment has already run.

## Biological material and observational hierarchy

The study contains 31 colonies of *Aureobasidium pullulans*, strains IN-125 and
IN-183, grown on MEA / PDA / SNA / Agar / YNA media. The operator reports imaging
at 48 h, x500 magnification, with bright-field RGB TIFF images and one field per
colony. Do not assume that strain and medium form a balanced factorial design.

Plate and culture-batch identities are unavailable. Each colony is an
observational grouping unit, but independence between colonies cannot be
verified. Keep every image, mask, graph, edge, crop and derivative measurement
from a colony together in any split. Edges and crops are nested observations;
repeated graph representations and multiple reviewers do not create biological
replicates.

Report per-colony results and descriptive variation. Population-level inference
that treats all 31 colonies as independent must state that unverified
assumption. Do not invent plate IDs or treat strain-medium labels as independent
batches. Recover plate/batch provenance, or obtain new independently grown
material, for claims that require that replication hierarchy.

These colonies have already informed the analyses and hypotheses described
below. A retrospective split does not establish independent confirmation.

## What exists per colony

Raw images live in `l0/raw/<colony>.tif`.

`l0/masks/<colony>/` contains:

- `unet_segmentation_mask.png`: U-Net hyphal mask, from a model trained on hand
  annotations.
- `inoculum_mask.png`.
- `final_rooted_mask.png`.
- `rooted_skeleton.png`: one-pixel medial skeleton.
- `repair_rooted_component_mask.png`.
- `direct_rooted_component_mask.png`.
- `final_additive_loci.png`.
- `human_verified_additive_bridge_mask.png`.

`l0/graphs/<colony>/` contains two JSON exports:

- `static_rooted_directional.json`: rooted, directional graph. The operator
  describes `vertices` (approximately 1,269 per colony, with x, y and width),
  `edges` (approximately 1,263, with ordered polylines and lengths),
  `topological_edge_map` (approximately 907 entries), and `metadata` (24 fields,
  including calibration, root and contact counts).
- `static_fungnet_geometric_graph.json`: the underlying geometric graph.

Tables per colony are:

- `width_samples_valid.csv`.
- `width_summary_by_edge.csv`.
- `final_graph_coverage.csv`.
- `repaired_graph_pipeline_audit.csv`.
- `additive_repair_invariants.csv`.
- `direct_rooted_components.csv`.

These descriptions do not specify every field's semantics. Inspect the actual
schema, units, identifiers and mappings. Preserve original graph IDs and retain
explicit mappings in derivative graphs. A file name containing `verified`,
`repair` or `invariants` does not by itself establish an independent validation
set or biological ground truth.

## Known limitations and permissible scope

- Graph extraction is the operator's pipeline, not ground truth. Reported
  failure modes include two hyphae represented as one edge and incorrect
  continuation at a junction. Such errors can alter connectivity, cycles and
  degree statistics; their direction and size must be measured for the stated
  transformation rather than assumed to be the same in every case.
- The available study observations are static snapshots. There are no growth
  trajectories or cytoplasmic-flow measurements in this study. Do not infer
  the temporal sequence of branching, fusion, regression or repair from an
  endpoint graph alone.
- Static structural comparisons, conditional network models, sensitivity
  analyses and algorithm tests can be useful experiments with these inputs.
  State their assumptions and the quantity actually measured. Simulated
  robustness is a property of the declared model applied to the graph; it is
  not an observation of biological damage tolerance. A claim about actual
  flow, causal growth mechanisms or physiological resilience needs the
  corresponding observations or external validation.
- Physical calibration is reported in graph metadata. Widths are in pixels
  unless documented fields establish otherwise. Record the actual fields and
  conversions used; magnification alone does not specify the pixel-to-physical
  mapping. Missing calibration prevents the physical-unit claim that requires
  it, but need not prevent a clearly labelled pixel-space diagnostic.
- The available colony count is 31, with the unverified hierarchy described
  above. Large numbers of edges or width samples do not increase that biological
  sample count.
- Raw images, masks, skeletons and graphs may share extraction errors. Agreement
  among derivatives of one image is a consistency check, not independent proof
  of accuracy. Preserve previously accepted human annotations and identify
  when they are being reused.

## Previously explored outcomes

The operator reports that the accompanying manuscript examined three questions
on these graphs:

1. Whether cycle-forming material gives an efficiency return against a
   resistance-weighted minimum spanning forest.
2. Whether material placement is unusual under a topology- and volume-preserving
   radial matched null.
3. Whether access benefits concentrate in cycle-forming edges.

The reported findings were unusually high global shortest-path efficiency in
29 of 31 colonies against the radial matched null; no cohort-level preferential
allocation for root and root-to-tip objectives; and local accessibility gains
from cycle-forming edges with negative median material-adjusted benefit.

These are prior reported results for discovery planning, not observations
recomputed by this brief. Do not present another run of the same question as a
new discovery. A declared replication, representation audit or materially
different model comparison may still be useful if its purpose and distinction
from these results are explicit. Retain outcomes that undermine an earlier
interpretation.

## Design requirements for an extraction-artifact audit

The following apply to a candidate that flags suspect extraction artifacts.
Select controls for the candidate's actual endpoint and failure modes; do not
make every future algorithm or biological question perform this entire list.
The executable protocol must state the operations, required inputs, comparison,
recorded outputs and interpretation of each relevant control. Adding a control's
name to this brief does not implement it.

1. **Separate representation and topology uncertainty.** Where the endpoint
   depends on subdivision, compare the original representation with a derivative
   that contracts only verified geometric degree-two nodes. Protect biological
   junctions, root contacts and other meaningful boundaries. Preserve physical
   route quantities, relevant terminal identities, parallel edges, self-loops
   and mappings to the original elements. Do not infer that a node is geometric
   merely because its degree is two. If a junction-continuation alternative is
   relevant and supported by the exported geometry, define it as a named
   sensitivity scenario with explicit assumptions. Keep the source graph and
   accepted human repairs unchanged. If the exports cannot support that
   transformation, identify the missing information or narrow the audit.

2. **Make width calculations dimensionally consistent.** Record pixel widths,
   applicable calibration fields, physical-unit conversions and threshold
   units. Where physical width is a scalar rescaling of the same pixel width,
   the two representations are not independent measurements. Check equivalent
   calculations with consistently transformed thresholds. Distinguish that
   software check from sensitivity to uncertain calibration or alternative
   width estimates. Retain disagreements and changed flags as results; do not
   tune them away or require stability across genuinely different scenarios
   before allowing the audit to execute.

3. **Limit the meaning of an automatic flag.** Without an independently defined
   reference, describe flagged cases as suspect artifacts, inconsistencies or
   cases needing inspection. Do not claim ground-truth fusion, successful
   biological repair, measured transport or an identified growth mechanism.
   An accuracy claim needs a stated evaluation reference, such as appropriate
   independently reviewed cases or exact synthetic corruption cases. Success
   on synthetic examples does not establish accuracy on the microscopy data.

4. **Define the role of image QC.** Record localized findings and allow usable,
   unusable and ambiguous outcomes. State how cases were sampled and whether
   reference annotations are new or reused. Targeted review of flagged cases
   does not by itself estimate a whole-dataset error rate or missed-artifact
   rate. Include an appropriate unflagged reference sample when the estimand
   requires it. Human reviewers and image crops provide measurement evidence,
   not additional independent biological replicates. Existing accepted repair
   annotations remain part of the source record, not a new confirmation set.

Do not choose an experiment because it is expected to pass these checks. A
prespecified audit may establish that a metric, graph feature or proposed
filter is unstable or unevaluable. Those are legitimate outcomes. Freeze the
candidate's final executable protocol and decision rule before inspecting its
numerical result; retain earlier proposals and their review findings.

## Not in this repository

The original graph-extraction code is not available. Do not reconstruct or
assume undocumented pipeline behavior, claim to have rerun it, or substitute a
new extractor while describing the output as the original pipeline's result.
New, explicitly specified algorithms on the registered images or graph exports
are permissible as separately named experiments and derivative artifacts.
State their input contracts and preserve the originals.
