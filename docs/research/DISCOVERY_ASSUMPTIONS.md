# Measurement assumptions for fungal discovery

## Purpose

The supplied manuscript describes the data and previously explored questions. This document turns those details into requirements for the discovery harness. It does not evaluate the manuscript for publication. In particular, the reported allocation pattern is an observation under a specified structural model and radial permutation; an agent must not silently turn that input fact into an identified biological allocation rule or measured transport mechanism.

The next discovery cycle should test why that observation arises and whether it survives the measurement process. Adding more graph descriptors is unlikely to be the best use of the data. A calibrated analysis of when image-derived network conclusions remain identifiable could be valuable across fungal imaging methods. A later experiment predicting and observing the effect of a specific perturbation would offer a stronger biological contribution.

The dataset reference is the author-supplied manuscript, **Material allocation and selective redundancy in image-derived fungal soft-matter networks**, including its methods, Table 1, and embedded figures. Reported quantities are supplied context, not independently recomputed results. No original graph or TIFF was analysed here.

## Require a precise novelty question before computing

Fungal graphs, construction cost, weighted efficiency, redundancy, and network robustness have substantial precedent. Bebber and colleagues already compared fungal topology and material placement with network references ([FNG-001](https://doi.org/10.1098/rspb.2007.0459)). Aguilar-Trigueros and colleagues analysed weighted traits at both microscopic and macroscopic scales ([FNG-006](https://doi.org/10.1038/s43705-021-00085-1)). These are direct comparisons for any new graph-based discovery proposal.

The suggestion that previous work generally had poorer imaging is too broad. The 2025 study by Oyarte Galvez and colleagues combined large-scale time-resolved network imaging with cytoplasmic trajectories ([FNG-007](https://doi.org/10.1038/s41586-025-08614-x)). Better nominal magnification alone does not establish greater biological information or a novel method.

The more defensible opening is the particular combination of organism, developmental stage, complete colony geometry, width measurements, repair provenance, and explicit uncertainty. Establish uniqueness by a comparison table containing organism, growth environment, temporal sampling, physical pixel size, optical resolution, field completeness, crossing validation, biological replication, and functional measurement. Distinguish a new dataset, an improved measurement, a new empirical regularity, and a new mechanism. Each requires different evidence.

## Priority 1 Make the result independent of graph drawing choices

The methods retain degree-2 bend vertices to preserve geometry. That is appropriate for storing a polyline, but an algorithm can accidentally interpret these points as additional biological entities. Whether the existing implementation already removes this dependency must be checked in its code; the manuscript alone cannot settle it.

### Node-averaged efficiency changes when a line gains a vertex

A shortest path between fixed endpoints is unchanged if an edge of resistance 10 is replaced by two series edges of resistance 5. However, global efficiency averaged over all vertices has a different denominator and additional source-target pairs. A curved hypha with more bend vertices can consequently receive more statistical weight than a straight hypha of equal physical length. Root-to-all-node efficiency has the same problem. The effect is mathematical, not evidence of fungal behaviour.

Choose the target measure explicitly: biologically meaningful junctions and tips, a fixed set of registered landmarks, or a reproducible spatial sampling measure. Preserve the same target locations when comparing reconstructions and nulls. If using points distributed along length, specify a physical sampling scale and treatment of arbitrarily close pairs; a naive continuous average of reciprocal distances can be singular. Store geometric points as edge metadata unless they have an independently justified biological role.

### The minimum spanning forest can also change

Consider a three-edge cycle with resistances 10, 9, and 8. Kruskal's minimum spanning tree removes the edge with resistance 10. Divide that physical edge into two series segments with resistance 5 each. The underlying route still has resistance 10, but the graph algorithm now removes the edge with resistance 9. Which material is called redundant has changed merely because one curve acquired an extra vertex.

That issue can propagate into H1's material baseline, H3's cycle-closing edge set, and the claimed concentration of benefits. The remedy is to compute the biological backbone on canonical chains between protected biological junctions, tips, and root contacts, with total series resistance and material accumulated along each chain. Keep the ordered polyline, parallel routes, and self-loops. Do not reduce a multigraph to a simple graph by silently dropping duplicate endpoints.

A required regression should subdivide arbitrary geometry edges while preserving total length, resistance, volume, and target locations. Biological summaries and fixed-terminal distances should remain unchanged after canonicalisation. The companion graph tool provides synthetic checks for this problem; it does not certify the original graph export.

## Priority 2 Treat extraction as a measurement model

An overlay that looks convincing at colony scale is necessary but insufficient. A single false bridge can connect two large regions, create a cycle, or shorten many paths while barely changing a segmentation overlap score. Conversely, many pixel disagreements along a correctly connected tube might have little topological effect.

The manuscript's depth-composed image is a projection, and the individual focal planes were not retained. A visible crossing is not sufficient to establish cytoplasmic continuity. Vision can identify a questionable crossing or poor mask alignment; it cannot recover unrecorded depth or establish membrane fusion from ambiguous evidence. Maintain an explicit unresolved state and compute conclusions across plausible connectivity alternatives.

Keep the existing accepted human repair decisions and their provenance intact. A sensitivity analysis can compare prespecified alternative graph scenarios without overwriting that canonical record. Record graph-level bridges separately from pixels added to a mask, and preserve the exact path, endpoint IDs, source image coordinates, and decision identity. A previously accepted connection is not permission for the model to invent nearby connections.

Quantify both random quality-control cases and scientifically influential cases. Sampling only disputed or high-centrality edges estimates risk in that selected subset, not the cohort-wide error rate. The vision protocol describes separate denominators and immutable evidence packets.

### Width error matters nonlinearly

For the assumed single-tube resistance index proportional to radius to the power minus four, a 10% overestimate of radius changes resistance by a factor of approximately 0.683; a 10% underestimate changes it by approximately 1.524. A common calibration factor may cancel from a within-colony ratio, but spatially varying errors will not generally cancel.

Moreover, resistance computed from the mean radius is not usually the same as resistance integrated along a varying tube:

\[
R_{\mathrm{local}} \propto \int_0^L r(s)^{-4}\,ds
\quad\text{whereas}\quad
R_{\mathrm{mean}} \propto L\,\overline r^{-4}.
\]

Narrow segments can dominate the first quantity. The discrepancy is a direct consequence of the nonlinear weighting. Test it where local cross-sections are available, while distinguishing genuine constrictions from measurement noise. An optical outer diameter is also not automatically the conducting lumen diameter. Septa, wall thickness, shape, and active transport remain unmeasured model assumptions.

The agreement between hybrid and EDT widths is useful but both derive from the same mask. It cannot reveal all shared segmentation biases. Audit fallback fractions by both edge count and length; a rule that assigns a positive fallback to every missing edge can produce 100% numeric coverage without 100% measured width coverage.

## Priority 3 Separate access, transport, and material economics

The manuscript correctly calls shortest-path resistance a structural proxy. Keep that qualification in titles, captions, and agent verdicts. In a passive resistor analogy, currents can split across parallel routes. A shortest-path calculation uses only the best route for a pair. Neither model measures living cytoplasmic transport without validation.

Growth-induced flow models already connect changing geometry to mass conservation ([FNG-002](https://doi.org/10.1098/rspb.2010.0735)); transport on graphs also has advection-diffusion treatments ([FNG-003](https://doi.org/10.1103/PhysRevE.86.021905)). Choosing such a model is an assumption to test against independent observations, not a new biological discovery.

For example, two parallel paths of resistance 10 have shortest-path resistance 10 but effective resistance 5. Removing one path has no shortest-path cost while doubling effective resistance. Thus an edge with negligible shortest-path gain can still matter to the passive network model. This example is mathematical and does not prove that either model describes the fungus.

Similarly, cylindrical volume is a useful structural quantity, not a directly measured metabolic construction or maintenance cost. H1's subtraction of logarithmic material cost from logarithmic efficiency gain assigns equal weight to two proportional changes. That is a defensible chosen index, but it does not establish the organism's objective. Report a trade-off curve over declared cost weights and alternative structural cost definitions rather than interpreting one negative score as a failed biological optimisation.

### The virtual root needs a routing audit

The adapter is computational scaffolding, yet its resistance is based on centroid distance and the maximum measured width. Verify separately that global biological-to-biological paths cannot take an unintended shortcut through that adapter. Excluding adapter edges from the material sum or endpoint list does not itself prevent their use inside a path.

Compare a clearly defined multisource distance from the verified contacts with the current adapter policy for rooted objectives. Handle zero source distance explicitly. For a flow model, specify pressure or injection boundary conditions at the contacts; do not infer those conditions from the word root. Hold the chosen boundary conditions fixed across each treatment-reference comparison.

## Priority 4 The null must isolate the proposed mechanism

The radial matched permutation answers a specific question about exchanging observed cross-sectional states inside broad radial groups. It preserves several important quantities, but it can disrupt local width continuity, branch-order dependencies, correlations with segment length, and measurement uncertainty. Those destroyed relations could explain an observed advantage without strategic global allocation.

A diagnostic hierarchy should include the current null, chain-level permutations, and conditional models preserving prespecified local geometric or developmental relationships. Residual permutations are valid only when their exchangeability assumptions are defensible. More constraints do not automatically make a null better: conditioning on a variable that embodies the mechanism of interest can remove the effect being tested. State the estimand and what each null removes before comparing them.

Recompute canonical biological chains before constructing exchangeability units. Permuting different bend segments of a single hypha independently can manufacture width jumps and make both the allocation and the null representation-dependent. Report actual efficiency ratios or differences with uncertainty, the number of exchangeable chains, frozen material fraction, and null mixing diagnostics. A percentile at the maximum of 1,000 draws is not an estimate of how large the biological effect is.

The 31 colonies have already informed these hypotheses. Any improved null chosen after inspecting their results is a discovery analysis. Freeze its final specification before applying it to genuinely new independent cultures. Do not rename the same observations a confirmation set after a retrospective split.

## Priority 5 Address the actual replication hierarchy

The absence of plate, batch, and culture identifiers does more than restrict strain-medium comparisons. Cohort-level tests that treat all 31 colonies as independent also rely on a hierarchy the manifest cannot establish. Colonies from a common plate can share conditions and dependence even when the hypothesis concerns within-colony null percentiles.

Keep the per-colony results and descriptive consistency. Label population-level p-values as conditional on independence that cannot be verified, recover the records where possible, and obtain new plate-level replication for confirmation. Do not fabricate plate IDs from image filenames or substitute six strain-medium labels for six independent experimental units. Those labels are conditions, not necessarily independent batches.

For future data, assign culture, batch, plate, colony, image, field, and timepoint IDs before imaging. Split by the highest level capable of leaking the intended target. If the target is generalisation to new cultures, a colony split is insufficient. If the target is prediction within a tracked colony, separate temporal windows and prevent future frames from entering features. The selection of clear, isolated colonies also defines the population to which conclusions can be extended.

## Priority 6 H3 needs a matched comparison and complete accounting

An edge's benefit when added to a chosen tree is not its removal effect in the full network. Redundant routes interact, and a different admissible spanning tree can give a different set of fundamental cycles. Therefore the current H3 is a useful descriptive decomposition of one baseline, not a unique allocation of causal importance.

The top-10% share is especially sensitive when few edges have positive gains. With one positive edge, the share is 100% and its within-positive-set Gini is zero by construction. Report the number of positive edges, the rounding rule, total candidate edges, and numerical zero tolerance. Compare the concentration statistic with the same statistic under a matched null, including its small-denominator behaviour.

Computationally unavailable large graphs cannot be treated as a random subset. Report completion by graph size, cycle rank, group, and QC level. Use a prespecified approximation and validate its error on tractable instances before applying it broadly. A computation limit is not a negative result and must not become a zero.

## What the available image examples can establish

The embedded figures were inspected visually. Figure 1 provides a useful colony-to-graph overview, and Figure S1 illustrates marked differences in density and image appearance across the six groups. Those observations motivate stratified QC; they do not independently validate any edge.

Figure 1C shows grey mask-like regions with accepted red bridge traces. Without the corresponding raw bright-field crop at the same coordinates, a vision agent cannot verify that the bridge follows visible hyphae. The harness therefore needs raw crop, mask, and graph overlay separately, with coordinate bounds and no occluding annotation. Whole-colony thumbnails cannot validate individual junctions or widths in dense regions. Audit overlays should distinguish true junctions from geometric bend points if both appear as vertices.

## Decision for the next cycle

Use the existing work as discovery context and preserve its original artifacts. First test subdivision invariance, topology and width uncertainty, adapter routing, and null-model plausibility. Then promote one stable, practically meaningful prediction to a newly acquired plate-level experiment. If an attractive effect disappears under these checks, record that result as useful boundary knowledge and select the next question; do not keep changing the test until it passes.
