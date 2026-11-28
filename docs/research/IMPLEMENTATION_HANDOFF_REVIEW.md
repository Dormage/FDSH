# Review of the implementation-stage fungal handoff

This note responds to the operator's 28 November 2026 handoff describing three
rounds stopped at implementation review. The private protocols, generated
programs, exporter and data were not supplied with that report. Counts and
review quotations below are operator-reported, not recomputed here. The report
itself says its author had not read the complete frozen H1 protocol or generated
programs; its assertion that every reviewer objection is correct is therefore
stronger than its stated inspection supports.

## Decisions supported by the report

### Establish graph meaning before selecting another primary analysis

The report says all 83,282 exported edges carry boolean `active=false`. If that
measurement is correct, a literal `active == true` filter selects no edges.
Neither writer nor reviewer should repair this by silently reinterpreting the
field. A correct implementation may need to report ineligibility or abstain.

The report's temporal-flag interpretation is a hypothesis about the exporter.
It is not established by the field's name or distribution. Likewise,
`topological_edge_map` membership and exclusion by `parent_edge_id` are proposed
definitions, not interchangeable ways to recover an already known graph.

Ask the exporter specification or its author to establish which objects are
geometric subdivisions, physical segments, virtual connectors, removed edges
and parent/child lineage. Check the chosen definition on source-linked examples.
Freeze that definition and preserve the old exports. If code must produce a new
derivative, give it a new identity and a documented mapping to its source.

The new [data-contract workflow](../workflows/DATA_CONTRACT.md) makes this
declaration explicit and reports distributions before planning. It deliberately
does not choose the biological interpretation.

### Keep H1's stated eligibility rule

The report gives pooled width coverage of 33,917 / 83,282 = about 40.7%, and
per-colony coverage from 24.8% to 68.5%. If those fractions use the correct
registered join and eligible-edge denominator, no colony satisfies an 80%
minimum. In that case H1 is ineligible as written. Record that fact; do not lower
the cutoff simply to obtain a number.

However, the same report alleges a graph-ID/topological-ID join error and an
unsettled analysis graph. It cannot establish the final eligible denominator
from pooled export counts alone. Audit the join and membership first. Changing
an incorrect join may change measured coverage; that is a data-contract
correction with provenance, not a reason to quietly revise an old result.

An ineligible width-dependent question does not invalidate every structural
question. An explicitly different topology-only analysis may be executable, as
may a measurement audit of missingness. Neither establishes that widths are
missing at random or that results on measured edges generalize to all edges.

### Keep useful reference tests

The handoff recommends writing a reference implementation and discarding it.
A better engineering approach is to retain small, independent, exact tests for
the semantics that caused failure: named ID joins, selector behavior, fixed
colony membership, denominator arithmetic, stopping conditions and algorithm
edge cases. A reference used to validate code should not disappear afterward.

For an explicitly undirected bridge calculation, tiny paths, triangles,
parallel-edge cases and self-loops distinguish several implementation errors.
That example does not choose an undirected model for a directional export.
The protocol must state the graph model and whether removal connectivity or
another algorithm is the primary calculation. Algorithmic equivalence does not
authorize silently swapping a registered primary and cross-check procedure.

Human-authored reference code does not make an empirical result scientifically
invalid. It changes the account of the agent's autonomy and must be disclosed
if autonomy is being evaluated. The research objective is a correct, informative
result. Do not preserve avoidable bugs to keep all implementation authorship
inside the model, or use the same erroneous function as both implementation and
independent verifier.

## Corrections to other claims in the handoff

| Handoff claim | Correction |
| --- | --- |
| No calibration means all widths are rank-only. | Pixel widths are quantitative measurements in pixel units. Means, differences, ratios and explicitly pixel-space models remain possible under their assumptions. Physical units and comparisons across differing acquisition scales need calibration. Magnification alone does not establish it. |
| No perturbation data means any robustness question is untestable. | Actual biological damage tolerance needs corresponding observations; a specified graph-failure simulation is a computable conditional model. Do not confuse the two. |
| A bounded review checklist should prevent new objections. | Enumerate registered requirements and retain earlier findings, but allow newly discovered concrete correctness defects. A checklist must not authorize a known bug because it was found late. |
| PID-checked removal is needed for surviving lock files. | Current lab and discovery code use kernel `flock`. The pathname may remain after ownership is released. Unlinking a live locked file can create a second inode and allow concurrent writers. Inspect holders; do not infer ownership from stale PID text alone. |
| Retry all timeouts after a short backoff. | A timed-out model request may still be computing. Automatic resubmission can duplicate backend work and exceed the intended outstanding workload. Explicit 429/500/502/503 responses get bounded retries; read timeouts and 504 require checking endpoint idleness before explicit resume. |
| Changing question or brief makes a repeated trial acceptable. | The duplicate guard is not a permission system for repeated scientific testing. Keep prior attempts and their outcomes. Implementation revision before the first numeric attempt is a distinct operation; changing text does not erase exposure or create new independent evidence. |

For a primary example of modelled fungal-network efficiency and robustness,
see [Bebber et al. (2007)](https://pmc.ncbi.nlm.nih.gov/articles/PMC2288531/).
That precedent supports the scope distinction, not a claim that another such
comparison is novel. The Linux
[flock(2) documentation](https://man7.org/linux/man-pages/man2/flock.2.html)
describes ownership through open file descriptions and release when their
descriptors close; a surviving pathname or stale PID string does not establish
ownership.

The earlier brief mentioned five media and calibration fields in graph metadata;
the new report describes two media and no supplied physical calibration. These
may reflect a subset or a corrected inventory, but they cannot both be treated
as verified descriptions of the same package without checking the files. Record
the actual sample inventory and usable calibration values rather than resolving
the discrepancy by choosing whichever prose is most recent.

## What the harness now does

1. An optional explicit data contract produces measured eligibility facts before
   planning and keeps the same contract visible through implementation review.
2. One bounded implementation revision is allowed by default after a `revise`
   decision. It creates a fresh proposal and gives DSH the prior source and
   feedback as files. It preserves all original artifacts and the complete
   experiment specification except the code/verifier paths.
3. Three fresh reviewers inspect each repaired implementation. They must account
   for every carried finding with references to the current source. Unresolved
   findings remain blocking. An explicit protocol/data contradiction, `reject`,
   unchanged implementation, or exhausted budget stops the repair loop.
4. A pre-execution stop is recorded as such. Neither a model vote nor a missing
   width statistic becomes a fabricated biological verdict.

Source excerpts and model agreement provide traceability, not a proof that code
is correct. Retain independent numerical verification and exact synthetic tests.
The actual microscopy vision task still needs human-reviewed calibration cases;
describing a red square established transport and basic image response only.

## Evidence needed locally

The next useful inputs are the frozen H1 object and stopping rule, complete
implementation reviews, both generated programs, the exporter description, and
a small source-linked graph/width example. No API keys or unrelated data are
needed. Preserve the uncommitted harness diff separately before switching to
the tested branch; a prose description of a patch is not sufficient to approve
its exact code. Do not re-lock changed L0 simply to make an old round pass.
