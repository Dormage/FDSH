# Visual quality control for fungal graph evidence

## Purpose and boundary

Vision inspection is a measurement audit. It asks whether an explicitly identified graph feature has adequate image support. It cannot turn a two-dimensional projection into proof of fusion, infer actual flow from tube width, or repair missing focal planes. Ambiguous evidence remains ambiguous.

The model must receive actual image content through the configured multimodal interface. A text path to an image, a caption, or a model's assertion that it inspected a file is not evidence of inspection. The harness should record the source hash, the transmitted image hash, crop transformation, dispatch status, and response. A provider accepting an image payload still does not prove it used the pixels correctly; calibrate the model against independently labelled cases.

## Freeze the selection before looking at hypothesis effects

Use two separately reported sets:

1. A stratified random audit estimates error rates in a stated population. Record all eligible cases, stratum variables, random seed, inclusion probability, and sampled IDs. Use density, image quality, radius or width range, and existing uncertainty flags; avoid selecting on the desired result.
2. A targeted audit examines cases with high influence on the current conclusion, plus all unresolved contact and crossing cases relevant to that conclusion. Report it as a selected risk assessment. Do not use its raw disagreement rate as the whole-dataset error rate.

An edge may belong to both sets; preserve both inclusion reasons and deduplicate only the physical review work. Do not silently replace hard cases with easier crops. Existing accepted human repairs are immutable canonical decisions; a new audit can flag uncertainty or request expert follow-up without overwriting their history.

## Evidence packet

Each review case should contain:

- Stable colony, image, edge/node, and case IDs; image dimensions, orientation, pixel calibration, and graph coordinate convention.
- A whole-colony overview showing the crop location and enough surrounding context to identify the relevant branches.
- An unmodified raw crop at or near acquisition resolution.
- The aligned mask crop as a separate image.
- A transparent graph overlay with distinctive IDs and sufficiently thin lines that the underlying hypha remains visible.
- Optional width cross-sections with their start/end coordinates, sampling direction, acceptance flag, and fallback status.
- Source hashes, exact crop bounds `[x0, y0, x1, y1)`, any resize or intensity transform, and the mapping back to the original image.

Show raw pixels before the overlay to reduce confirmation from the predicted graph. Use the same field and orientation for every panel. Preserve original TIFFs; make bounded PNG/JPEG review derivatives with recorded transformations rather than asking an endpoint to accept an unsupported large TIFF. If a giant image requires tiling, use overlapping tiles and record which cases have complete local context. Never count an unreadable or omitted tile as a passed review.

The manuscript's embedded Figure 1C is a useful explanation of accepted graph-level bridges but lacks a corresponding raw bright-field crop for independent verification. Figure-sized composites and whole-colony thumbnails are insufficient evidence for individual crossings and widths.

## Display values explicitly

A binary mask stored as values 0 and 1 must not be sent as a nearly black RGB image. The `image_display.prepare_display` helper maps known 0/1 and 0/255 binary encodings to visible black and white while recording the transform. Other numeric masks require an explicit `mask_values` mapping, for example `{"0": [0, 0, 0], "1": [255, 100, 0], "2": [0, 255, 255]}`. The colors do not assign biological class names; those come from the dataset schema. Existing colored RGB masks retain their palette.

Raw high-bit or floating-point images require a documented display derivative with explicit bounds before packet creation; the helper rejects silent clipping to 8 bit. Transparent overlays require an explicit composite onto the registered raw image or an explicitly documented display background. Record all such transforms and keep the source file hash separate from the displayed derivative hash.

## Case questions

| Case | Ask the auditor | Acceptable conclusion |
| --- | --- | --- |
| Edge support | Does the centreline follow visible filamentary material throughout the crop? Where does support disappear? | Supported, unsupported interval, or unresolved |
| Crossing | Does the image resolve continuity and junction geometry, or only a projected overlap? | Visible geometric evidence; fusion remains unresolved without suitable additional evidence |
| Gap repair | Is there visible hypha along the exact proposed bridge, and are endpoints on the intended structures? | Supported path, unsupported path, or unresolved; preserve previous human decision separately |
| Root contact | Is contact visible within the registered inoculum boundary and tolerance? | Supported mapping or an explicit ambiguity; no invented single origin |
| Diameter | Do cross-sections terminate on corresponding boundaries, avoid junctions, and follow the local normal? | Measured support or identified artifact; no assumption that optical diameter equals lumen diameter |
| Tip | Is the tip visible and within the acquired field, or truncated by the image/crop? | True visible tip, field-truncated endpoint, or unresolved |

Every finding must point to image coordinates or an exact graph element. “Looks correct” is not a sufficient review record. Distinguish observation from interpretation, for example “two visible filaments cross at this location” versus “they share cytoplasm.”

## Response record

The following is a descriptive interchange example, not a fabricated real audit or an automatic approval:

```json
{
  "case_id": "example_only",
  "source_image_sha256": "replace_with_actual_digest",
  "transmitted_image_sha256": "replace_with_actual_digest",
  "crop_bounds_xyxy": [0, 0, 512, 512],
  "dispatch_verified": false,
  "case_kind": "crossing",
  "element_ids": ["replace_with_real_node_id"],
  "observations": [],
  "assessment": "unresolved",
  "reason": "No real evidence is included in this example",
  "requires_human_review": true,
  "canonical_graph_modified": false
}
```

Actual records should also include model and request IDs, prompt/configuration version, timestamp, image payload format, retrieval context hashes, and the response artifact. Keep model self-reported confidence separate from externally calibrated accuracy. Do not turn a confidence of 0.9 into a probability that a crossing is a fusion without validation.

## How the audit changes an analysis

An unsupported edge does not immediately authorise a destructive correction. Produce a review request or a versioned sensitivity scenario. A domain expert can adjudicate a new graph version with the raw evidence, recorded reason, and changed graph IDs. Re-running a frozen hypothesis on changed inputs is a new analysis with a new digest and explicit exposure status.

Unresolved cases propagate to the conclusion. For example, compute a structural statistic under both admissible crossing interpretations while holding other choices fixed. If the hypothesis verdict changes, report that the present image does not identify the conclusion. If the effect remains stable across plausible interpretations, report the scope of that robustness without claiming that the graph itself has become certain.

## Calibration and model failure checks

Create an expert-labelled evaluation set separate from prompt tuning. Include difficult real cases and known synthetic negative controls, including deliberately displaced overlays, missing crop context, false bridges, and image/text mismatch. These controls test whether the model inspects visual evidence rather than agreeing with labels.

Score sensitivity to important errors, false acceptance, abstention, localization accuracy, and calibration by case type. Report errors on the original biological hierarchy; many crops from one colony do not establish generalisation to other cultures. The same vision model used in three roles is not three independent annotations.

A failed image decode, unsupported image format, response without the required case IDs, exceeded context limit, or refusal to inspect an unclear crop is an audit failure or abstention. It must block a claim requiring that inspection until resolved, not quietly become a positive QC result.
