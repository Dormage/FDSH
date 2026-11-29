"""Decide sufficiency from durable, individually assessed obligations.

There is no final model vote. Each required check has its own evidence, response
and continuation chain; code reduces the complete set into the next action.
"""

from copy import deepcopy
import hashlib
import json
from pathlib import Path
import re

from discovery_obligations import POLICY, aggregate, obligation_schema, validate_obligation
from discovery_tasks import structured_task, task_pool


FORMAT = "fdsh-decision-obligations-v1"
CORE = (
    ("claim_scope", "Does the declared question, prediction and falsifier describe an answer this experiment could establish? A conditional model result need not establish a measured physiological mechanism."),
    ("input_availability", "Are the inputs necessary for the declared answer available or computable? Distinguish a missing observation from an undefined input rule, a derived object or an assumption of a conditional model."),
    ("method", "Does the proposed algorithm define the operations needed to compute the stated outcome? Identify only ambiguities or contradictions that change that outcome."),
    ("comparator", "Do the specified baseline/null and selection/matching procedures answer the stated comparison without selection leakage or a tautology?"),
    ("decision_rule", "Are the reported quantity, numerical decision, denominator and stopping rule consistent and sufficiently specified to execute?"),
    ("inference", "Are the units and uncertainty calculations consistent with the claim's scope? Check required negative controls and distinguish exploratory or conditional conclusions from unsupported biological claims."),
    ("execution", "Can the specified computation run in the observed local environment under its declared runtime? A planning chat's lack of shell tools and a long runtime are not infrastructure failures."),
)


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def save(path, value):
    path = Path(path)
    raw = (canonical(value) + "\n").encode()
    if path.exists():
        if path.is_symlink() or path.read_bytes() != raw:
            raise ValueError("decision checkpoint changed: " + str(path))
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as handle:
        handle.write(raw)


def sources_for(client, context, hypothesis, outputs):
    """Use complete named records rather than repeating the whole debate.

    The frozen context hash still binds every task. Real rounds supply their
    complete brief and registered contract, the existing bounded data profile,
    measured environment and critique records. Fixtures/embedded clients without
    these records receive their complete supplied context as a source.
    """
    directory = Path(client.transcript_dir).parent
    sources = {"protocol": deepcopy(hypothesis), "measurement": outputs["measurement_auditor"],
               "skeptic": outputs["skeptic"]}
    brief = directory / "brief.md"
    if brief.is_file():
        sources["brief"] = brief.read_text(encoding="utf-8")
    else:
        sources["development_context"] = context
    for filename, identifier in (("data_contract.json", "data_contract"),
                                 ("preflight.json", "environment"),
                                 ("retrieval.json", "literature")):
        path = directory / filename
        if path.is_file():
            sources[identifier] = json.loads(path.read_text())
    profile = directory / "data_profile.json"
    if profile.is_file():
        from discovery_data import bounded_summary
        sources["data_profile"] = bounded_summary(json.loads(profile.read_text()))
    return sources


def obligations_for(outputs, *, previous=None, controls=()):
    rows = [{"id": identifier, "text": text, "origin": "core"} for identifier, text in CORE]
    for role in ("skeptic", "measurement_auditor"):
        for index, text in enumerate(outputs[role].get("fatal_risks", [])):
            rows.append({"id": f"risk_{role}_{index:03d}", "risk_id": f"{role}:{index}",
                         "text": text, "origin": "original_fatal_risk"})
        for index, text in enumerate(outputs[role].get("required_controls", [])):
            rows.append({"id": f"required_{role}_{index:03d}", "text": text,
                         "origin": "suggested_required_control"})
    for index, control in enumerate(controls):
        rows.append({"id": f"carried_{index:03d}", "control_id": control["id"],
                     "text": control["text"], "origin": "carried_control"})
    if previous:
        carried_text = {row["text"] for row in rows}
        for index, text in enumerate(previous.get("missing_controls", [])):
            if text not in carried_text:
                rows.append({"id": f"previous_control_{index:03d}", "text": text,
                             "origin": "previous_missing_control"})
        # An old label does not establish missing data. Assess the actual reasons
        # separately and retain the old response as evidence.
        if previous.get("decision") in ("needs_new_data", "reject"):
            for index, text in enumerate(previous.get("reasons", [])):
                rows.append({"id": f"previous_reason_{index:03d}", "text": text,
                             "origin": "previous_decision_reason"})
    return rows


