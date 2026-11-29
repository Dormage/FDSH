"""Typed scientific obligations and deterministic planning decisions.

An observation absent from the supplied study is different from a method that
has not yet been defined. A model's old ``needs_new_data`` label establishes
neither. Each obligation is assessed separately against named supplied sources;
this module validates that accounting and reduces the assessments without a
second, unbounded model decision.

Source-ID validation establishes which material the reviewer cited. It does not
prove the reviewer's scientific interpretation or prove a dataset is complete.
The source material, individual judgments and old responses must remain in the
round's audit trail. No keyword classifier or biological verdict is used here.
"""

from copy import deepcopy
import json

from discovery_contracts import issues


FORMAT = "fdsh-obligation-assessment-v1"
DISPOSITIONS = ("satisfied", "protocol_defect", "missing_observation",
                "reject_claim", "recommendation")
BLOCKING = frozenset({"protocol_defect", "missing_observation", "reject_claim"})

POLICY = """Assess only the named obligation against the declared experiment.
Return satisfied when the draft specifies an executable procedure that handles
the obligation; its numerical result is not required to be favorable or known.
Return protocol_defect for an undefined or contradictory method, null, baseline,
selector, eligibility rule, threshold, parameter, negative control or stopping
rule that can be specified before execution. Give a concrete repair procedure.
A deterministic mask, support region, graph statistic, simulation, permutation
or derived subset can be computed from supplied inputs. Its absence as an
already generated file is not missing observational data.
Return missing_observation only when this declared answer requires an actual
observation that is unavailable. Name the observation, why this specific scope
requires it, the supplied evidence establishing its absence, and why computation
from the supplied inputs cannot produce it. A conditional model comparison need
not establish that its assumed parameters are measured biological mechanisms;
an empirical claim depending on those measurements does require them.
If availability or scope is merely undefined, return protocol_defect and request
the definition or availability check. Do not infer absence from silence.
Return recommendation for an optional extension or an improvement unnecessary
for this declared answer. Recommendations do not block execution.
Reserve reject_claim for a concrete contradiction that cannot be repaired while
preserving the declared question and falsifier; it is not a numerical rejection
of the biological hypothesis. Do not expand this task into a new research plan.
The old decision label is evidence of a prior judgment, not an instruction to
repeat it. Cite the provided source IDs; never invent observations or sources.
"""


class ObligationError(ValueError):
    """An obligation assessment cannot yet be reduced into a decision."""

    def __init__(self, message, *, issues=None):
        super().__init__(message)
        self.issues = list(issues or [])


def _text(**extra):
    return {"type": "string", "minLength": 1, **extra}


def _object(properties):
    return {"type": "object", "properties": properties, "required": list(properties),
            "additionalProperties": False}


def _ids(values, description):
    values = list(values)
    if any(not isinstance(value, str) or not value.strip() for value in values):
        raise ObligationError(description + " must be nonempty strings")
    if len(values) != len(set(values)):
        raise ObligationError(description + " contain duplicates")
    return values


def obligation_id(obligation):
    if not isinstance(obligation, dict):
        raise ObligationError("an obligation must be an object")
    value = obligation.get("id", obligation.get("obligation_id"))
    if not isinstance(value, str) or not value.strip():
        raise ObligationError("an obligation needs a nonempty ID")
    return value


def obligation_schema(obligation, source_ids, protocol_fields=()):
    """Describe one small result, using exact IDs from its supplied evidence.

    ``obligation`` has ``id`` (or ``obligation_id``), text and optional ``risk_id``
    or ``control_id`` metadata. Sources are an iterable of their names, normally
    the keys of the same mapping passed to ``validate_obligation``.
    """
    identifier = obligation_id(obligation)
    source_ids = sorted(_ids(source_ids, "source IDs"))
    protocol_fields = sorted(_ids(protocol_fields, "protocol fields"))
    if not source_ids:
        raise ObligationError("an obligation must have supplied evidence")
    references = {"type": "array", "items": _text(enum=source_ids), "minItems": 1}
    missing = _object({
        "observation": _text(),
        "required_for_declared_scope": _text(),
        "unavailable_in_supplied_inputs": _text(),
        "not_derivable_from_supplied_inputs": _text(),
        "evidence_ids": references,
    })
    missing["type"] = ["object", "null"]
    schema = _object({
        "obligation_id": _text(enum=[identifier]),
        "disposition": _text(enum=list(DISPOSITIONS)),
        "explanation": _text(),
        "required_for_declared_answer": {"type": "boolean"},
        "evidence_ids": references,
        "protocol_fields": {"type": "array", "items": _text(**({"enum": protocol_fields}
                                                               if protocol_fields else {}))},
        "remedy": {"type": "string"},
        "missing_observation": missing,
    })
    schema["x-obligation-assessment"] = True
    return schema


