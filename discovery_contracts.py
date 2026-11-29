"""Small, dependency-free JSON contracts for recorded model responses.

The same constraints are shown to the model and checked locally. This is the
subset of JSON Schema used here, not a general JSON Schema implementation.
Scientific gates remain in discovery.py; passing a shape check is not evidence.
"""

import json
import math
import re


CONTRACT_VERSION = 2


def text(minimum=1, **extra):
    return {"type": "string", "minLength": minimum, **extra}


def strings(nonempty=False, **extra):
    return {"type": "array", "items": text(), "minItems": int(nonempty), **extra}


def obj(properties, required=None, **extra):
    return {"type": "object", "properties": properties,
            "required": list(properties) if required is None else required, **extra}


def role_schema(role, source_ids=(), hypotheses=(), packet=None, controls=(), target=None,
                runtime_limit=7200):
    if role in ("protocol_reviser", "control_adjudicator"):
        ids = [control["id"] for control in controls]
        fields = sorted(set(target or {}) | {
            "negative_controls", "robustness_checks", "algorithm_outline", "computational_budget",
            "confounders", "required_data", "unit_of_analysis", "replication_plan"})
        if role == "protocol_reviser":
            schema = role_schema("proposer", source_ids=source_ids, runtime_limit=runtime_limit)
            if target and "input_requirements" in target:
                item = schema["properties"]["hypotheses"]["items"]
                item["properties"]["input_requirements"] = {
                    "type": "object", "enum": [target["input_requirements"]]}
                item["required"].append("input_requirements")
            schema["properties"]["hypotheses"]["maxItems"] = 1
            schema["properties"]["hypotheses"]["items"]["properties"]["id"]["enum"] = [target["id"]]
            schema["properties"].update({
                "change_summary": text(20),
                "control_responses": {"type": "array", "x-id-field": "control_id", "x-required-ids": ids,
                    "items": obj({"control_id": text(enum=ids),
                                  "disposition": text(enum=["addressed", "not_applicable", "requires_new_data"]),
                                  "justification": text(20), "protocol_fields": strings(True, items=text(enum=fields))})}})
            schema["required"].extend(["change_summary", "control_responses"])
        else:
            schema = role_schema("adjudicator", hypotheses=hypotheses)
            schema["properties"]["control_checks"] = {
                "type": "array", "x-id-field": "control_id", "x-required-ids": ids,
                "items": obj({"control_id": text(enum=ids),
                              "status": text(enum=["resolved", "unresolved", "needs_new_data"]),
                              "justification": text(20), "protocol_fields": strings(True, items=text(enum=fields))})}
            schema["required"].append("control_checks")
        return schema
    if role == "proposer":
        fields = {key: text(10) for key in (
            "statement", "mechanism", "prediction", "falsifier", "unit_of_analysis",
            "difference", "primary_outcome", "baseline", "null_model", "minimum_effect",
            "stopping_rule", "replication_plan")}
        fields.update({key: strings(True) for key in (
            "required_data", "confounders", "negative_controls", "robustness_checks")})
        fields.update({"id": text(pattern=r"^H[1-9][0-9]*$"),
                       "nearest_prior_ids": strings(True, items=text(enum=sorted(source_ids))),
                       "available_now": {"type": "boolean"}, "uses_images": {"type": "boolean"}})
        required = list(fields)
        fields.update({
            "purpose": text(enum=["discovery", "algorithm", "replication", "measurement_audit",
                                   "measurement_validation", "negative_control"]),
            "data_scope": text(enum=["synthetic_only", "development_data", "prospective_data"]),
            "algorithm_outline": text(20), "computational_budget": text(10),
            "execution_parameters": obj({"seed": {"type": "integer"}, "runtime_seconds": {
                "type": "integer", "minimum": 1,
                **({"maximum": runtime_limit} if runtime_limit is not None else {})}}, **{"x-toml": True}),
            "decision": obj({"metric": text(), "operator": text(enum=["gt", "ge", "lt", "le"]),
                             "threshold": {"type": "number"}}, additionalProperties=False),
        })
        hyp = obj(fields, required, **{"x-required-when": {
            "purpose": {"algorithm": ["algorithm_outline", "computational_budget"]}}})
        return obj({"hypotheses": {"type": "array", "maxItems": 3, "items": hyp,
                                   "x-id-field": "id"}, "abstain_reason": {"type": "string"}},
                   ["hypotheses"], **{"x-empty-reason": ["hypotheses", "abstain_reason", 10]})
    if role in ("skeptic", "measurement_auditor") and not (role == "measurement_auditor" and packet):
        return obj({key: strings() for key in (
            "fatal_risks", "required_controls", "cannot_infer", "suggested_questions")})
    if role == "measurement_auditor":
        sample_ids = [s["sample_id"] for s in packet["samples"]]
        sample = obj({"sample_id": text(enum=sample_ids), "view_ids_seen": strings(True),
                      "decision": text(enum=["usable", "uncertain", "exclude_pending_human"]),
                      "requires_human": {"type": "boolean"}, "uncertainty": text(),
                      "findings": {"type": "array", "items": obj({
                          "view_id": text(), "bbox_pixels": {"type": "array", "minItems": 4,
                              "maxItems": 4, "items": {"type": "number"}},
                          "severity": text(enum=["low", "medium", "high"]),
                          "issue": text(), "reason": text()})}})
        sample["x-views-by-sample"] = {sid: [v["id"] for v in packet["views"]
                                                   if v["sample_id"] == sid] for sid in sample_ids}
        return obj({"sample_reviews": {"type": "array", "items": sample,
                   "x-id-field": "sample_id", "x-required-ids": sample_ids}, "limitations": strings(True)})
    if role == "adjudicator":
        ids = [h["id"] for h in hypotheses]
        candidate = obj({"hypothesis_id": text(enum=ids),
                         "decision": text(enum=["advance", "revise", "reject", "needs_new_data"]),
                         "reasons": strings(True), "missing_controls": strings(),
                         "risk_responses": {"type": "array", "items": obj({
                             "risk_id": text(), "explanation": text(20),
                             "handling": text(enum=["avoided_by_scope", "tested_directly", "requires_new_data"])})}},
                        ["hypothesis_id", "decision", "reasons", "missing_controls"])
        return obj({"candidates": {"type": "array", "items": candidate,
                                    "x-id-field": "hypothesis_id", "x-required-ids": ids},
                    "next_experiment": {"type": ["string", "null"], "enum": [*ids, None]},
                    "stop_reason": {"type": "string"}}, ["candidates", "next_experiment"],
                   **{"x-adjudication": True})
    if role in ("implementation_reviewer", "algorithm_reviewer", "verification_reviewer"):
        return obj({"verdict": text(enum=["aligned", "revise", "reject"]),
                    **{key: strings() for key in ("protocol_mismatches", "correctness_risks", "verification_gaps")},
                    "reason": text()})
    if role == "postmortem":
        return obj({"assessment": text(10), "evidence_ids": strings(True),
                    "implementation_problems": strings(), "scientific_limits": strings(),
                    "next_action": text(enum=["new_hypothesis", "algorithm_revision", "measurement_audit", "new_data", "stop"]),
                    "next_experiment": text()})
    raise ValueError(f"no response contract for role {role}")