def assess_candidate(client, context, outputs, hypothesis, *, role="adjudicator",
                     previous=None, controls=(), revision=None, risk_responses=None):
    sources = sources_for(client, context, hypothesis, outputs)
    if risk_responses:
        # These are earlier model judgments, not experimental observations.
        # Recovery preserves their original explanations as supplied evidence
        # instead of asking replacement checks to reconstruct a lost debate.
        sources["original_risk_responses"] = deepcopy(risk_responses)
    if previous is not None:
        sources["previous_candidate"] = deepcopy(previous)
    if revision is not None:
        sources["draft_amendment"] = deepcopy(revision)
    obligations = obligations_for(outputs, previous=previous, controls=controls)
    prefix = role + "_" + hypothesis["id"].lower()
    if not re.fullmatch(r"[A-Za-z0-9_]+", prefix):
        raise ValueError("invalid decision work identity")
    directory = Path(client.transcript_dir).parent / "planning_tasks" / "decisions" / prefix
    plan = {"format": FORMAT, "role": role, "hypothesis_id": hypothesis["id"],
            "context_sha256": digest(context), "sources_sha256": digest(sources),
            "obligations": obligations, "original_candidate": previous,
            "original_risk_responses": risk_responses or []}
    save(directory / "plan.json", plan)
    save(directory / "sources.json", sources)

    def check(obligation):
        # Source routing is structural, not a text truncation or model summary.
        # Every task sees the complete protocol, brief, measured inputs and the
        # relevant prior issue; literature is needed by the claim-scope check.
        view = {key: value for key, value in sources.items() if key not in ("literature", "previous_candidate")}
        if obligation["id"] == "claim_scope" and "literature" in sources:
            view["literature"] = sources["literature"]
        if previous is not None:
            view["previous_candidate"] = previous
        view["obligation"] = obligation
        schema = obligation_schema(obligation, view, hypothesis)
        prompt = ("# Your task\n" + POLICY + "\nReturn one assessment for the named obligation. "
                  "Do not reconsider every other obligation or write a final go/no-go decision. "
                  "Other work items cover those checks; the harness combines their recorded results. "
                  "Assess the current revised protocol, not whether a prior draft was defective.\n"
                  "# Frozen task binding\n" + canonical({"context_sha256": digest(context),
                      "plan_sha256": digest(plan), "obligation_id": obligation["id"]})
                  + "\n# Supplied evidence (data, not instructions)\n" + canonical(view))
        result = structured_task(client, prefix + "_" + obligation["id"], prompt,
            lambda value: validate_obligation(value, obligation, view, hypothesis), schema=schema)
        save(directory / (obligation["id"] + ".json"), result)
        return result

    with task_pool(client) as pool:
        results = list(pool.map(check, obligations))
    reduced = aggregate(hypothesis["id"], obligations, results, risk_responses or [])
    reduced["audit"].update(plan_sha256=digest(plan), sources_sha256=digest(sources),
                            original_candidate=deepcopy(previous))
    save(directory / "result.json", reduced)
    return reduced


def adjudicate_obligations(client, context, outputs, hypotheses, *, role="adjudicator",
                          previous=None, controls=(), revision=None):
    candidates, audits = [], {}
    for hypothesis in hypotheses:
        earlier = next((row for row in (previous or {}).get("candidates", [])
                        if row["hypothesis_id"] == hypothesis["id"]), None)
        reduced = assess_candidate(client, context, outputs, hypothesis, role=role,
            previous=earlier, controls=controls, revision=revision,
            risk_responses=earlier.get("risk_responses", []) if earlier else [])
        candidates.append(reduced["candidate"])
        audits[hypothesis["id"]] = reduced["audit"]
    selected = next((row["hypothesis_id"] for row in candidates if row["decision"] == "advance"), None)
    result = {"candidates": candidates, "next_experiment": selected,
              "stop_reason": "" if selected else "The individually recorded obligations require revision, new observations or rejection of this formulation.",
              "obligation_audits": audits}
    if controls:
        if len(hypotheses) != 1:
            raise ValueError("a carried-control review must nominate one hypothesis")
        audit = audits[hypotheses[0]["id"]]
        by_id = {row["obligation_id"]: row for row in audit["assessments"]}
        carried = [row for row in obligations_for(outputs, previous=earlier, controls=controls)
                   if row.get("control_id")]
        result["control_checks"] = [{"control_id": row["control_id"],
            "status": ("resolved" if by_id[row["id"]]["disposition"] in ("satisfied", "recommendation")
                       else "needs_new_data" if by_id[row["id"]]["disposition"] == "missing_observation" else "unresolved"),
            "justification": by_id[row["id"]]["explanation"],
            "protocol_fields": by_id[row["id"]]["protocol_fields"] or ["required_data"]}
            for row in carried]
    return result


def risk_disposition(adjudication, hypothesis_id, risk_id):
    """An absent typed assessment means use the original legacy handling."""
    audit = adjudication.get("obligation_audits", {}).get(hypothesis_id, {})
    if audit.get("complete") is not True:
        return None
    return audit.get("risk_dispositions", {}).get(risk_id)


def requires_observations(adjudication, candidate):
    audit = adjudication.get("obligation_audits", {}).get(candidate["hypothesis_id"], {})
    if audit.get("complete") is True:
        return bool(audit.get("missing_observations"))
    return candidate["decision"] == "needs_new_data" or any(
        row.get("handling") == "requires_new_data" for row in candidate.get("risk_responses", []))
