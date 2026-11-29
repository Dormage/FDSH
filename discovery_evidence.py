"""Deterministic source grounding for review citations; never fuzzy acceptance.

Legacy exact substrings remain valid. Formatting recovery preserves internal
characters, relative indentation and literal contents. New review contracts use
one physical source line; only lines longer than the excerpt budget may use a
token-aligned fragment. Similarity is used solely to explain rejected evidence.
"""

import difflib
import hashlib
import io
import json
import re
import token
import tokenize


EXCERPT_LIMIT = 1500


class EvidenceReport(list):
    """Successfully grounded citations, distinct from arbitrary validator lists."""


class EvidenceError(ValueError):
    def __init__(self, issues, matches=()):
        self.issues = self.errors = list(issues)
        self.invalid_paths = [issue["path"] for issue in self.issues]
        self.matches = EvidenceReport(matches)
        super().__init__("source evidence mismatch: " + json.dumps(self.issues, ensure_ascii=False,
                                                                  sort_keys=True))


EvidenceMismatch = EvidenceError


def _sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _lines(text):
    """Physical lines only: Unicode separators inside literals are not newlines."""
    return [(match.start(), match.group().rstrip("\r\n"), match.group())
            for match in re.finditer(r"[^\r\n]*(?:\r\n|\r|\n|$)", text)
            if match.group()]


def physical_lines(text):
    """Raw line bodies for rendering anchors with the matcher's line numbering."""
    return [body for _offset, body, _raw in _lines(text)]


def _position(lines, offset):
    left, right = 0, len(lines)
    while left < right:
        middle = (left + right) // 2
        if lines[middle][0] <= offset:
            left = middle + 1
        else:
            right = middle
    index = max(0, left - 1)
    return (index + 1, offset - lines[index][0] + 1) if lines else (1, 1)


def _newline_map(text):
    result, offsets, index = [], [], 0
    while index < len(text):
        offsets.append(index)
        result.append("\n" if text[index] == "\r" else text[index])
        index += 2 if text[index:index + 2] == "\r\n" else 1
    offsets.append(len(text))
    return "".join(result), offsets


def _occurrences(source, excerpt):
    position = source.find(excerpt)
    while position >= 0:
        yield position, position + len(excerpt)
        position = source.find(excerpt, position + 1)


def _lexical_spans(source, source_file):
    """Return literal and indivisible-token spans, or refuse normalization."""
    lines = _lines(source)
    def offset(position):
        row, column = position
        return lines[row - 1][0] + column if row <= len(lines) else len(source)
    literals, tokens = [], []
    try:
        if source_file == "spec":
            json.loads(source)
            for match in re.finditer(r'"(?:[^"\\]|\\.)*"|\b(?:true|false|null)\b|-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?', source):
                tokens.append(match.span())
                if match.group().startswith('"'):
                    literals.append(match.span())
        else:
            interpolation = []
            for item in tokenize.generate_tokens(io.StringIO(source).readline):
                if item.type == token.ERRORTOKEN and item.string.strip():
                    return None
                start, end = offset(item.start), offset(item.end)
                name = token.tok_name.get(item.type, "")
                if name in ("FSTRING_START", "TSTRING_START"):
                    interpolation.append(start)
                if name in ("FSTRING_END", "TSTRING_END") and interpolation:
                    span = interpolation.pop(), end
                    literals.append(span)
                    tokens.append(span)
                if item.type == token.STRING:
                    literals.append((start, end))
                if item.type in (token.NAME, token.NUMBER, token.STRING, token.OP, tokenize.COMMENT):
                    tokens.append((start, end))
            if interpolation:
                return None
    except (ValueError, SyntaxError, tokenize.TokenError):
        return None
    return literals, tokens


def _literal_mask(source, spans):
    mask = bytearray(len(source) + 1)
    for start, end in spans:
        mask[start:end] = b"\1" * (end - start)
    return mask