def _pointer(path, key):
    return path + "/" + str(key).replace("~", "~0").replace("/", "~1")


def issues(value, schema, path=""):
    """Return all shape errors as JSON pointers and messages, without repairing."""
    errors = []
    def error(message, where=path):
        errors.append({"path": where or "/", "message": message})
    types = {"object": isinstance(value, dict), "array": isinstance(value, list),
             "string": isinstance(value, str), "integer": type(value) is int,
             "number": type(value) in (int, float) and math.isfinite(value),
             "boolean": type(value) is bool, "null": value is None}
    expected = schema.get("type")
    if expected and not any(types.get(t, False) for t in (expected if isinstance(expected, list) else [expected])):
        error(f"must have type {expected}")
        return errors
    if "enum" in schema and not any(type(value) is type(x) and value == x for x in schema["enum"]):
        error("must be one of " + json.dumps(schema["enum"]))
    if isinstance(value, str):
        if len(value.strip()) < schema.get("minLength", 0):
            error(f"must be a nonempty string (at least {schema['minLength']} characters)")
        if "maxLength" in schema and len(value) > schema["maxLength"]:
            error(f"must contain at most {schema['maxLength']} characters")
        if "pattern" in schema and not re.fullmatch(schema["pattern"], value):
            error(f"must match {schema['pattern']}")
    if type(value) in (int, float):
        if "minimum" in schema and value < schema["minimum"]:
            error(f"must be at least {schema['minimum']}")
        if "maximum" in schema and value > schema["maximum"]:
            error(f"must be at most {schema['maximum']}")
    if isinstance(value, dict):
        props = schema.get("properties", {})
        required = list(schema.get("required", []))
        for field, cases in schema.get("x-required-when", {}).items():
            if isinstance(value.get(field), str):
                required.extend(cases.get(value[field], []))
        for key in required:
            if key not in value:
                error("required field is missing", _pointer(path, key))
        for key, item in value.items():
            if key in props:
                errors.extend(issues(item, props[key], _pointer(path, key)))
            elif schema.get("additionalProperties") is False:
                error("unexpected field", _pointer(path, key))
        if "x-empty-reason" in schema:
            array, reason, minimum = schema["x-empty-reason"]
            if value.get(array) == []:
                errors.extend(issues(value.get(reason), text(minimum), _pointer(path, reason)))
        if "x-views-by-sample" in schema:
            expected_views = schema["x-views-by-sample"].get(value.get("sample_id")) if isinstance(value.get("sample_id"), str) else None
            ids = value.get("view_ids_seen")
            if expected_views is not None and isinstance(ids, list) and all(isinstance(v, str) for v in ids):
                if len(ids) != len(set(ids)) or set(ids) != set(expected_views):
                    error("must account exactly once for supplied views " + json.dumps(expected_views), _pointer(path, "view_ids_seen"))
        if schema.get("x-adjudication"):
            selected = value.get("next_experiment")
            if selected is None:
                errors.extend(issues(value.get("stop_reason"), text(), _pointer(path, "stop_reason")))
            elif isinstance(value.get("candidates"), list) and not any(isinstance(c, dict) and c.get("hypothesis_id") == selected and c.get("decision") == "advance" for c in value["candidates"]):
                error("must name a candidate with an advance decision", _pointer(path, "next_experiment"))
        if schema.get("x-toml"):
            def toml(item, at):
                if item is None:
                    error("TOML execution parameters cannot be null", at)
                if isinstance(item, (dict, list)):
                    for key, child in (item.items() if isinstance(item, dict) else enumerate(item)):
                        toml(child, _pointer(at, key))
            toml(value, path)
        if schema.get("x-obligation-assessment") is True:
            # New obligation schemas opt in explicitly. Existing role schemas
            # and their saved request bindings remain byte-for-byte unchanged.
            # Contradictory labels and dependent fields are repaired together;
            # never force the model to invent absent data to preserve a label.
            from discovery_obligations import assessment_issues
            errors.extend(assessment_issues(value, path))
    if isinstance(value, list):
        if len(value) < schema.get("minItems", 0):
            error(f"needs at least {schema['minItems']} items")
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            error(f"needs at most {schema['maxItems']} items")
        for index, item in enumerate(value):
            errors.extend(issues(item, schema.get("items", {}), _pointer(path, index)))
        key = schema.get("x-id-field")
        if key:
            ids = [item.get(key) for item in value if isinstance(item, dict) and isinstance(item.get(key), str)]
            if len(ids) != len(set(ids)):
                error(f"duplicate {key} values are not allowed")
            if "x-required-ids" in schema and set(ids) != set(schema["x-required-ids"]):
                error("must account for every proposed/supplied ID exactly once: " + json.dumps(schema["x-required-ids"]))
    return errors


