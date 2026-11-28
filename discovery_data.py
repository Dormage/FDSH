"""Deterministic profiling of explicitly declared, permitted development inputs.

This module does not decide what an exported graph means. In particular it does
not reinterpret a degenerate ``active`` flag, choose a topology, infer a width
join, convert units, or relax a stopping rule. The caller must first materialize
the permitted lab view and supply its manifest; original L0 paths are never
searched. Statistics describe those visible copies, not an unseen full dataset.

Minimal contract (JSON):
{
  "format": "fdsh-data-contract-v1",
  "graph_definition": {"status": "unresolved", "description": "Exporter edge semantics need review."},
  "edge_fields": {"id": "id", "active": "active", "parent_edge_id": "parent_edge_id"},
  "denominator": {"kind": "all_declared_edges"},
  "colonies": [{"id": "c1", "split": "development", "edges": "graphs/c1/edges.jsonl"}]
}

Optional width_fields declares key, value, unit, and accepted={field,equals}.
Each profiled colony then names widths, plus mapping unless edge_fields.width_key
explicitly names its join key. mapping_fields declares graph_id and width_key.
Mappings are one graph ID to at most one width key. Several graph IDs may share
one width key, but that sharing is reported, not counted as independent samples.
String IDs remain exact; integer IDs are rendered in base ten, allowing a CSV
column to name an integer JSON ID. Floats, booleans, nulls and empty IDs are invalid.
"""

from collections import Counter, defaultdict
import copy
import csv
import hashlib
import io
import json
import math
from pathlib import Path, PurePosixPath


FORMAT = "fdsh-data-contract-v1"
MAX_COLONIES = 256
MAX_FILE_BYTES = 64 * 1024 * 1024
MAX_TOTAL_BYTES = 256 * 1024 * 1024
MAX_RECORDS = 1_000_000


class DataContractError(ValueError):
    pass


def _canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def _digest(value):
    return hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest()


def _json(text):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise DataContractError("duplicate JSON object key")
            result[key] = value
        return result

    def finite(value):
        result = float(value)
        if not math.isfinite(result):
            raise DataContractError("nonfinite JSON number")
        return result

    def invalid(value):
        raise DataContractError("nonfinite JSON constant")

    return json.loads(text, object_pairs_hook=unique, parse_float=finite, parse_constant=invalid)


def _text(value, name):
    if not isinstance(value, str) or not value.strip() or len(value) > 500:
        raise DataContractError(f"{name} must be a nonempty string of at most 500 characters")
    return value


def _keys(value, allowed, required, name):
    if not isinstance(value, dict):
        raise DataContractError(f"{name} must be an object")
    if set(value) - set(allowed) or set(required) - set(value):
        raise DataContractError(f"{name} has missing or unknown keys")


def _relative(value, name):
    value = _text(value, name)
    path = PurePosixPath(value)
    if (path.is_absolute() or "\\" in value or any(part in ("", ".", "..") for part in value.split("/"))
            or any(char in value for char in "*?[]\x00")):
        raise DataContractError(f"{name} must be an explicit relative path without traversal or globs")
    return value


def _predicate(value, name):
    _keys(value, ("field", "equals"), ("field", "equals"), name)
    _text(value["field"], name + ".field")
    target = value["equals"]
    if (target is not None and type(target) not in (str, int, bool, float)
            or type(target) is float and not math.isfinite(target)):
        raise DataContractError(f"{name}.equals must be a finite JSON scalar")


