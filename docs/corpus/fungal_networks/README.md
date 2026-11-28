# Offline evidence corpus for fungal network discovery

This corpus helps agents identify the nearest published work, choose meaningful comparisons and avoid overstating evidence. It is a curated starting set of **21 primary research sources**, including one explicitly nonfungal comparator, inspected on **28 November 2026**. It is not a systematic review, a full-text archive, or evidence that an unlisted hypothesis is novel. The coverage extends from 2007 through sources available online in 2026.

The source cards are **original evidence notes**, not quotations from the papers. Their front matter records the source identifier, DOI, inspected URL, access depth, evidence type and scope-limited status. Some accessible evidence consists only of abstracts or indexed excerpts; those cards cannot support methods-level claims beyond what was inspected. A DOI links a note to a paper; it does not turn the note into that paper or certify the interpretation.

## Use in FDSH

The companion `sources.json` contains bibliographic metadata. `curated_claims.json` contains one bounded claim per source in the format accepted by `lab claims add --file`. Its `quote` values are exact spans **of these notes**, and `source.quote_kind = "curator_summary"` records that distinction. They must never be displayed as quotations from the original authors. Source IDs such as `FNG-001` remain stable; the `kc-...` IDs assigned by a project depend on that project's existing claim table.

Install the corpus into the project's L0 corpus directory **before freezing L0**, then import the claims. The included claim paths assume `papers/fungal_networks/` relative to L0. A corpus installer must rewrite that prefix if a different destination is chosen. Existing locked projects need an explicitly versioned input set; do not silently add literature under an old digest. Literature is shared context, not a train/test observation. Never use a corpus file as numerical evidence for the local experiment.

A suitable project profile includes:

```toml
[profile]
prior = "corpus"
corpus = "papers/fungal_networks"
```

Use the discovery command's corpus installer when available; alternatively copy the directory before `lab init`, then run:

```bash
./lab --project /path/to/project claims add \
  --file /path/to/project/l0/papers/fungal_networks/curated_claims.json
./lab --project /path/to/project claims verify
./lab --project /path/to/project claims search "radial material allocation efficiency"
```

Preserve the project's existing profile settings when adding the two fields. A local model without web access can assess **overlap with this corpus**. It cannot perform or claim a current global novelty search. A literature-coverage gap should produce a scoped uncertainty statement or request for operator-supplied evidence, not a fabricated citation.

## Reading map

| ID | Card | Main use |
| --- | --- | --- |
| FNG-001 | [Bebber 2007](bebber_2007_transport_design.md) | Allocation and cost-matched comparisons |
| FNG-002 | [Heaton 2010](heaton_2010_growth_flow.md) | Conservation and hydraulic assumptions |
| FNG-003 | [Heaton 2012](heaton_2012_advection_delivery.md) | Transport model with external readout |
| FNG-004 | [Obara 2012](obara_2012_network_extraction.md) | Extraction precedent and baseline |
| FNG-005 | [Simonin 2012](simonin_2012_fusion_transport.md) | Fusion intervention and physiological limits |
| FNG-006 | [Aguilar-Trigueros 2022](aguilar_trigueros_2022_network_traits.md) | Trait framework and multi-objective comparisons |
| FNG-007 | [Oyarte Galvez 2025](oyarte_galvez_2025_travelling_wave.md) | Whole-network developmental and functional precedent |
| FNG-008 | [Rotheray 2008](rotheray_2008_grazing.md) | Architecture versus functional null result |
| FNG-009 | [Boddy 2010](boddy_2010_grazing_resources.md) | Resource- and time-dependent responses |
| FNG-010 | [Lee 2017](lee_2017_mesoscale.md) | Mesoscale structure and external comparison data |
| FNG-011 | [Martínez-Galicia 2023](martinez_galicia_2023_young_mycelia.md) | Early colony graph precedent |
| FNG-012 | [Aguilera López 2026](aguilera_lopez_2026_architectures.md) | Recent comparative early architecture |
| FNG-013 | [Chassereau 2025](chassereau_2025_spatiotemporal.md) | Temporal crossing disambiguation |
| FNG-014 | [Kuwata 2026](kuwata_2026_growth_inference.md) | Conditional inference of growth parameters |
| FNG-015 | [Madrigal 2026](madrigal_2026_skelpy.md) | Recent image-analysis software |
| FNG-016 | [Ledoux 2024](ledoux_2024_geomatics.md) | Spatial representation and stress discrimination |
| FNG-017 | [Fukasawa 2020](fukasawa_2020_ecological_memory.md) | Operational history dependence |
| FNG-018 | [Itani 2023](itani_2023_local_calcium.md) | Measured physiological signaling |
| FNG-019 | [Vidal-Diez de Ulzurrun 2019](vidal_2019_feature_tracker.md) | Morphological baseline tools |
| FNG-020 | [Dikec 2020](dikec_2020_whole_field.md) | Microscopic whole-field precedent |
| FNG-021 | [Tero 2010](tero_2010_physarum_comparator.md) | Nonfungal comparative algorithm only |