def _format_window(window, quoted, mask):
    """Allow outer whitespace only, with one constant space-indent delta."""
    deltas = set()
    changes = set()
    for (offset, original, _raw), copied in zip(window, quoted):
        if original == copied:
            if original.strip(" \t"):
                deltas.add(0)
            continue
        left = len(original) - len(original.lstrip(" \t"))
        right = len(original.rstrip(" \t"))
        qleft = len(copied) - len(copied.lstrip(" \t"))
        qright = len(copied.rstrip(" \t"))
        if original[left:right] != copied[qleft:qright]:
            return None
        if not original.strip(" \t"):
            if any(mask[offset:offset + len(original) + 1]):
                return None
            changes.add("blank_line_outer_whitespace")
            continue
        if original[:left] != copied[:qleft]:
            # Tabs can change relative block indentation in context. Never
            # infer a tab width or edit indentation belonging to a literal.
            if ("\t" in original[:left] + copied[:qleft] or any(mask[offset:offset + left])
                    or offset > 0 and mask[offset - 1]):
                return None
            changes.add("common_space_margin")
        deltas.add(left - qleft)
        if original[right:] != copied[qright:]:
            # A continuation backslash must be immediately followed by the
            # newline. Adding/removing trailing spaces changes Python syntax.
            if original[:right].endswith("\\"):
                return None
            if any(mask[offset + right:offset + len(original) + 1]):
                return None
            changes.add("trailing_outer_whitespace")
    return sorted(changes) if len(deltas) <= 1 else None


def _character(text, index):
    if index >= len(text):
        return {"repr": "<end>", "codepoint": None}
    return {"repr": repr(text[index]), "codepoint": f"U+{ord(text[index]):04X}"}


def _diagnostic(source, excerpt, source_line, source_file, source_name, reason):
    lines = _lines(source)
    quote, quote_offsets = _newline_map(excerpt)
    count = max(1, len(_lines(quote)))
    starts = set()
    if type(source_line) is int and 1 <= source_line <= len(lines):
        starts.add(source_line - 1)
    else:
        anchors = sorted(set(re.findall(r"[A-Za-z_][A-Za-z_0-9]{2,}", quote)), key=lambda value: (-len(value), value))[:8]
        for anchor in anchors:
            for start, _end in _occurrences(source, anchor):
                row = _position(lines, start)[0] - 1
                starts.update(range(max(0, row - min(count, 16) + 1), row + 1))
                if len(starts) >= 128:
                    break
            if len(starts) >= 128:
                break
        if not starts:
            starts.update(range(min(128, len(lines))))
    candidates = []
    for index in sorted(starts)[:128]:
        window = lines[index:index + count]
        raw = "".join(row[2] for row in window).rstrip("\r\n")
        normalized, raw_offsets = _newline_map(raw)
        score = difflib.SequenceMatcher(None, quote[:2000], normalized[:2000], autojunk=False).ratio()
        candidates.append((score, -index, raw, normalized, window, raw_offsets))
    diagnostic = {"reason": reason, "source_file": source_file, "source_name": source_name,
                  "requested_source_line": source_line, "source_sha256": _sha(source),
                  "comparison": "diagnostic candidate only; similarity never authorizes acceptance"}
    if candidates:
        _score, negative_index, raw, candidate, window, raw_offsets = max(candidates, key=lambda value: value[:2])
        first = next((index for index, pair in enumerate(zip(quote, candidate)) if pair[0] != pair[1]),
                     min(len(quote), len(candidate)))
        row = quote[:first].count("\n") + 1
        column = first - quote.rfind("\n", 0, first)
        source_offset = window[0][0] + raw_offsets[min(first, len(raw_offsets) - 1)]
        quote_offset = quote_offsets[min(first, len(quote_offsets) - 1)]
        diagnostic.update(candidate_lines=[1 - negative_index, len(window) - negative_index],
                          candidate_excerpt=raw[:EXCERPT_LIMIT],
                          candidate_excerpt_truncated=len(raw) > EXCERPT_LIMIT,
                          first_difference={"normalized_excerpt_character_offset": first,
                                            "excerpt_character_offset": quote_offset,
                                            "excerpt_utf8_byte_offset": len(excerpt[:quote_offset].encode("utf-8")),
                                            "source_character_offset": source_offset,
                                            "source_utf8_byte_offset": len(source[:source_offset].encode("utf-8")),
                                            "excerpt_line": row,
                                            "excerpt_column": column, "submitted": _character(excerpt, quote_offset),
                                            "source": _character(source, source_offset)})
    return diagnostic


