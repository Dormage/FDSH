# Source evidence in bounded implementation review

A completed JSON response can still contain a citation that does not match the
supplied source. That is a distinct failure from an incomplete generation, a
malformed response, or a scientific blocker. A citation failure should identify
the offending field and preserve the review's other work.

The latest operator report describes the same evidence error with both low
reasoning effort and the model's default reasoning at a larger output budget.
That observation does not establish that effort caused the original failure.
The abbreviated quotation in the handoff also cannot establish which source
byte differed. The saved request, response and hash-bound source are the
appropriate diagnostic evidence.

## What the reviewer is asked to quote

Fresh review stages use the `fdsh-bounded-review-v2` task-plan format. The
reviewer receives complete named source files with explicit one-based physical
line numbers. The specification has a deterministic numbered JSON rendering.

Each check, new finding and carried-finding disposition includes:

```json
{
  "source_file": "verifier",
  "source_line": 42,
  "source_excerpt": "    gap = float((observed - baseline) / len(rows))"
}
```

This is an illustrative citation, not a line from the fungal study. The logical
source label must be one supplied to that task: `code`, `verifier` or `spec`.
The reviewer copies one complete nonblank line, excludes its displayed line
number, and JSON-escapes the string once. It must preserve operators, names,
numbers, quotes, string contents and internal spacing. It must not insert an
ellipsis, combine nonadjacent lines, wrap the line, quote a context summary or
copy the surrounding JSON representation of an older prompt.

The excerpt limit remains 1,500 characters. When the actual physical source
line exceeds that limit, a contiguous fragment is permitted only at complete
token boundaries; it cannot cut through an operator, name, number, string or
comment. A line anchor locates the cited text. It does not establish that the
reviewer's interpretation of that text is correct.

## Matching policy

The matcher first checks the actual source. Existing v1 exact substrings retain
their original validity. V2 citations additionally obey their declared line and
single-line contract.

Limited formatting recovery can identify a unique source location without
asking the model again. It permits line-ending differences and, where lexical
inspection supports it, changes to outer whitespace. A multiline quotation may
have one common space-indent shift; relative indentation must remain intact.
Outer whitespace belonging to a string literal is protected. Tabs are not
converted into a guessed number of indentation spaces.

The matcher does **not** collapse internal runs of whitespace. For example,
`"two  spaces"` and `"two spaces"` are different Python string values. Likewise,
stripping the indentation from every line can erase Python block structure.
Those transformations cannot certify a faithful quotation.

The following remain mismatches:

- Changed operators, thresholds, identifiers, literal contents or internal spaces.
- Paraphrases, omitted-line markers and rearranged or skipped lines.
- A citation assigned to an unavailable source or the wrong declared v2 line.
- Formatting recovery with multiple candidate locations and no resolving anchor.
- Formatting recovery that cannot safely inspect the relevant source syntax.

Similarity is used to produce a useful diagnostic candidate. It never grants
acceptance.

## Evidence receipts and diagnostics

Each attempted structured response with source evidence has a separate
`calls/<task-or-attempt>.evidence.json` receipt. It distinguishes JSON shape
validity from citation validity and binds its contents to the response digest.

A successful match records the logical and actual source name, full source
hash, raw cited slice, slice hash, physical line/column range, matching method
and any allowed formatting transformation. The original model response is
retained unchanged.

A mismatch identifies the JSON pointer and check/finding ID where available,
the requested source and line, a bounded candidate line range, and the first
differing character with its representation, Unicode code point and byte/character
offsets. The candidate is explicitly labelled diagnostic; it may be the closest
location rather than the location the model actually intended.

This matters because the older shape receipt could report `shape_valid=true`
while the subsequent evidence validator raised only the generic exact-excerpt
error. A valid JSON shape never established that the source evidence matched.

## Narrow citation repair

If deterministic matching cannot ground the quotation, the typed evidence error
can enter the existing bounded `schema_retries` allowance. It does not create a
new unlimited retry budget. Previously consumed schema repairs still count.

Only diagnosed citation tuples may change: `source_file`, `source_excerpt` and
`source_line`. Every check/finding ID, status, justification, category,
description, scope flag and already valid citation remains protected. Checks
are matched by their stable IDs when array order changes. A corrected citation
cannot erase a blocker or change an `unresolved` disposition to `resolved`.

The repair prompt includes the diagnostic and prior completed answer. It asks
for a faithful source citation while preserving the scientific judgment. If
that judgment cannot be supported, the model must leave the citation unresolved
instead of substituting an unrelated line. Scientific validators run separately
and remain strict. Exhausted repair allowance, unsupported evidence or a changed
valid judgment still prevents adoption.

## Continuing an existing PR6 round

The saved task plan selects the presentation contract. An existing
`fdsh-bounded-review-v1` plan retains its exact original prompts, source envelope
and response schema. Updating to v2 instructions would otherwise change the
task hash and invalidate accepted peer checkpoints. The implementation has
regression tests against the actual PR6 prompt/schema hashes.

For an unchanged pending v1 review, the updated matcher can validate the saved
completed answer directly. If the difference is safely recoverable formatting,
that task needs no new review inference. A true mismatch instead becomes a
narrow citation repair, subject to the remaining allowance. Successful peer
tasks, original responses, pending checkpoint and plan remain intact.

The latest reported configuration uses 196,608 planning tokens, 65,536 reviewer
tokens and the model's default reasoning effort. This citation fix does not
require lowering those budgets or adding an effort override. Keep the settings
saved for this particular round. The read-only command checks continuation
eligibility; detailed citation receipts are produced when the saved responses
are validated during continuation, before any needed repair call.

Inspect the existing round without inference first, using its original model
and reasoning-effort settings:

```bash
python3 discovery.py resume-review --project /absolute/path/study \
  --round r20261129T123811-55378519
```

When the endpoint is idle, continue explicitly:

```bash
python3 discovery.py resume-review --project /absolute/path/study \
  --round r20261129T123811-55378519 --dsh-profile headless --timeout 900 --execute
```

These commands do not reset continuation grants, compaction attempts or
correctness revisions. They do not authorize another numerical attempt after
adoption or execution. Do not edit the old source, task plan, accepted response
or checkpoint to make it pass. Read the new evidence receipt if matching or
repair still stops the review.

The reported private round has not been inspected by the repository maintainer.
The migration is tested with controlled HTTP responses, real lab/DSH fixture
operations and a retained negative numerical verdict. Eligibility on the
private study still depends on its actual frozen evidence.
