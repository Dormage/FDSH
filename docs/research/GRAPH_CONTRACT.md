# Fungal graph interchange and representation checks

`fungal_graphs.py` is a small standard-library companion for checking a specific scientific failure mode: conclusions that change because a physical hypha was represented by more geometric vertices. It also makes biological routing explicitly exclude virtual root adapters. It does not extract graphs, judge crossings, infer missing widths, or parse an unspecified existing graph format.

The original extraction repository and graph exports were not available for this implementation. Write and review a mapping into this contract using the real export schema. Preserve the source graph and all accepted human repair decisions; audit outputs are derivatives, never replacements.

## Contract

The top-level `format` must be `fdsh-fungal-graph-v1`.

| Field | Meaning and requirements |
| --- | --- |
| `units` | Nonempty names for `length`, `resistance`, and `coordinates`; also `volume` if any edge provides volume. No implicit conversion is performed. |
| `nodes` | List with unique nonempty string `id` and explicit `kind`: `biological`, `geometry`, or `virtual_root`. Optional `position: [x, y]` and `protected: true`. |
| `edges` | List with unique nonempty string `id`, existing `source`/`target` IDs, explicit `kind` (`biological` or `root_adapter`), positive finite `length` and `resistance`. Optional nonnegative `volume` and ordered `polyline` from source to target. |
| `root_contacts` | List of unique biological or geometry node IDs. Use `[]` if unknown; do not invent a root. Every listed contact is protected from collapse. |

Coordinates may be negative but must be finite. Positive weights are required: an unknown edge resistance must remain outside an analysis requiring measured resistance until its handling is explicitly specified upstream. The adapter must not create an arbitrary positive value merely to satisfy this schema. Zero-length adapters require an explicit upstream boundary model rather than a hidden fallback.

Biological edges cannot connect virtual-root nodes. Each root-adapter edge joins exactly one virtual root to a listed biological contact. Multiple edges with the same endpoints are allowed and retained. Self-loops are allowed and retained. A projected crossing is connected only if the source graph explicitly supplies a shared node ID; coordinate equality never creates a connection.

`kind: geometry` means the node exists only to encode the physical route. Do not mark a real junction, tip, contact, material transition, or unresolved crossing as geometry merely because its current degree happens to be two. For these analyses, preserve material-transition points as protected if their role requires a separate endpoint; resistance must nevertheless be accumulated in series along a collapsed path.

Polylines are optional because some exports store them elsewhere. When supplied, their orientation must agree with source and target positions when positions exist. Consecutive polylines must meet within an absolute coordinate tolerance of `1e-9`; the tool rejects a mismatch rather than drawing a new bridge. If only some source edges have polylines, no partial merged polyline is presented as complete. The original records remain available in `source_edges`.

## Commands

From the repository root:

```bash
python3 fungal_graphs.py audit docs/research/examples/subdivision_altered.json
python3 fungal_graphs.py compare \
  docs/research/examples/subdivision_original.json \
  docs/research/examples/subdivision_altered.json
```

The example is a purely synthetic cycle, not a biological dataset. Its three physical route resistances are 10, 9, and 8. The altered representation divides the resistance-10 route into two resistance-5 edges with one geometry node. A raw minimum spanning tree changes total resistance from 17 to 18. Canonical biological chains restore 17 in both cases, while preserving fixed-terminal shortest paths and total material.

To create a canonical derivative of an adapted real export:

```bash
python3 fungal_graphs.py audit graph.json --canonical-out graph_canonical.json
```

The command fails if the output path already exists. It never rewrites the input. The output retains `source_nodes`, `source_edges`, ordered per-chain `provenance` with original edge IDs and traversal orientation, and `collapsed_node_ids`. `source_graph_sha256` is a hash of canonical JSON content before transformation, not a hash of the original file's whitespace-sensitive bytes. Keep the harness's original file digest as well.

## API

```python
from fungal_graphs import (
    normalize_graph,
    biological_graph,
    collapse_geometry_nodes,
    summarize_graph,
    terminal_distances,
    compare_subdivision_invariance,
)
```

All functions work on dictionaries and leave their inputs unchanged. `biological_graph` removes adapters from actual routing, not merely from a displayed edge count. `collapse_geometry_nodes(graph, protected_nodes=())` collapses only unprotected degree-two geometry vertices. Every root contact remains present. An all-geometry cycle retains a deterministic anchor and becomes a self-loop rather than disappearing.

Chain resistance and length are summed; material is summed only if every source segment has a value. A missing value stays missing. Resistance is not recomputed from an average diameter. Unknown attributes are retained in the source snapshots, not silently averaged into invented chain-level measurements.

`summarize_graph` reports biological component count, cycle rank, totals, and a resistance-weighted minimum spanning forest. Self-loops remain part of cycle rank and redundant material but cannot enter a spanning forest. Isolated biological nodes remain explicit components.

`terminal_distances` returns resistance-weighted shortest distances between specified fixed node IDs. Disconnected pairs return JSON `null`, not zero. The caller decides how disconnection contributes to a declared efficiency; this tool does not invent that scientific choice.

`compare_subdivision_invariance` canonicalises both representations, compares totals, component and cycle counts, forest cost and material, and fixed-terminal distances. Its default terminals are explicitly biological/protected nodes and root contacts. The identities must match. At most 64 terminals are evaluated by default; use a prespecified set via `--terminals` or explicitly increase `--max-terminals`. No hidden sampling or fallback is performed. Supply explicit landmarks for a graph consisting only of geometry nodes.

## What a pass means

A pass means the reported numerical invariants agree for the supplied pair under the declared tolerances. It is not a graph-isomorphism proof, a calibrated uncertainty analysis, image validation, a biological discovery, or evidence that an arbitrary simplification is safe. Missing material quantities appear under `unassessed`. Both representations can share the same biological error.

Before using canonical graphs in a scientific experiment, separately audit root contacts, original-to-final ID mappings, crossing interpretation, edge-wise width coverage, and the endpoint measure. Re-run the frozen downstream analysis on the derivative and keep its exposure status: a post-result repair is not a previously unseen confirmation.

## Regression coverage

The tests cover the subdivision counterexample, reversed polyline orientation, source identity retention, protected geometry nodes, root contacts, parallel routes, cycles and self-loops, isolated nodes, virtual-root shortcuts, invalid weights and units, unknown volume, changed terminal identities, and refusal to overwrite outputs.

```bash
python3 -m unittest discover -s tests -p test_fungal_graphs.py -v
```