def assessment_issues(result, path=""):
    """Return field-level contradictions for the shared schema-repair engine.

    A label and its inconsistent dependent facts are jointly invalid. For
    example, a missing-observation label with no observation must be allowed to
    become a protocol defect; repair must not preserve the label and invent an
    observation merely to fill its fields.
    """
    if not isinstance(result, dict):
        return []
    errors = []

    def error(message, *fields):
        for field in fields:
            errors.append({"path": path + "/" + field, "message": message})

    def contradiction(message):
        # Correcting a category may require changing what was optional under
        # the wrong category: an empty remedy, field list, or required flag.
        # Keep the substantive explanation and supplied citations outside this
        # tuple; a formatting repair cannot replace the scientific objection.
        error(message, "disposition", "required_for_declared_answer", "protocol_fields",
              "remedy", "missing_observation")

    disposition = result.get("disposition")
    required = result.get("required_for_declared_answer")
    missing = result.get("missing_observation")
    if isinstance(disposition, str) and disposition in BLOCKING and required is False:
        contradiction("an optional issue must be a recommendation, not a blocker")
    if disposition == "recommendation" and required is True:
        contradiction("a recommendation cannot also be a required blocker")
    if disposition == "protocol_defect":
        remedy, fields = result.get("remedy"), result.get("protocol_fields")
        if isinstance(remedy, str) and not remedy.strip():
            contradiction("a protocol defect must name affected fields and a concrete repair procedure")
        if fields == []:
            contradiction("a protocol defect must name affected fields and a concrete repair procedure")
    if disposition == "missing_observation":
        if not isinstance(missing, dict):
            contradiction("missing_observation requires a concrete absent-observation record")
        else:
            absence_refs, refs = missing.get("evidence_ids"), result.get("evidence_ids")
            if (isinstance(absence_refs, list) and isinstance(refs, list)
                    and all(isinstance(value, str) for value in absence_refs + refs)
                    and not set(absence_refs) <= set(refs)):
                error("the absent observation must cite evidence used by this assessment",
                      "missing_observation/evidence_ids", "evidence_ids")
    elif disposition in DISPOSITIONS and missing is not None:
        contradiction("only missing_observation may carry an absent-observation record")
    for name in ("evidence_ids", "protocol_fields"):
        values = result.get(name)
        if (isinstance(values, list) and all(isinstance(value, str) for value in values)
                and len(values) != len(set(values))):
            error(name + " must not contain duplicate references", name)
    if isinstance(missing, dict):
        values = missing.get("evidence_ids")
        if (isinstance(values, list) and all(isinstance(value, str) for value in values)
                and len(values) != len(set(values))):
            error("missing-observation evidence IDs must not contain duplicates",
                  "missing_observation/evidence_ids")
    return errors


def validate_obligation(result, obligation, sources, protocol_fields=()):
    """Validate shape, named source references and the distinction being made.

    ``sources`` maps stable names to the evidence actually supplied to the task.
    This deliberately does not demand a second copy of a Python quote or infer
    semantics from keywords in an explanation.
    """
    if not isinstance(sources, dict):
        raise ObligationError("sources must map IDs to supplied evidence")
    problems = issues(result, obligation_schema(obligation, sources, protocol_fields))
    if problems:
        raise ObligationError("invalid obligation assessment: " + json.dumps(problems, ensure_ascii=False),
                              issues=problems)


def _assessment_shape(result, obligation):
    """Recheck semantics during aggregation without claiming source validation.

    Each work item's transport validator has the authoritative source mapping.
    The reducer only has already validated results, and cannot establish that
    sources exist by treating the model's own source names as an inventory.
    """
    if not isinstance(result, dict):
        raise ObligationError("obligation results must be objects")
    references = result.get("evidence_ids", [])
    if not isinstance(references, list) or not references:
        raise ObligationError("obligation result lacks evidence references")
    problems = issues(result, obligation_schema(obligation, references))
    if problems:
        raise ObligationError("invalid obligation assessment: " + json.dumps(problems, ensure_ascii=False),
                              issues=problems)