## Rules for interpreting the evidence

1. A successful test supports a specific claim in a specific regime. Avoid `proven`, `disproved`, `optimal`, or `universal` unless the claim actually has the corresponding mathematical or empirical warrant.
2. Replication is allowed. State whether the objective is independent replication, testing transfer to another organism, comparing mechanisms, estimating an effect more accurately, or proposing an unexplored claim. Rephrasing a known observation is not a new mechanism.
3. A nonsignificant result is not an equivalence result. Keep the null model, effect estimate, uncertainty, power and experimental context attached to it. Read FNG-008, FNG-009 and FNG-016 for qualified counterexamples rather than a list of universal rejections.
4. Separate measured quantities, derived graph quantities, simulated outcomes and biological interpretation. `Shortest-path efficiency`, `effective resistance`, `advective delivery`, `mechanical strength`, and `recovery after damage` are distinct targets.
5. Preserve scale and taxon. A cord can contain multiple hyphae; an image-derived hyphal width is not automatically a conducting lumen diameter. AM fungi, septate ascomycetes, macroscopic cord-formers and Physarum cannot silently share biological assumptions.
6. Unknown evidence stays unknown. Image visibility can justify a geometric trace without establishing cytoplasmic continuity, flow direction, local age or biological fusion. Additional resolution does not always resolve non-identifiability.
7. Extrapolations must carry an explicit prediction. Name the observation that would favor the new explanation over an established one, the unit of replication, and what result would falsify it.
8. Retain negative and failed runs. The corpus is a prior-art memory; the project's attempted-hypothesis ledger is the record of its own tests. Do not edit either to make successful proposals look more original or decisive.

## Contribution triage

These are curator recommendations, not claims already established by the cited papers.

**Low priority by itself:** another graph descriptor catalogue, generic efficiency-versus-cost comparisons, a visual claim of centralized or decentralized behavior, or a new extraction implementation without accuracy and downstream benefits. Start with the relevant reading-map entries before assigning novelty.

**Potentially useful with the existing static data:** determine which conclusions remain identifiable under plausible crossing, bridge, width, rooting and representation uncertainty; compare competing conditional null models using prospectively fixed endpoints; find an interpretable structural predictor that generalizes to independent colonies and an external dataset. The useful result may be that a popular inference is not supported at available image resolution.

**Potentially stronger with new observations:** predict the location or consequence of a local perturbation before applying it, measure a functional response, and distinguish competing growth or allocation mechanisms in a time series. The same microscopy and graphs can help choose a discriminating intervention, but cannot supply observations that were never collected.

Read the companion research critique for dataset-specific limitations and proposed experiments. The corpus intentionally does not import the attached unpublished manuscript as external supporting evidence or include its raw data.

## Maintenance

Add a source only after checking its identity, access depth and claim scope. Give it a stable new ID, write a short original note, add the exact curated span and source metadata, and rerun claim verification. Record the search and any access failures in `SEARCH_LOG.md`. Before submission of a paper, have a domain specialist check the narrow novelty claim and update the corpus against current primary literature.