def match_excerpt(source, excerpt, *, source_file, item_path, item_id=None,
                  source_line=None, require_line=False, source_name=None):
    """Ground one citation, returning exact raw locations or a typed mismatch."""
    source_name = source_name or source_file
    lines = _lines(source)
    normalized, offsets = _newline_map(source)
    quoted, _ = _newline_map(excerpt)
    nlines = _lines(normalized)
    qlines = _lines(quoted)
    candidates, method, changes = [], "exact_substring", []
    lexical, lexed = None, False
    reason = "quotation is not a contiguous excerpt of the supplied source"
    valid_line = source_line is None or type(source_line) is int and 1 <= source_line <= len(lines)
    hint_line = source_line if type(source_line) is int and 1 <= source_line <= len(lines) else None
    if not excerpt.strip():
        reason = "quotation must contain non-whitespace source text"
    elif len(excerpt) > EXCERPT_LIMIT:
        reason = f"source_excerpt must fit the {EXCERPT_LIMIT}-character citation budget"
    elif require_line and (not valid_line or source_line is None):
        reason = "source_line must identify an existing one-based physical source line"
    elif require_line and (len(qlines) != 1 or "\n" in quoted):
        reason = "line-anchor evidence must quote one physical line without a newline"
    else:
        for start, end in _occurrences(source, excerpt):
            row = _position(lines, start)[0]
            if require_line and row != source_line:
                continue
            if require_line:
                body = lines[row - 1][1]
                if len(body) <= EXCERPT_LIMIT and excerpt != body:
                    continue
                if len(body) > EXCERPT_LIMIT:
                    if not lexed:
                        lexical, lexed = _lexical_spans(normalized, source_file), True
                    norm_start = nlines[row - 1][0] + start - lines[row - 1][0]
                    norm_end = norm_start + len(excerpt)
                    if lexical is None or any(a < norm_start < b or a < norm_end < b for a, b in lexical[1]):
                        reason = "a long-line fragment must not cut through an operator, name, number, string or comment"
                        continue
            candidates.append((start, end))
        if not candidates and not require_line:
            for start, end in _occurrences(normalized, quoted):
                raw_start, raw_end = offsets[start], offsets[end]
                if hint_line is None or _position(lines, raw_start)[0] == hint_line:
                    candidates.append((raw_start, raw_end))
            if candidates:
                method, changes = "line_endings", ["line_endings"]
        if not candidates and qlines:
            if not lexed:
                lexical, lexed = _lexical_spans(normalized, source_file), True
            if lexical is not None:
                mask = _literal_mask(normalized, lexical[0])
                for index in range(len(nlines) - len(qlines) + 1):
                    if hint_line is not None and index + 1 != hint_line:
                        continue
                    window = nlines[index:index + len(qlines)]
                    transform = _format_window(window, [row[1] for row in qlines], mask)
                    if transform is not None:
                        start = offsets[window[0][0]]
                        end = offsets[window[-1][0] + len(window[-1][1])]
                        candidates.append((start, end))
                        changes = transform + (["line_endings"] if "\r" in source or "\r" in excerpt else [])
                if candidates:
                    method = "outer_whitespace"
        if candidates and (method == "exact_substring" or len(candidates) == 1):
            start, end = candidates[0]
            first_line, first_column = _position(lines, start)
            last_line, last_column = _position(lines, max(start, end - 1))
            raw = source[start:end]
            return {"item_path": item_path, "item_id": item_id, "source_file": source_file,
                    "source_name": source_name, "source_sha256": _sha(source), "method": method,
                    "anchor_contract": "explicit_line" if require_line else "legacy_substring",
                    "legacy_source_line_ignored": not require_line and method == "exact_substring" and source_line is not None,
                    "normalizations": changes, "source_line_start": first_line, "source_line_end": last_line,
                    "source_column_start": first_column, "source_column_end": last_column,
                    "source_line_sha256": _sha(lines[first_line - 1][2]),
                    "raw_excerpt": raw, "raw_excerpt_sha256": _sha(raw),
                    "submitted_excerpt_sha256": _sha(excerpt), "candidate_count": len(candidates)}
        if len(candidates) > 1:
            reason = "formatting-normalized quotation is ambiguous; provide source_line or an exact unique quotation"
        elif require_line and valid_line and source_line is not None and len(lines[source_line - 1][1]) <= EXCERPT_LIMIT:
            reason = "quote the complete named physical line; only outer whitespace may differ"
    diagnostic = _diagnostic(source, excerpt, source_line, source_file, source_name, reason)
    diagnostic.update(item_path=item_path, item_id=item_id)
    issues = [{"path": item_path + "/" + field, "message": reason, "diagnostic": diagnostic}
              for field in ("source_file", "source_excerpt", "source_line")]
    raise EvidenceError(issues)


