# A research programme for fungal image graphs

The immediate priority is to establish which conclusions survive uncertainty in the image-to-graph measurement. The strongest longer-term contribution would connect those robust structural predictions to new, independently acquired observations or interventions.

Read these documents in order:

1. [Discovery assumptions](DISCOVERY_ASSUMPTIONS.md): measurement assumptions from the dataset description that the harness must check before testing new ideas.
2. [Research programme](RESEARCH_PROGRAM.md): ranked questions, falsifiers, feasible analyses of existing data, and experiments requiring new data.
3. [Visual quality control](VISION_QC_PROTOCOL.md): what a vision model must actually see, how cases are selected, and when it must abstain.
4. [Graph interchange contract](GRAPH_CONTRACT.md): an explicit adapter format and executable checks for subdivision sensitivity. This is a new interchange contract, not a claim that the unpublished graph files already use this schema.

The [literature corpus](../corpus/fungal_networks/README.md) is the offline research reference. Its source IDs identify evidence with a defined organism, measurement scale, design, and access depth; they are not universal truth labels.

## Evidence available for the discovery design

The manuscript is a reference for the available data and questions already explored; these documents are not a peer review or a proposed manuscript rewrite. Its text and embedded figures were read to identify useful discovery tasks. The original TIFFs, masks, graph exports, plate records, and experiment result tables were not supplied to this checkout, and no new biological result was calculated from them. Potential implementation issues are conditional until checked against the graph-extraction repository and original artifacts.

All current observations already discussed in the manuscript belong to the discovery set. Calling a retrospective subset a blind holdout does not remove prior exposure. The accompanying harness can enforce auditable workflow boundaries, but neither it nor three copies of the same model can certify biological correctness, causal identification, or global novelty.