def validate_contract(document):
    """Validate explicit names and choices; do not validate their biological meaning."""
    _keys(document, ("format", "graph_definition", "edge_fields", "width_fields", "mapping_fields",
                     "denominator", "colonies"),
          ("format", "graph_definition", "edge_fields", "denominator", "colonies"), "data contract")
    if document["format"] != FORMAT:
        raise DataContractError(f"data contract format must be {FORMAT}")
    definition = document["graph_definition"]
    _keys(definition, ("status", "description"), ("status", "description"), "graph_definition")
    if definition["status"] not in ("declared", "unresolved"):
        raise DataContractError("graph_definition.status must be declared or unresolved")
    _text(definition["description"], "graph_definition.description")
    fields = document["edge_fields"]
    _keys(fields, ("id", "active", "parent_edge_id", "width_key"), ("id",), "edge_fields")
    for name, field in fields.items():
        _text(field, "edge_fields." + name)
    denominator = document["denominator"]
    if not isinstance(denominator, dict):
        raise DataContractError("denominator must be an object")
    if denominator.get("kind") == "all_declared_edges":
        _keys(denominator, ("kind",), ("kind",), "denominator")
    elif denominator.get("kind") == "field_equals":
        _keys(denominator, ("kind", "field", "equals"), ("kind", "field", "equals"), "denominator")
        _predicate({k: denominator[k] for k in ("field", "equals")}, "denominator")
    else:
        raise DataContractError("denominator.kind must be all_declared_edges or field_equals")
    width_fields = document.get("width_fields")
    mapping = document.get("mapping_fields")
    if width_fields is not None:
        _keys(width_fields, ("key", "value", "unit", "accepted"), ("key", "value", "unit"), "width_fields")
        for field in ("key", "value", "unit"):
            _text(width_fields[field], "width_fields." + field)
        if "accepted" in width_fields:
            _predicate(width_fields["accepted"], "width_fields.accepted")
        if mapping is not None:
            _keys(mapping, ("graph_id", "width_key"), ("graph_id", "width_key"), "mapping_fields")
            for name, field in mapping.items():
                _text(field, "mapping_fields." + name)
        elif "width_key" not in fields:
            raise DataContractError("width profiling requires an explicit mapping_fields or edge_fields.width_key")
    elif mapping is not None or "width_key" in fields:
        raise DataContractError("width join fields require width_fields")
    colonies = document["colonies"]
    if not isinstance(colonies, list) or not 1 <= len(colonies) <= MAX_COLONIES:
        raise DataContractError(f"colonies must contain 1 to {MAX_COLONIES} explicit entries")
    seen, owners = set(), {}
    for colony in colonies:
        _keys(colony, ("id", "split", "edges", "widths", "mapping"), ("id", "split", "edges"), "colony")
        name = _text(colony["id"], "colony.id")
        if name in seen:
            raise DataContractError(f"duplicate colony ID: {name}")
        seen.add(name)
        if colony["split"] not in ("development", "holdout"):
            raise DataContractError(f"colony {name} requires split=development or holdout")
        if width_fields is not None and "widths" not in colony:
            raise DataContractError(f"colony {name} needs its declared widths file")
        if mapping is not None and "mapping" not in colony:
            raise DataContractError(f"colony {name} needs its declared mapping file")
        if width_fields is None and ("widths" in colony or "mapping" in colony):
            raise DataContractError(f"colony {name} has width files without width_fields")
        if mapping is None and "mapping" in colony:
            raise DataContractError(f"colony {name} has a mapping file without mapping_fields")
        for role in ("edges", "widths", "mapping"):
            if role not in colony:
                continue
            relative = _relative(colony[role], f"colony {name}.{role}")
            if relative in owners and owners[relative] != name:
                raise DataContractError("each input file must belong to one declared colony; shared files need an explicit upstream export")
            owners[relative] = name
    if not any(colony["split"] == "development" for colony in colonies):
        raise DataContractError("data contract needs at least one development colony")
    return copy.deepcopy(document)


def load_contract(path):
    path = Path(path)
    try:
        if path.stat().st_size > 512 * 1024:
            raise DataContractError("data contract exceeds 512 KiB")
        value = _json(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError) as exc:
        raise DataContractError(f"cannot read data contract: {exc}") from exc
    return validate_contract(value)


def _id(value):
    if isinstance(value, str) and value.strip():
        return value
    if type(value) is int:
        return str(value)
    return None


def _equal(left, right):
    # In Python True == 1. That is not a valid field-type conversion here.
    return type(left) is type(right) and left == right


def _value_label(value):
    if value is None:
        return "null"
    if type(value) is bool:
        return "boolean:" + ("true" if value else "false")
    if type(value) in (int, float, str):
        text = _canonical(value)
        return type(value).__name__ + ":" + text if len(text) <= 80 else type(value).__name__ + ":sha256:" + _digest(value)
    return "non_scalar:" + type(value).__name__


