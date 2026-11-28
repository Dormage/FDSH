# Turning reviewer controls into an executable study

The operator's latest fungal study round returned four valid planning responses
but stopped with unresolved controls on an extraction-artifact audit. That stop
did not test DSH authoring or produce a numerical result. The full private H1,
H2 and H3 protocols are not included here; this note assesses the reported
controls and the operator-provided development brief, not unseen experiments.

The corrected example is
[fungal_development_brief.md](examples/fungal_development_brief.md). Its data
inventory and previous outcomes remain explicitly operator-reported.

## What belongs in the brief, and what belongs in the protocol

The brief should describe available observations, known limitations, provenance
and previously explored questions. A particular candidate's missing controls
belong in its versioned executable protocol. Repeating their names in the brief
does not show that an algorithm implements them, and does not justify clearing
the review gate.

Use a bounded pre-execution revision: retain the original proposal and review,
ask for concrete responses to the relevant controls, and review the revised
candidate before freezing it. Scientific revision is different from repairing
malformed JSON. It must not rewrite an already executed trial or change its
decision threshold after a result. A control that needs unavailable evidence
remains unresolved unless a defensible change of scope removes that dependency;
that scope change must be explicit in the new proposal.

Do not copy the four reported controls into every new scientific question or
budget. A synthetic correctness test, a pixel-space diagnostic and a biological
transport hypothesis have different evidence requirements.

## Assessing the four reported controls

| Reported control | Scientific value | Required qualification |
| --- | --- | --- |
| Degree-two chain contraction and an alternative junction-continuation rule | Separates geometric representation effects from sensitivity to uncertain connectivity. | Contract verified geometric subdivision nodes, not every degree-two node. Preserve biological boundaries and source mappings. An alternative rule must be implementable from declared inputs and retained as a derivative scenario; it must not silently replace accepted human repairs. |
| Calibrated widths and pixel widths, with stable flagging | Checks units and identifies sensitivity to measurement assumptions. | Unit conversion of one measurement is not an independent validation. Transform thresholds consistently. A changed decision under genuine calibration uncertainty is an audit finding, not something to tune away. |
| Call flagged edges suspect artifacts rather than proven fusion or repair | Prevents a diagnostic graph pattern from becoming a biological claim without supporting evidence. | State what the flag means and what reference would be needed to establish detection accuracy. Consistency among derivatives of the same image is not proof of correctness. |
| Human QC as pass/fail, never an independent replicate | Correctly prevents reviewers and crops from inflating biological sample size. | QC can provide labels, localized observations and ambiguous outcomes; it need not be binary. State the sampling frame and whether annotations are reused. |

### Representation and continuation

The existing [graph contract](GRAPH_CONTRACT.md) distinguishes removable geometry
vertices from biological contacts and meaningful boundaries. Fix the endpoint
measure and preserve source identities. A statistic averaged over every stored
vertex need not be invariant to adding geometric vertices: specify which
invariance is expected and which representation dependence is being measured.

The unavailable extraction code prevents claiming to rerun that pipeline with
different settings. Declared graph-level scenarios remain possible when the
exported geometry supports them. Unknown junction semantics remain unknown.

Fricker's primary software documentation notes that accidental disconnections
can affect predicted flow and robustness. That supports targeted measurement
audits; it does not validate this study's export or continuation rule. See
[Fungal Network Analysis, versioned software record](https://zenodo.org/records/14931863).

### Calibration is not another independent observation

Where a scalar calibration factor applies, `w_physical = c * w_pixels`.

Transform the threshold consistently. Agreement under this change of units is
a software property, not evidence of accurate boundaries or lumen diameter.
If calibration is uncertain or width estimators differ, report the endpoint's
sensitivity. Do not presuppose that every flag should survive.

### QC evidence and replication are separate

Human review can provide localized evidence or reference labels and can leave a
case unresolved. Selected alarming edges support targeted diagnosis, but their
disagreement fraction is not automatically an estimate for all edges. Accuracy
or missed-error claims need suitable reference sampling, including unflagged
cases when needed. See the [vision QC protocol](VISION_QC_PROTOCOL.md).

The supplied brief asserted colony independence despite missing plate
identities. That assertion is stronger than the available provenance. Preserve
colony-level grouping, report per-colony results, and state that between-colony
independence is unverified. Do not treat within-colony edge counts as new
biological replicates. Hurlbert's primary treatment of pseudoreplication explains
why sample counts do not establish independent replication of experimental
units: [Hurlbert (1984), DOI 10.2307/1942661](https://esajournals.onlinelibrary.wiley.com/doi/10.2307/1942661).

The missing hierarchy limits population-level and causal claims; it need not
block deterministic algorithm checks or descriptive within-colony comparisons.

## Simulation can be a valid experiment within its stated scope

Do not require new biological data solely because an endpoint is simulated.
Exact algorithm benchmarks, specified graph-model comparisons and sensitivity
to named reconstruction scenarios can be executable now. Their findings are
conditional or computational; they do not measure biological transport or
resilience.

Bebber and colleagues compared fungal network properties with model networks,
including efficiency and robustness measures. That is a precedent for
conditional network comparisons, not a reason to call another familiar graph
correlation novel. See [Bebber et al. (2007), DOI 10.1098/rspb.2007.0459](https://pmc.ncbi.nlm.nih.gov/articles/PMC2288531/).
By contrast, Simonin and colleagues combined fusion mutants with labelled
nutrient measurements to investigate network function. That illustrates the
additional evidence needed to evaluate actual transport:
[Simonin et al. (2012), DOI 10.1128/EC.00213-12](https://pmc.ncbi.nlm.nih.gov/articles/PMC3486018/).

Adjudicate H2 and H3 by their actual statements and endpoints. Static widths can
support structural associations and model comparison without identifying the
growth mechanism responsible. Predicting actual physiological damage tolerance
requires corresponding validation.

## Keep infrastructure validation separate

Use an explicitly labelled synthetic smoke task to test local DSH launch,
stdin transport and file authoring. Do not revise a biological hypothesis until
it is approved merely to reach that infrastructure path. Smoke-test success
establishes that the local tool path worked; it is not a discovery, an image
audit or validation of the fungal measurement.

The research objective is an informative result: a validated algorithm, a
boundary of an existing network conclusion, or a prediction for new
observations. Instability and genuinely missing data remain legitimate findings.
