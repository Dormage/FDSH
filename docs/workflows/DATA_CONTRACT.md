# Inspect input semantics before designing an experiment

A protocol can be syntactically valid and impossible on its declared data.
For example, an `active == true` selector is empty when every stored value is
boolean false. Ignoring the selector would change the protocol; calling the
empty input a negative biological result would also be wrong.

The optional data-contract workflow makes the relevant input facts available
before planning. It freezes an explicit colony list, edge selector, field names
and width join, measures their coverage without a model, and checks a proposed
experiment's declared eligibility before DSH authoring. It does not infer what
the exporter intended or certify that generated code obeys those declarations.

## Write an explicit contract

Create `study/data_contract.json` outside frozen L0. This example is a schema
illustration: replace the colony IDs, paths and column names with the actual
registered exports. Enumerate every intended development colony; do not use a
glob or assume the study contains exactly 31 merely because an older brief did.

```json
{
  "format": "fdsh-data-contract-v1",
  "graph_definition": {
    "status": "unresolved",
    "description": "The static export's membership and active-field semantics require confirmation."
  },
  "edge_fields": {
    "id": "id",
    "active": "active",
    "parent_edge_id": "parent_edge_id"
  },
  "denominator": {"kind": "all_declared_edges"},
  "width_fields": {
    "key": "source_topological_edge_id",
    "value": "width_px",
    "unit": "pixel"
  },
  "mapping_fields": {
    "graph_id": "graph_edge_id",
    "width_key": "source_topological_edge_id"
  },
  "colonies": [
    {
      "id": "example-colony",
      "split": "development",
      "edges": "graphs/example-colony/edges.jsonl",
      "widths": "tables/example-colony/width_samples.csv",
      "mapping": "tables/example-colony/graph_to_width_key.csv"
    }
  ]
}
```

`all_declared_edges` here describes an inventory denominator. It does not declare
all exported edges to be biological hyphae. Keep `graph_definition.status`
`unresolved` until the intended analysis object has been explicitly justified.
Changing it to `declared` records an operator assertion, not an empirical check.

The alternative selector is a typed field equality:

```json
{"kind": "field_equals", "field": "active", "equals": true}
```

Boolean `true`, string `"True"` and integer `1` are distinct. The profiler never
changes this selector because it finds no matching rows. More elaborate graph
definitions should be exported as separately named derivative edge tables with
their provenance; the profiler does not guess `topological_edge_map` structure
or the meaning of `parent_edge_id`.

### Width joins

The graph-edge ID and width-sample key are separate namespaces. Supply an
explicit graph-ID-to-width-key mapping, or declare `edge_fields.width_key` when
the graph edge itself contains the documented join key. Similar-looking IDs and
a file name containing `by_topological_id` are not sufficient evidence of a join.

Each graph edge may map to at most one width key under this contract. Several
graph edges may share a key; that is reported, and does not create independent
width measurements. If the actual relationship is more complex, specify and
validate an upstream transformation rather than arbitrarily selecting a row.

Widths must be finite positive numbers. To use an explicit acceptance flag,
add, for example, `"accepted": {"field": "accepted", "equals": "yes"}` under
`width_fields`, using the real value and type. CSV cells are strings. The report
counts unique selected graph edges with accepted width observations, not the
number of width samples or mapping rows. Duplicate measurements do not inflate
coverage.

For a topology-only study, omit `width_fields`, `mapping_fields`,
`edge_fields.width_key`, and the colony `widths`/`mapping` paths. Every input
declared in a contract must be valid. Setting a hypothesis's `uses_widths=false`
avoids a width-coverage threshold, but does not excuse malformed width files
that were still included in the contract.

## Inspect without spending inference

```bash
harness_dir=/home/dormage/Documents/Research/FDSH-work
study_dir=/home/dormage/Documents/Research/FungiDSH/study

python3 "$harness_dir/discovery.py" inspect-data \
  --project "$study_dir" \
  --contract "$study_dir/data_contract.json" \
  --out "$study_dir/data_profile.json"
```

The output file must be new and outside frozen L0. The command verifies the
existing L0 lock, reads only the explicitly declared development inputs through
the same permitted-view partitioning used by `lab`, and verifies L0 again. It
does not initialize or re-lock the study, run DSH, call the model, or create a
scientific attempt.

The report includes:

- Exact declared colony membership and visible-file hashes.
- Per-colony and pooled typed `active` distributions and absent/null fields.
- Duplicate or invalid graph IDs and the selected unique-edge denominator.
- Unmapped IDs, unknown mapping IDs, duplicate mapping rows, ambiguous joins
  and shared width keys.
- Per-colony and pooled coverage under the declared selector and join.
- Explicit issues and `validity`, with `scientific_verdict: null`.

Holdout colonies are excluded before opening their files. A partial row view is
not treated as a complete colony graph: counts remain visible-only, and the
contract cannot claim full-colony coverage. Do not disable an existing holdout
to obtain a more convenient profile. Use an appropriate study design and keep
the acquisition/grouping history intact.

An `all_active_false` warning says what was observed; it does not establish a
temporal interpretation of the field. An `empty_denominator` issue means the
selected set is empty. Undefined coverage stays null. Neither is a scientific
rejection of a fungal hypothesis.

## Bind the report to planning

Add to the existing `[research]` table in `discovery.toml`:

```toml
data_contract = "data_contract.json"
```

New rounds regenerate the report from permitted inputs, save
`data_contract.json` and `data_profile.json` in the round, and include their
hashes in the frozen input receipt. A bounded summary goes to the three planning
roles and the adjudicator. The full files remain available for inspection.

Each proposed hypothesis must include `input_requirements` containing the exact
contract hash and development colony IDs, `uses_widths`,
`minimum_width_coverage`, and `coverage_scope`. For a width-dependent question,
the scope is `pooled` or `every_colony`; otherwise the coverage is null and scope
is `not_applicable`. The model-facing schema supplies the exact hash and IDs.

Before authoring, deterministic checks refuse an invalid declared input
contract, undefined coverage, or coverage below that hypothesis's frozen
minimum. Unknown graph meaning blocks a substantive discovery until clarified;
an explicit measurement audit may examine the declared export without claiming
biological meaning. A synthetic-only experiment can avoid real-data eligibility
because it must not consume those real inputs.

The design reviser cannot lower this threshold, change the colony list or
replace the contract hash. Such changes require a new explicit protocol and
remain visible in history. They do not turn previously explored data into
independent confirmation.

The same graph/width contract and observed facts reach DSH and the implementation
reviewers. Frozen-profile and L0-version checks run before each authoring,
adoption and numerical-execution handoff. Re-locking changed inputs during a
round cannot make old eligibility facts apply to a new data version. Resume
also rebuilds the profile from the saved contract and checks equality.

These checks bind declarations and measured input facts. They do not parse all
Python semantics: generated code using an extra colony, the wrong selector or
an undeclared width dependency still requires substantive implementation review
and meaningful verifier tests.
