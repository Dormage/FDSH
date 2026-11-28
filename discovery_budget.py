"""Shared, deterministic limits for generated implementation source.

The byte limit bounds the complete source sent to each implementation reviewer.
Line targets are advice for readable code, not a reason to omit registered work.
Oversized sources are measured and retained; they are never silently truncated.
"""

import codecs
from contextlib import contextmanager
import hashlib
import os
from pathlib import Path, PurePosixPath
import stat


SCRIPT_BYTE_LIMIT = 60_000
REVISION_SOURCE_BYTE_LIMIT = 512 * 1024
LINE_TARGETS = {"code": 400, "verifier": 200}
FORMAT = "fdsh-implementation-budget-v1"


class SourceBudgetError(ValueError):
    pass


def budget_prompt():
    """State the same limit enforced by inspection and review, before authoring."""
    return (
        "Implementation size contract: each declared code and verifier Python file "
        f"must be at most {SCRIPT_BYTE_LIMIT} UTF-8 bytes, including comments and whitespace. "
        "The complete files must fit before any model review. Measure the final files' "
        "byte sizes before finishing. As soft readability targets, aim for about "
        f"{LINE_TARGETS['code']} code lines and {LINE_TARGETS['verifier']} verifier lines. "
        "These line targets are not hard limits and do not override the frozen protocol. "
        "Prefer simple explicit functions and declared library calls. Avoid speculative "
        "frameworks, redundant validation and repeated defensive wrappers. Retain the "
        "registered controls, ID joins, units, finite-value and coverage checks, stopping "
        "rules, small exact algorithm tests, and independent endpoint verification. "
        "Reduce duplication and incidental implementation complexity; never drop a required computation or check "
        "to meet the budget. Do not minify code, pack statements onto lines, hide code in "
        "unreviewed helper files, or use encoded source or dynamic execution to evade "
        "review. If the frozen protocol cannot fit honestly, abstain and explain why."
    )


@contextmanager
def _source_file(root, relative):
    """Open a regular, explicitly named source without following path symlinks."""
    if (not isinstance(relative, str) or not relative
            or PurePosixPath(relative).is_absolute() or "\\" in relative
            or any(part in ("", ".", "..") for part in relative.split("/"))):
        raise SourceBudgetError("implementation source must be an explicit relative path")
    directory = None
    try:
        directory = os.open(Path(root), os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        parts = relative.split("/")
        for part in parts[:-1]:
            child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                            dir_fd=directory)
            os.close(directory)
            directory = child
        descriptor = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                             dir_fd=directory)
        try:
            if not stat.S_ISREG(os.fstat(descriptor).st_mode):
                raise SourceBudgetError("implementation source must be a regular file")
            with os.fdopen(descriptor, "rb", closefd=False) as handle:
                yield handle
        finally:
            os.close(descriptor)
    except OSError as exc:
        raise SourceBudgetError(f"cannot read implementation source {relative}: {exc}") from exc
    finally:
        if directory is not None:
            os.close(directory)


def _measure(root, relative):
    size, endings, previous = 0, 0, b""
    digest = hashlib.sha256()
    decoder = codecs.getincrementaldecoder("utf-8")("strict")
    try:
        with _source_file(root, relative) as handle:
            before = os.fstat(handle.fileno())
            remaining = before.st_size
            while remaining:
                chunk = handle.read(min(64 * 1024, remaining))
                if not chunk:
                    raise SourceBudgetError("implementation source changed while being inspected")
                remaining -= len(chunk)
                size += len(chunk)
                digest.update(chunk)
                decoder.decode(chunk)
                endings += chunk.count(b"\n") + chunk.count(b"\r") - chunk.count(b"\r\n")
                if previous == b"\r" and chunk.startswith(b"\n"):
                    endings -= 1
                previous = chunk[-1:]
            decoder.decode(b"", final=True)
            after = os.fstat(handle.fileno())
            if (handle.read(1) or size != before.st_size or before.st_size != after.st_size
                    or before.st_mtime_ns != after.st_mtime_ns):
                raise SourceBudgetError("implementation source changed while being inspected")
    except UnicodeError as exc:
        raise SourceBudgetError(f"implementation source {relative} is not valid UTF-8") from exc
    return {"path": relative, "bytes": size,
            "lines": endings + int(bool(size) and previous not in (b"\n", b"\r")),
            "sha256": digest.hexdigest(), "over_budget_bytes": max(0, size - SCRIPT_BYTE_LIMIT),
            "within_budget": size <= SCRIPT_BYTE_LIMIT,
            "fits_revision_context": size <= REVISION_SOURCE_BYTE_LIMIT}


def inspect_sources(proposal_dir, spec):
    """Measure full source with bounded memory; do not execute, modify or truncate it."""
    sources = {key: _measure(proposal_dir, spec.get(key)) for key in ("code", "verifier")}
    return {"format": FORMAT, "limit_bytes": SCRIPT_BYTE_LIMIT,
            "within_budget": all(row["within_budget"] for row in sources.values()),
            "repair_context_available": all(row["fits_revision_context"] for row in sources.values()),
            "sources": sources}


def repair_prompt(report):
    """Actionable size feedback; source is supplied separately by file handoff."""
    measured = "\n".join(
        f"- {key} ({row['path']}): {row['bytes']} bytes, {row['lines']} lines; "
        f"{row['over_budget_bytes']} bytes over the {SCRIPT_BYTE_LIMIT}-byte limit."
        for key, row in report["sources"].items())
    return ("The implementation has not received a model review because its source "
            "exceeds the implementation-review budget. This is an authoring failure, "
            "not a scientific verdict.\n" + measured + "\nRewrite a smaller, readable "
            "implementation in a fresh proposal under the identical frozen specification. "
            "Preserve the previous artifacts and every unresolved review finding. "
            "Do not weaken the verifier or change the hypothesis, inputs, thresholds or "
            "stopping rule. Full previous sources are supplied in the revision context; "
            "they have not been truncated.\n" + budget_prompt())


def read_review_sources(report, proposal_dir):
    """Return complete review bodies only within the limit and with matching hashes."""
    if report.get("format") != FORMAT or report.get("limit_bytes") != SCRIPT_BYTE_LIMIT:
        raise SourceBudgetError("unrecognized implementation source-budget report")
    files = {}
    for key in ("code", "verifier"):
        row = report["sources"][key]
        with _source_file(proposal_dir, row["path"]) as handle:
            source = handle.read(SCRIPT_BYTE_LIMIT + 1)
        if len(source) > SCRIPT_BYTE_LIMIT:
            raise SourceBudgetError(f"{key} exceeds the {SCRIPT_BYTE_LIMIT}-byte implementation-review budget")
        if len(source) != row["bytes"] or hashlib.sha256(source).hexdigest() != row["sha256"]:
            raise SourceBudgetError("implementation source changed after budget inspection")
        try:
            body = source.decode("utf-8")
        except UnicodeError as exc:
            raise SourceBudgetError("implementation source is not valid UTF-8") from exc
        files[key] = {"sha256": row["sha256"], "content": body}
    return files