def _distribution(rows, field):
    counts = Counter(_value_label(row[field]) if field in row else "missing" for row in rows)
    items = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    return {"field": field, "counts": dict(items[:32]), "other_count": sum(count for _, count in items[32:]),
            "distinct_values": len(counts)}


def _width(value):
    if type(value) is bool or not isinstance(value, (str, int, float)):
        return None
    try:
        number = float(value)
    except (ValueError, OverflowError):
        return None
    return number if math.isfinite(number) and number > 0 else None


def profile_visible_view(view_root, view_manifest, contract):
    """Profile only explicit development files present in a permitted lab view.

    ``view_manifest`` is the return value of lab.materialize_split. Every read
    file must be represented as rows/lines in its files map. Caller-owned source
    provenance and split permissions are not inferred from file paths.
    """
    contract = validate_contract(contract)
    root = Path(view_root).resolve()
    if not root.is_dir() or not isinstance(view_manifest, dict) or not isinstance(view_manifest.get("files"), dict):
        raise DataContractError("profiling requires an existing permitted view and its files manifest")
    if view_manifest.get("scope") != "rows":
        raise DataContractError("profiling requires a materialized visible rows view, not an opaque whole-object declaration")
    cache, fingerprints, issues, table_fields = {}, {}, [], {}
    total_bytes = 0

    def issue(code, colony, message, *, severity="error"):
        issues.append({"code": code, "colony": colony, "severity": severity, "message": message})

    def read_rows(relative):
        nonlocal total_bytes
        if relative in cache:
            return cache[relative]
        entry = view_manifest["files"].get(relative)
        if not isinstance(entry, dict) or entry.get("kind") not in ("rows", "lines"):
            raise DataContractError(f"{relative}: not a permitted rows/lines file in the view manifest")
        if (any(type(entry.get(key)) is not int or entry[key] < 0 for key in ("visible", "holdout"))
                or "written" in entry and (type(entry["written"]) is not int or entry["written"] < 0)):
            raise DataContractError(f"{relative}: malformed visible-row accounting in view manifest")
        path = root.joinpath(relative)
        if any(part.is_symlink() for part in (path, *path.parents) if part != root.parent):
            raise DataContractError(f"{relative}: symlink inputs are not permitted")
        if not path.resolve().is_relative_to(root) or not path.is_file():
            raise DataContractError(f"{relative}: missing regular file inside the permitted view")
        size = path.stat().st_size
        if size > MAX_FILE_BYTES or total_bytes + size > MAX_TOTAL_BYTES:
            raise DataContractError("declared data profiling exceeds its byte budget")
        raw = path.read_bytes()
        if len(raw) != size:
            raise DataContractError(f"{relative}: input changed during profiling")
        total_bytes += size
        fingerprints[relative] = {"sha256": hashlib.sha256(raw).hexdigest(), "bytes": size,
                                  "view": {key: entry[key] for key in ("kind", "visible", "holdout", "written", "split") if key in entry}}
        try:
            text = raw.decode("utf-8")
            if path.suffix.lower() in (".csv", ".tsv"):
                reader = csv.DictReader(io.StringIO(text, newline=""), delimiter="\t" if path.suffix.lower() == ".tsv" else ",", strict=True)
                names = reader.fieldnames
                if not names or len(set(names)) != len(names) or any(not name for name in names):
                    raise DataContractError(f"{relative}: missing or duplicate table header")
                table_fields[relative] = set(names)
                rows = list(reader)
                if any(None in row or any(value is None for value in row.values()) for row in rows):
                    raise DataContractError(f"{relative}: inconsistent table columns")
            elif path.suffix.lower() == ".jsonl":
                rows = [_json(line) for line in text.splitlines() if line.strip()]
                if any(not isinstance(row, dict) for row in rows):
                    raise DataContractError(f"{relative}: JSONL records must be objects")
            else:
                raise DataContractError(f"{relative}: profiling supports only CSV, TSV or JSONL")
        except DataContractError:
            raise
        except (UnicodeError, ValueError, csv.Error) as exc:
            raise DataContractError(f"{relative}: invalid declared input ({type(exc).__name__})") from exc
        if len(rows) > MAX_RECORDS:
            raise DataContractError(f"{relative}: record budget exceeded")
        cache[relative] = rows
        return rows

    fields, denominator = contract["edge_fields"], contract["denominator"]
    width_fields = contract.get("width_fields")
    results = []
    for colony in contract["colonies"]:
        if colony["split"] != "development":
            continue
        cid = colony["id"]
        result = {"id": cid, "status": "profiled", "files": {key: colony[key] for key in ("edges", "widths", "mapping") if key in colony}}
        results.append(result)
        try:
            rows = read_rows(colony["edges"])
            widths = read_rows(colony["widths"]) if width_fields else []
            mappings = read_rows(colony["mapping"]) if "mapping" in colony else []
        except (DataContractError, OSError) as exc:
            result["status"] = "input_error"
            issue("unreadable_declared_input", cid, str(exc))
            continue
        complete_colony_view = True
        for relative in set(result["files"].values()):
            entry = view_manifest["files"][relative]
            if entry.get("holdout", 0) or entry.get("written", entry.get("visible", 0)) < entry.get("visible", 0):
                complete_colony_view = False
                issue("partial_colony_view", cid, f"{relative}: only a subset of rows is visible; whole-colony graph/width coverage is not established.")
            elif view_manifest.get("holdout", 0) and entry.get("split") not in ("ok", "content (no key column)"):
                complete_colony_view = False
                issue("unavailable_row_split", cid, f"{relative}: the requested row split was unavailable; visible full-file fallback is not an unseen confirmation set.")
        id_counts = Counter(_id(row.get(fields["id"])) for row in rows)
        invalid_ids = id_counts.pop(None, 0)
        duplicates = {key for key, count in id_counts.items() if count > 1}
        edges = {_id(row.get(fields["id"])): row for row in rows if _id(row.get(fields["id"])) is not None}
        result["edge_rows"] = len(rows)
        result["unique_edge_ids"] = len(edges)
        result["invalid_edge_ids"] = invalid_ids
        result["duplicate_edge_ids"] = len(duplicates)
        result["missing_fields"] = {field: sum(field not in row for row in rows) for field in fields.values()}
        result["null_fields"] = {field: sum(field in row and row[field] is None for row in rows) for field in fields.values()}
        if invalid_ids or duplicates:
            issue("invalid_edge_identity", cid, "Missing/invalid or duplicate graph IDs make edge-wise denominators ambiguous.")
        for field, count in result["missing_fields"].items():
            if count:
                issue("missing_declared_edge_field", cid, f"Declared edge field {field!r} is absent in {count} rows.")
        if "active" in fields:
            result["active"] = _distribution(rows, fields["active"])
            if rows and result["active"]["counts"].get("boolean:false") == len(rows):
                issue("all_active_false", cid, "Every visible edge has boolean active=false; active==true selects no edges. Its intended semantics remain unverified.", severity="warning")
        selection_missing = 0
        if denominator["kind"] == "all_declared_edges":
            selected = set(edges)
        else:
            selection_missing = sum(denominator["field"] not in row for row in rows)
            selected = {eid for eid, row in edges.items() if denominator["field"] in row
                        and _equal(row[denominator["field"]], denominator["equals"])}
            if selection_missing:
                issue("missing_denominator_field", cid, f"The selector field is absent from {selection_missing} edge rows.")
        denominator_valid = bool(selected) and complete_colony_view and not (invalid_ids or duplicates or selection_missing)
        result["denominator"] = {"selection": copy.deepcopy(denominator), "unique_edges": len(selected), "valid": denominator_valid}
        if not selected:
            issue("empty_denominator", cid, "The explicitly selected visible denominator is empty; no width fraction or downstream statistic is defined.")
        if width_fields is None:
            continue
        valid_keys, width_key_counts = set(), Counter()
        invalid_width_rows = unaccepted_rows = missing_width_fields = 0
        accepted = width_fields.get("accepted")
        required_width_fields = [width_fields["key"], width_fields["value"]] + ([accepted["field"]] if accepted else [])
        absent_width_columns = set(required_width_fields) - table_fields.get(colony["widths"], set(required_width_fields))
        if absent_width_columns:
            issue("missing_width_column", cid, "Declared width columns absent from table header: " + ", ".join(sorted(absent_width_columns)))
        for row in widths:
            if any(field not in row for field in required_width_fields):
                missing_width_fields += 1
                continue
            if accepted and not _equal(row[accepted["field"]], accepted["equals"]):
                unaccepted_rows += 1
                continue
            key = _id(row[width_fields["key"]])
            if key is None or _width(row[width_fields["value"]]) is None:
                invalid_width_rows += 1
                continue
            valid_keys.add(key)
            width_key_counts[key] += 1
        if missing_width_fields:
            issue("missing_width_field", cid, f"Required width fields are missing from {missing_width_fields} rows.")
        joins = defaultdict(set)
        invalid_mapping_rows = unknown_graph_mapping_rows = duplicate_mapping_rows = 0
        mapping_fields = contract.get("mapping_fields")
        absent_mapping_columns = set()
        if mapping_fields:
            required_mapping_fields = set(mapping_fields.values())
            absent_mapping_columns = required_mapping_fields - table_fields.get(colony["mapping"], required_mapping_fields)
            if absent_mapping_columns:
                issue("missing_mapping_column", cid, "Declared mapping columns absent from table header: " + ", ".join(sorted(absent_mapping_columns)))
            for row in mappings:
                eid, key = _id(row.get(mapping_fields["graph_id"])), _id(row.get(mapping_fields["width_key"]))
                if eid is None or key is None:
                    invalid_mapping_rows += 1
                elif eid not in edges:
                    unknown_graph_mapping_rows += 1
                else:
                    duplicate_mapping_rows += key in joins[eid]
                    joins[eid].add(key)
        else:
            for eid, row in edges.items():
                key = _id(row.get(fields["width_key"]))
                if key is not None:
                    joins[eid].add(key)
        ambiguous = {eid for eid, keys in joins.items() if len(keys) > 1}
        if ambiguous:
            issue("ambiguous_width_mapping", cid, f"{len(ambiguous)} graph IDs map to several width keys; no aggregation rule is inferred.")
        if invalid_mapping_rows:
            issue("invalid_width_mapping", cid, f"{invalid_mapping_rows} mapping rows lack valid declared IDs.")
        if unknown_graph_mapping_rows:
            issue("mapping_outside_visible_graph", cid, f"{unknown_graph_mapping_rows} mapping rows name graph IDs absent from the visible graph.", severity="warning")
        by_width = defaultdict(set)
        for eid, keys in joins.items():
            if len(keys) == 1:
                by_width[next(iter(keys))].add(eid)
        covered = {eid for eid in selected - ambiguous if len(joins.get(eid, ())) == 1 and next(iter(joins[eid])) in valid_keys}
        join_valid = denominator_valid and not (ambiguous or invalid_mapping_rows or missing_width_fields
                                                or absent_width_columns or absent_mapping_columns)
        fraction = len(covered) / len(selected) if selected and join_valid else None
        result["widths"] = {
            "unit": width_fields["unit"], "rows": len(widths), "accepted_finite_positive_rows": sum(width_key_counts.values()),
            "distinct_measured_width_keys": len(valid_keys), "repeated_measurement_rows": sum(count - 1 for count in width_key_counts.values()),
            "invalid_or_missing_value_rows": invalid_width_rows, "unaccepted_rows": unaccepted_rows,
            "missing_field_rows": missing_width_fields, "mapping_rows": len(mappings), "invalid_mapping_rows": invalid_mapping_rows,
            "unknown_graph_mapping_rows": unknown_graph_mapping_rows, "duplicate_mapping_rows": duplicate_mapping_rows,
            "ambiguous_graph_ids": len(ambiguous), "shared_width_keys": sum(len(ids) > 1 for ids in by_width.values()),
            "unmapped_denominator_edges": sum(not joins.get(eid) for eid in selected),
            "covered_denominator_edges": len(covered), "denominator_edges": len(selected),
            "valid_for_declared_join": join_valid, "fraction": fraction,
            "missing_fraction": 1 - fraction if fraction is not None else None,
        }
    profiled = [row for row in results if row["status"] == "profiled"]
    pooled = {"edge_rows": sum(row["edge_rows"] for row in profiled),
              "unique_edges_within_colonies": sum(row["unique_edge_ids"] for row in profiled),
              "denominator_edges": sum(row["denominator"]["unique_edges"] for row in profiled),
              "profiled_colonies": len(profiled), "requested_development_colonies": len(results)}
    if "active" in fields:
        pooled["active"] = _distribution((edge for row in profiled for edge in cache[row["files"]["edges"]]), fields["active"])
    pooled["missing_fields"] = {field: sum(row["missing_fields"][field] for row in profiled) for field in fields.values()}
    if width_fields:
        width_rows = [row["widths"] for row in profiled]
        valid = len(profiled) == len(results) and all(row["valid_for_declared_join"] for row in width_rows)
        covered = sum(row["covered_denominator_edges"] for row in width_rows)
        denominator_count = pooled["denominator_edges"]
        fraction = covered / denominator_count if valid and denominator_count else None
        pooled["widths"] = {"unit": width_fields["unit"], "covered_denominator_edges": covered,
                            "denominator_edges": denominator_count, "valid_for_declared_join": valid,
                            "fraction": fraction, "missing_fraction": 1 - fraction if fraction is not None else None,
                            "aggregation": "sum of covered unique graph IDs / sum of selected unique graph IDs; not an independent sample count"}
    if contract["graph_definition"]["status"] == "unresolved":
        issue("graph_semantics_unresolved", None, "The contract has not established what the exported graph or active flag means; counts do not supply that meaning.", severity="warning")
    return {
        "format": "fdsh-data-profile-v1", "contract_sha256": _digest(contract), "contract": contract,
        "scope": "explicit development colonies; permitted visible rows only; no hypothesis test",
        "view": {key: view_manifest[key] for key in ("holdout", "scope", "mode", "key") if key in view_manifest},
        "files": fingerprints, "colonies": results, "pooled": pooled, "issues": issues,
        "excluded_holdout_colonies": [row["id"] for row in contract["colonies"] if row["split"] == "holdout"],
        "validity": {"input_contract_satisfied": not any(row["severity"] == "error" for row in issues),
                     "graph_semantics": contract["graph_definition"]["status"],
                     "scientific_verdict": None},
        "limitations": ["Declared graph meaning and field mappings are operator assertions, not inferred or independently validated.",
                        "Coverage uses the declared visible denominator; it need not equal full-data or biologically eligible coverage.",
                        "No calibration is verified. Pixel widths support quantitative pixel-space analysis, not only ranks; physical-unit claims need calibration.",
                        "Shared width keys, repeated samples, edges and colonies are not certified independent observations.",
                        "No stopping threshold, missingness mechanism or biological endpoint is chosen by this profile."],
    }