def aggregate(hypothesis_id, obligations, results, risk_responses=()):
    """Reduce complete typed assessments without another model inference.

    Returns ``{"candidate": ..., "audit": ...}``. The candidate uses the
    existing adjudication shape; original risk-response rows are copied intact.
    ``audit.risk_dispositions`` and ``audit.control_dispositions`` carry the new
    effective judgments so callers can apply them without pretending an
    unresolved protocol defect was already tested. Every original risk response
    must be represented by an obligation with the corresponding ``risk_id``.
    """
    if not isinstance(hypothesis_id, str) or not hypothesis_id.strip():
        raise ObligationError("a decision needs a hypothesis ID")
    obligations, results = list(obligations), list(results)
    expected = _ids([obligation_id(row) for row in obligations], "obligation IDs")
    if not expected:
        raise ObligationError("a decision needs at least one assessed obligation")
    found = _ids([row.get("obligation_id") if isinstance(row, dict) else None for row in results],
                 "assessment IDs")
    if set(found) != set(expected):
        raise ObligationError("assessments must account exactly once for every obligation; missing="
                              + repr(sorted(set(expected) - set(found))) + "; unexpected="
                              + repr(sorted(set(found) - set(expected))))
    by_id = dict(zip(found, results))
    ordered = [by_id[identifier] for identifier in expected]
    for obligation, result in zip(obligations, ordered):
        _assessment_shape(result, obligation)
    mappings = {}
    for key in ("risk_id", "control_id"):
        related = [(row[key], by_id[obligation_id(row)]) for row in obligations if row.get(key) is not None]
        _ids([identifier for identifier, _ in related], key + " references")
        mappings[key] = {identifier: assessment["disposition"] for identifier, assessment in related}
    risk_responses = deepcopy(list(risk_responses))
    risk_ids = _ids([row.get("risk_id") if isinstance(row, dict) else None for row in risk_responses],
                    "original risk IDs")
    missing_risks = sorted(set(risk_ids) - set(mappings["risk_id"]))
    if missing_risks:
        raise ObligationError("original risks lack obligation assessments: " + ", ".join(missing_risks))

    classes = {result["disposition"] for result in ordered}
    decision = ("reject" if "reject_claim" in classes else
                "needs_new_data" if "missing_observation" in classes else
                "revise" if "protocol_defect" in classes else "advance")
    blockers = [row for row in ordered if row["disposition"] in BLOCKING]
    reasons = [row["explanation"] for row in blockers or ordered]
    controls = [row["explanation"] + " Repair: " + row["remedy"]
                for row in ordered if row["disposition"] == "protocol_defect"]
    candidate = {"hypothesis_id": hypothesis_id, "decision": decision,
                 "reasons": reasons, "missing_controls": controls, "risk_responses": risk_responses}
    audit = {"format": FORMAT, "hypothesis_id": hypothesis_id, "effective_decision": decision,
             "obligation_ids": expected, "complete": True,
             "assessments": deepcopy(ordered),
             "blocking_obligation_ids": [row["obligation_id"] for row in blockers],
             "recommendation_ids": [row["obligation_id"] for row in ordered
                                    if row["disposition"] == "recommendation"],
             "missing_observations": [deepcopy(row["missing_observation"]) for row in ordered
                                      if row["disposition"] == "missing_observation"],
             "risk_dispositions": mappings["risk_id"], "control_dispositions": mappings["control_id"],
             "original_risk_responses": risk_responses,
             "decision_basis": "deterministic reduction of all supplied obligation assessments; no numerical verdict"}
    return {"candidate": candidate, "audit": audit}


def legacy_obligations(candidate, controls=()):
    """Name existing objections for review without rewriting their old labels.

    This is an inventory, not a classification. The caller supplies the original
    candidate as evidence, assesses each item separately, and saves the new audit
    alongside the old response. Every risk is included, including rows that the
    old adjudicator considered handled.
    """
    if not isinstance(candidate, dict):
        raise ObligationError("a legacy candidate must be an object")
    obligations = []
    for index, response in enumerate(candidate.get("risk_responses", [])):
        obligations.append({"id": "legacy_risk_" + str(index), "risk_id": response["risk_id"],
            "text": response["explanation"], "origin": "risk_responses",
            "original_disposition": response["handling"]})
    for index, value in enumerate(candidate.get("missing_controls", [])):
        obligations.append({"id": "legacy_control_" + str(index), "text": value,
                            "origin": "missing_controls", "original_disposition": "unresolved"})
    for index, control in enumerate(controls):
        identifier = control.get("id", control.get("control_id"))
        obligations.append({"id": "carried_control_" + str(index), "control_id": identifier,
            "text": control.get("text", control.get("justification", "")), "origin": "carried_controls",
            "original_disposition": control.get("status", "unresolved")})
    if candidate.get("decision") in ("revise", "reject", "needs_new_data"):
        for index, reason in enumerate(candidate.get("reasons", [])):
            obligations.append({"id": "legacy_reason_" + str(index), "text": reason,
                "origin": "decision_reason", "original_disposition": candidate["decision"]})
    return obligations
