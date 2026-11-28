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


def role_schema(role, source_ids=(), hypotheses=(), packet=None, controls=(), target=None):
    if role in ("protocol_reviser", "control_adjudicator"):
        ids = [control["id"] for control in controls]
        fields = sorted(set(target or {}) | {
            "negative_controls", "robustness_checks", "algorithm_outline", "computational_budget",
            "confounders", "required_data", "unit_of_analysis", "replication_plan"})
        if role == "protocol_reviser":
            schema = role_schema("proposer", source_ids=source_ids)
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
                "type": "integer", "minimum": 1, "maximum": 7200}}, **{"x-toml": True}),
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
    """A repair may fill holes; it cannot silently rewrite a valid scientific field.

    Identified records are compared by ID, allowing the adjudicator to append
    omitted candidates without altering its existing decisions. Invalid budgets
    can change, while valid thresholds, falsifiers and supplied controls stay fixed.
    """
    invalid = issues(before, schema, path) if invalid is None else invalid
    invalid_paths = {row["path"] for row in invalid}
    changed = []
    def walk(old, new, contract, at):
        here = at or "/"
        below = any(p == here or p.startswith(at + "/") for p in invalid_paths)
        if not below:
            if old != new or type(old) is not type(new):
                changed.append(here)
            return
        if isinstance(old, dict) and isinstance(new, dict):
            for key in new.keys() - old.keys():
                child = _pointer(at, key)
                if here not in invalid_paths and not any(p == child or p.startswith(child + "/") for p in invalid_paths):
                    changed.append(child)
            for key, item in old.items():
                child = _pointer(at, key)
                if key not in new:
                    if child not in invalid_paths:
                        changed.append(child)
                else:
                    walk(item, new[key], contract.get("properties", {}).get(key, {}), child)
        elif isinstance(old, list) and isinstance(new, list):
            if len(new) > len(old) and here not in invalid_paths:
                changed.append(here + "/length")
            id_field = contract.get("x-id-field")
            if id_field and all(isinstance(x, dict) and isinstance(x.get(id_field), str) for x in old + new):
                new_by_id = {x[id_field]: x for x in new}
                old_ids = [x[id_field] for x in old]
                id_contract = contract.get("items", {}).get("properties", {}).get(id_field, {})
                if ("x-required-ids" not in contract and len(set(old_ids)) == len(old_ids)
                        and len(old) <= contract.get("maxItems", len(old))
                        and all(not issues(value, id_contract) for value in old_ids)
                        and set(new_by_id) != set(old_ids)):
                    changed.append(here + "/" + id_field)
                for index, item in enumerate(old):
                    if item[id_field] not in new_by_id:
                        changed.append(_pointer(at, index) + "/" + id_field)
                    else:
                        walk(item, new_by_id[item[id_field]], contract.get("items", {}), _pointer(at, index))
            elif here not in invalid_paths:
                for index, item in enumerate(old):
                    if index >= len(new):
                        changed.append(_pointer(at, index))
                    else:
                        walk(item, new[index], contract.get("items", {}), _pointer(at, index))
        # Invalid scalar/type/container may be replaced. Sibling fields above
        # remain frozen, including a valid decision rule in the same hypothesis.
    walk(before, after, schema, path)
    return changed