def bounded_summary(report, max_chars=18000):
    """Return bounded planning facts while retaining the full report's identity."""
    if type(max_chars) is not int or max_chars < 2048:
        raise DataContractError("summary budget must be an integer of at least 2048 characters")
    if report.get("format") != "fdsh-data-profile-v1":
        raise DataContractError("unrecognized data profile")
    contract = report["contract"]
    summary = {"report_sha256": _digest(report), "contract_sha256": report["contract_sha256"],
               "scope": report["scope"], "graph_definition": contract["graph_definition"],
               "edge_fields": contract["edge_fields"], "denominator": contract["denominator"],
               "width_fields": contract.get("width_fields"), "mapping_fields": contract.get("mapping_fields"),
               "pooled": report["pooled"], "validity": report["validity"],
               "issue_counts": dict(sorted(Counter(row["code"] for row in report["issues"]).items())),
               "issues": report["issues"][:16], "omitted_issues": max(0, len(report["issues"]) - 16),
               "colonies": report["colonies"], "omitted_colonies": 0,
               "limitations": report["limitations"]}
    summary = copy.deepcopy(summary)
    while len(_canonical(summary)) > max_chars and summary["colonies"]:
        summary["colonies"].pop()
        summary["omitted_colonies"] += 1
    while len(_canonical(summary)) > max_chars and summary["issues"]:
        summary["issues"].pop()
        summary["omitted_issues"] += 1
    if len(_canonical(summary)) > max_chars:
        raise DataContractError("data profile summary exceeds budget even without colony details")
    return summary