def validate_evidence(output, available, *, require_line=False, source_names=None):
    """Check well-formed citation tuples even if unrelated JSON shape is invalid.

    Malformed collections/non-record rows belong to the schema validator. An
    incomplete citation tuple invalidates its three fields together, so shape
    repair cannot freeze an ungrounded sibling file/excerpt. A partial report
    is never sufficient to accept the complete model response.
"""
    matches, issues = EvidenceReport(), []
    if not isinstance(output, dict):
        return matches
    source_names = source_names or {}
    for group in ("checks", "findings", "carried_finding_checks"):
        rows = output.get(group)
        if not isinstance(rows, list):
            continue
        for index, item in enumerate(rows):
            if not isinstance(item, dict):
                continue
            filename, excerpt = item.get("source_file"), item.get("source_excerpt")
            path = f"/{group}/{index}"
            identity = item.get("check_id", item.get("finding_id"))
            try:
                if not isinstance(filename, str) or not isinstance(excerpt, str):
                    raise EvidenceError([{"path": path + "/" + field,
                                          "message": "citation requires both a supplied source_file and a string source_excerpt",
                                          "diagnostic": {"item_path": path, "item_id": identity}}
                                         for field in ("source_file", "source_excerpt", "source_line")])
                if require_line and "source_line" in item and type(item["source_line"]) is not int:
                    raise EvidenceError([{"path": path + "/" + field,
                                          "message": "source_line must be a one-based integer when supplied",
                                          "diagnostic": {"source_file": filename, "item_path": path,
                                                         "item_id": identity}}
                                         for field in ("source_file", "source_excerpt", "source_line")])
                if filename not in available:
                    diagnostic = {"source_file": filename, "source_name": source_names.get(filename, filename),
                                  "item_path": path, "item_id": identity, "available_sources": sorted(available)}
                    raise EvidenceError([{"path": path + "/" + field,
                                          "message": "source_file is not supplied to this review task",
                                          "diagnostic": diagnostic}
                                         for field in ("source_file", "source_excerpt", "source_line")])
                matches.append(match_excerpt(available[filename], excerpt, source_file=filename,
                    source_name=source_names.get(filename), item_path=path, item_id=identity,
                    source_line=item.get("source_line"), require_line=require_line))
            except EvidenceError as exc:
                issues.extend(exc.issues)
    if issues:
        raise EvidenceError(issues, matches)
    return matches