def changed_valid_fields(before, after, schema, path="", invalid=None):
    """Preserve valid commitments while repairing the schema's actual holes.

    Arrays declaring ``x-id-field`` are identity collections, even when another
    row lacks an ID or the array itself has no error. Original indices are used
    only for diagnostics and for locating the original invalid fields. They
    never determine which identified record a repaired row replaces.

    Compatible duplicates can collapse; conflicting valid values cannot be
    resolved by picking one duplicate. Records with an invalid/missing ID must
    retain any valid non-ID fields when a new identity is assigned. An invalid
    non-record slot can be replaced or removed, but cannot justify additional
    generated hypotheses beyond the number of such slots.
    """
    invalid = issues(before, schema, path) if invalid is None else invalid
    invalid_paths = frozenset(row["path"] for row in invalid)

    def identified(old, new, contract, at, extra_invalid):
        id_field = contract["x-id-field"]
        item_contract = contract.get("items", {})
        id_contract = item_contract.get("properties", {}).get(id_field, {})
        required_ids = contract.get("x-required-ids")

        def partition(rows):
            groups, unbound = {}, []
            for index, item in enumerate(rows):
                value = item.get(id_field) if isinstance(item, dict) else None
                if (isinstance(value, str) and not issues(value, id_contract)
                        and (required_ids is None or value in required_ids)):
                    groups.setdefault(value, []).append((index, item))
                else:
                    unbound.append((index, item))
            return groups, unbound

        old_groups, old_unbound = partition(old)
        new_groups, new_unbound = partition(new)
        changed = []
        for identity, rows in old_groups.items():
            replacements = new_groups.get(identity, [])
            for index, item in rows:
                old_path = _pointer(at, index)
                if not replacements:
                    changed.append(_pointer(old_path, id_field))
                else:
                    # Do not silently select the last duplicate on either side.
                    # Every retained valid value must agree with every copy.
                    for _, replacement in replacements:
                        changed.extend(walk(item, replacement, item_contract,
                                            old_path, extra_invalid))

        added_ids = new_groups.keys() - old_groups.keys()
        if required_ids is None and len(added_ids) > len(old_unbound):
            # A generated identity collection has no externally supplied missing
            # members. Repairing one malformed slot may add one identity only.
            changed.append(_pointer(at, id_field))

        candidates = list(new_unbound)
        candidates.extend(row for identity in added_ids for row in new_groups[identity])
        obligations, compatible = [], []
        for index, item in old_unbound:
            if not isinstance(item, dict):
                continue
            old_path = _pointer(at, index)
            # Membership-only errors may be reported at the array, not the ID.
            # Relax precisely that invalid ID, never its valid sibling fields.
            item_invalid = extra_invalid | {_pointer(old_path, id_field)}
            if not walk(item, {}, item_contract, old_path, item_invalid):
                continue  # Nothing valid is lost by removing this malformed row.
            obligations.append(old_path)
            compatible.append([candidate for candidate, (_, replacement) in enumerate(candidates)
                               if not walk(item, replacement, item_contract, old_path, item_invalid)])

        # Match malformed-ID records without using their array positions. Each
        # new record may discharge only one old record's non-ID commitments.
        # This also handles two records where greedy first-match would fail.
        assignments = {}
        def assign(obligation, seen):
            for candidate in compatible[obligation]:
                if candidate in seen:
                    continue
                seen.add(candidate)
                previous = assignments.get(candidate)
                if previous is None or assign(previous, seen):
                    assignments[candidate] = obligation
                    return True
            return False
        for obligation, old_path in enumerate(obligations):
            if not assign(obligation, set()):
                changed.append(old_path)
        return changed

    def walk(old, new, contract, at, extra_invalid=frozenset()):
        here = at or "/"
        errors = invalid_paths | extra_invalid
        changed = []
        if isinstance(old, dict) and isinstance(new, dict):
            for key in new.keys() - old.keys():
                child = _pointer(at, key)
                if here not in errors and not any(p == child or p.startswith(child + "/") for p in errors):
                    changed.append(child)
            for key, item in old.items():
                child = _pointer(at, key)
                if key not in new:
                    if child not in errors:
                        changed.append(child)
                else:
                    changed.extend(walk(item, new[key], contract.get("properties", {}).get(key, {}),
                                        child, extra_invalid))
        elif isinstance(old, list) and isinstance(new, list):
            if contract.get("x-id-field"):
                changed.extend(identified(old, new, contract, at, extra_invalid))
            elif here not in errors:
                if len(new) > len(old):
                    changed.append(here + "/length")
                for index, item in enumerate(old):
                    child = _pointer(at, index)
                    if index >= len(new):
                        changed.append(child)
                    else:
                        changed.extend(walk(item, new[index], contract.get("items", {}), child, extra_invalid))
        elif not any(p == here or p.startswith(at + "/") for p in errors):
            if old != new or type(old) is not type(new):
                changed.append(here)
        # Invalid scalar/type/container may be replaced. Valid sibling fields
        # remain frozen, including a decision rule in the same hypothesis.
        return changed

    return sorted(set(walk(before, after, schema, path)))
