"""Small planning jobs and recovery of *completed* length-limited responses.

The model keeps its configured reasoning policy.  A failed long answer is never
accepted, and a transport timeout never starts another inference here.  A proven
length completion can instead create smaller, separately checkpointed jobs.
Their merge is deterministic and goes through the original scientific validator.
"""

from copy import deepcopy
import hashlib
import json
from pathlib import Path

from discovery_contracts import issues
from discovery_tasks import structured_task, task_pool


PLANNING_FORMAT = "fdsh-planning-v2"

SUFFICIENCY_POLICY = """Planning sufficiency and execution capabilities:
Plan ONE executable next experiment, not three complete competing protocols.
An exploratory structural calculation, exact algorithm test, measurement audit,
or conditional model comparison may run when its inputs, operation, comparison,
reported outcome and stopping rule are defined. Report limitations with the
result. Confirmatory replication and biological measurements are required only
for claims that depend on them, not as prerequisites for every useful analysis.
Block only a concrete defect that would change the declared answer, unavailable
required observations, or an ambiguous executable choice. Distinguish those from
optional extensions, publication improvements and preferences. List all known
blocking obligations together and explain what procedure would resolve each.
A mask, support region, graph contraction, window set or eligible subset computed
deterministically from supplied inputs is a derived analysis object, not missing
data. Register its construction and eligibility rule, retain declared input IDs,
and report excluded and unevaluable cases with the correct denominator. An
explicit derived subset does not silently change the input contract. Derivation
cannot manufacture an unavailable physical observation.
The planning model has no shell, but the harness launches generated code in the
registered interpreter. Lack of tools in this conversation does not imply lack
of execution capability. Use the actual environment manifest for package and
interpreter facts; never invent an infrastructure limitation. A computation's
duration is an execution parameter, not a scientific reason to reject it.
Reason concisely, preserve configured reasoning, and return the requested JSON.
"""

DRAFT_AMENDMENT_POLICY = """Pre-execution design amendment:
This draft has not run. Correct its method, baseline/null, eligibility reporting,
parameters or decision definition when a concrete review finding requires it.
Record what changed and why. Preserve the nominated hypothesis ID, scientific
question, prediction, falsifier and source identities. Preserve the frozen data
contract, selector, ID mappings and declared input membership. Do not change a
previously observed result or optimize a threshold against experimental outputs.
Answer each carried obligation explicitly. A control is satisfied by a precise
executable procedure, including reporting a negative or unstable outcome; it
does not require a favorable result. Say needs_new_data only for a missing
observation, not for a definition the draft can supply. Optional improvements
belong in recommendations and do not block an executable exploratory protocol.
"""

AMENDMENT_REVIEW_POLICY = """Review this bounded amendment for sufficiency:
Recheck the carried obligations against the revised draft. Once an obligation's
procedure is specified, mark it resolved even though its numerical result is
not yet known. Do not require a successful result, independent confirmation,
extra endpoints or an expanded research project before running this experiment.
A new blocker must identify a concrete contradiction, unavailable required
observation or counterexample that invalidates this declared estimand; explain
why it was not covered by the earlier obligations. Stylistic preferences and
optional robustness expansions remain recommendations. At the final amendment,
return advance, needs_new_data, reject, or a precise unresolved protocol defect;
there is no further open-ended round of demands in this run.
"""


class PlanningIncomplete(ValueError):
    """Planning stopped with its usable checkpoints retained."""


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False,
                      separators=(",", ":"))


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def _hash_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _save_exact(path, value):
    path = Path(path)
    raw = (canonical(value) + "\n").encode()
    if path.exists():
        if path.read_bytes() != raw:
            raise PlanningIncomplete("planning recovery checkpoint changed: " + str(path))
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as handle:
        handle.write(raw)


def _validate_shape(value, schema):
    errors = issues(value, schema)
    if errors:
        raise PlanningIncomplete("planning work item violates its contract: " + canonical(errors))


def minimal_text_schema(schema):
    """Keep factual fields nonempty without arbitrary prose-length requirements.

    This only changes a fresh planning schema. It neither truncates evidence nor
    alters saved implementation-review contracts or their citation requirements.
    """
    if isinstance(schema, list):
        return [minimal_text_schema(value) for value in schema]
    if not isinstance(schema, dict):
        return schema
    result = {key: minimal_text_schema(value) for key, value in schema.items()}
    if result.get("minLength", 0) > 1:
        result["minLength"] = 1
    if "x-empty-reason" in result:
        result["x-empty-reason"][-1] = 1
    return result


def single_protocol_schema(schema):
    result = minimal_text_schema(deepcopy(schema))
    result["properties"]["hypotheses"]["maxItems"] = 1
    hypothesis = result["properties"]["hypotheses"]["items"]
    executable = ["purpose", "data_scope", "algorithm_outline", "computational_budget",
                  "execution_parameters", "decision"]
    hypothesis["required"] = list(dict.fromkeys(hypothesis["required"] + executable))
    return result


def single_protocol_prompt(prompt):
    # Preserve the rest of the supplied prompt, including any runtime guidance
    # customized by the operator.  This is a versioned prompt for *new* rounds.
    prompt = prompt.replace("Propose at most three mechanistically distinct hypotheses, algorithms",
                            "Propose at most ONE hypothesis, algorithm")
    prompt = prompt.replace("The three\ncandidate slots are alternatives, not three attempts to win a significance test.",
                            "Select the single most informative executable next step.")
    prompt = prompt.replace("All descriptive hypothesis strings, including unit_of_analysis, require at least\n"
                            "10 characters of substantive text. Name the independent unit and nesting (e.g.\n"
                            '"Colony, nested within its culture plate; plate independence is unknown").\n',
                            "Use concise, nonempty text. Name the independent unit and any known nesting; "
                            "do not pad a correct field such as Colony merely to meet a character count.\n")
    prompt = prompt.replace("execution_parameters.runtime_seconds must be an integer from 1 through 7200.\n"
                            "Use a bounded pilot, exact small cases or fewer prespecified simulations when\n"
                            "needed; never promise a full-day computation or silently change decision rules.\n",
                            "execution_parameters.runtime_seconds must be a positive integer within the "
                            "registered execution policy. There is no implicit two-hour ceiling. "
                            "Choose a realistic finite runtime and state the work and stopping rule. "
                            "A pilot is useful when uncertainty warrants one; a longer job is not "
                            "scientifically invalid because it takes time.\n")
    return prompt + "\nReturn at most ONE complete hypothesis. " + SUFFICIENCY_POLICY


def _completion(client, role):
    """Read a recorded terminal response, never infer completion from a timeout."""
    attempts = client.attempts(role)
    if not attempts:
        return None
    request = attempts[-1][1]
    response = request.with_name(request.name.replace(".request.json", ".response.json"))
    if not response.is_file():
        raise PlanningIncomplete(role + ": prior request has no completed response; no automatic replay. "
                                 "Check that endpoint work has stopped before explicitly recovering transport.")
    saved = json.loads(response.read_text())
    body = saved.get("response")
    if not isinstance(body, dict) or saved.get("response_sha256") != digest(body):
        raise PlanningIncomplete(role + ": saved response hash is missing or changed")
    if saved.get("complete") is False:
        raise PlanningIncomplete(role + ": prior stream is incomplete; no automatic replay")
    choices = body.get("choices", [])
    if len(choices) != 1 or not isinstance(choices[0], dict):
        return None
    return {"finish_reason": choices[0].get("finish_reason"),
            "request": request.name, "request_sha256": _hash_file(request),
            "response": response.name, "response_sha256": _hash_file(response),
            "usage": body.get("usage", {}),
            "content_characters": len(choices[0].get("message", {}).get("content") or "")}


def _verify_trigger(client, receipt):
    for key in ("request", "response"):
        name = receipt.get(key)
        if not isinstance(name, str) or Path(name).name != name:
            raise PlanningIncomplete("invalid planning recovery transcript path")
        path = Path(client.transcript_dir) / name
        if not path.is_file() or _hash_file(path) != receipt.get(key + "_sha256"):
            raise PlanningIncomplete("planning recovery trigger transcript changed: " + name)


def _verify_length_request(client, role, prompt, schema, receipt):
    """Use ModelClient's verifier before replacing an oversized recorded task."""
    task = prompt + "\n# Exact response contract\n" + canonical(schema)
    task += ("\nAll minLength bounds count non-whitespace text; keep reasoning concise and "
             "reserve enough output for the complete JSON. Return every required field.\n")
    identity = {key: client.config.get(key) for key in (
        "base_url", "name", "temperature", "image_derived_graphs")}
    if "reasoning_effort" in client.request_policy(role):
        identity["reasoning_effort"] = client.request_policy(role)["reasoning_effort"]
    from discovery_contracts import CONTRACT_VERSION
    binding = digest({"prompt": task, "images": [], "model": identity,
                      "contract_version": CONTRACT_VERSION})
    record = client.verify_attempt(Path(client.transcript_dir) / receipt["request"],
                                   role, binding, task, None)
    if record.get("kind") == "schema_repair":
        raise PlanningIncomplete(role + ": length limit interrupted a schema repair; earlier valid "
                                 "commitments remain binding. Resume that repair rather than re-propose them.")


def _with_length_recovery(client, role, prompt, validator, schema, recover):
    directory = Path(client.transcript_dir).parent / "planning_tasks"
    path = directory / (role + ".recovery.json")
    identity = {"format": PLANNING_FORMAT, "role": role,
                "prompt_sha256": digest(prompt), "schema_sha256": digest(schema)}
    if path.exists():
        receipt = json.loads(path.read_text())
        if any(receipt.get(key) != value for key, value in identity.items()):
            raise PlanningIncomplete(role + ": frozen planning recovery contract changed")
        _verify_trigger(client, receipt["trigger"])
        _verify_length_request(client, role, prompt, schema, receipt["trigger"])
        return recover(directory)
    terminal = _completion(client, role)
    if terminal:
        request = json.loads((Path(client.transcript_dir) / terminal["request"]).read_text())
        if terminal["finish_reason"] == "length" and request.get("kind") == "schema_repair":
            # A completed partial answer owns its valid fields. Repair the
            # missing/invalid fields across requests instead of proposing again.
            return structured_task(client, role, prompt, validator, schema=schema)
    # On explicit resume, do not repeat the already completed oversized task.
    if not terminal or terminal["finish_reason"] != "length":
        try:
            return client.structured_call(role, prompt, validator, schema=schema)
        except Exception as exc:
            if getattr(exc, "finish_reason", None) != "length":
                raise
            terminal = _completion(client, role)
            if terminal:
                request = json.loads((Path(client.transcript_dir) / terminal["request"]).read_text())
                if request.get("kind") == "schema_repair":
                    return structured_task(client, role, prompt, validator, schema=schema)
    if not terminal or terminal["finish_reason"] != "length":
        raise PlanningIncomplete(role + ": cannot prove a completed length failure")
    _verify_length_request(client, role, prompt, schema, terminal)
    _save_exact(path, {**identity, "cause": "completed_length", "trigger": terminal})
    return recover(directory)


CLAIM_FIELDS = ("id", "purpose", "data_scope", "statement", "mechanism", "prediction",
                "falsifier", "nearest_prior_ids", "difference", "available_now", "uses_images")
METHOD_FIELDS = ("primary_outcome", "baseline", "null_model", "unit_of_analysis", "required_data",
                 "algorithm_outline", "computational_budget", "execution_parameters", "decision",
                 "input_requirements")


def _partial_hypothesis_schema(schema, fields, *, abstain):
    full = schema["properties"]["hypotheses"]["items"]
    props = {name: deepcopy(full["properties"][name]) for name in fields}
    item = {"type": "object", "properties": props,
            "required": [name for name in full["required"] if name in fields],
            "additionalProperties": False}
    # Algorithm-specific requirements belong to the method work item, not the
    # earlier claim. The complete scientific contract is checked after merging.
    if "purpose" in props and "algorithm_outline" in props:
        item.update({key: deepcopy(value) for key, value in full.items() if key.startswith("x-")})
    if not abstain:
        return item
    return {"type": "object", "required": ["hypotheses", "abstain_reason"],
            "additionalProperties": False,
            "properties": {"hypotheses": {"type": "array", "maxItems": 1, "items": item},
                           "abstain_reason": {"type": "string"}},
            "x-empty-reason": ["hypotheses", "abstain_reason", 1]}


def propose_one(client, context, prompt, schema, validator):
    """One complete proposal; a proven length failure splits its field groups."""
    schema = single_protocol_schema(schema)
    prompt = context + "\n# Your task\n" + single_protocol_prompt(prompt)

    def recover(directory):
        properties = schema["properties"]["hypotheses"]["items"]["properties"]
        first = [name for name in CLAIM_FIELDS if name in properties]
        method = [name for name in METHOD_FIELDS if name in properties]
        remaining = [name for name in properties if name not in first and name not in method]
        plan = {"format": PLANNING_FORMAT, "role": "proposer", "schema_sha256": digest(schema),
                "parts": [{"name": "claim", "fields": first}, {"name": "method", "fields": method},
                          {"name": "controls", "fields": remaining}]}
        _save_exact(directory / "proposer.plan.json", plan)
        claim_schema = _partial_hypothesis_schema(schema, first, abstain=True)
        claim = structured_task(client, "proposer_claim", context + "\n# Your task\n" + SUFFICIENCY_POLICY
            + "\nThe full proposal ended at its output limit. Supply only ONE core claim and the fields "
              "requested here. Do not design every control or write code in this work item. "
              "Use hypotheses=[] with an honest abstain_reason if no claim is viable.",
            lambda value: _validate_shape(value, claim_schema), schema=claim_schema)
        if not claim["hypotheses"]:
            validator(claim)
            _save_exact(directory / "proposer.merged.json", claim)
            return claim
        hypothesis = dict(claim["hypotheses"][0])
        for name, fields in (("method", method), ("controls", remaining)):
            if not fields:
                continue
            partial = _partial_hypothesis_schema(schema, fields, abstain=False)
            draft = deepcopy(hypothesis)
            answer = structured_task(client, "proposer_" + name, context + "\n# Your task\n"
                + SUFFICIENCY_POLICY + "\nComplete only the requested " + name + " fields for this ONE claim. "
                  "Earlier fields are fixed commitments; do not replace them or invent results. "
                  "Give a concrete minimal executable procedure, not an expanded research program.\n"
                + "# Existing draft (data)\n" + canonical(draft),
                lambda value: _validate_shape(value, partial), schema=partial)
            overlap = set(hypothesis) & set(answer)
            if overlap:
                raise PlanningIncomplete("split proposer attempted to rewrite committed fields: "
                                         + ", ".join(sorted(overlap)))
            hypothesis.update(answer)
        result = {"hypotheses": [hypothesis], "abstain_reason": ""}
        _validate_shape(result, schema)
        validator(result)
        _save_exact(directory / "proposer.merged.json", result)
        return result

    return _with_length_recovery(client, "proposer", prompt, validator, schema, recover)


def adjudicate(client, context, prompt, outputs, hypotheses, schema, validator, *, strategy="legacy"):
    """Recover a long adjudication by reviewing risks separately from the choice."""
    if strategy == "obligations":
        from discovery_decision import adjudicate_obligations
        result = adjudicate_obligations(client, context, outputs, hypotheses)
        validator(result)
        return result
    if strategy != "legacy":
        raise ValueError("unknown adjudication strategy")
    full_prompt = context + "\n# Role outputs\n" + canonical(outputs) + "\n# Your task\n" + prompt
    full_prompt += "\n" + SUFFICIENCY_POLICY

    def recover(directory):
        risks = [{"risk_id": f"{role}:{index}", "text": value}
                 for role in ("skeptic", "measurement_auditor")
                 for index, value in enumerate(outputs[role].get("fatal_risks", []))]
        tasks = [(hypothesis, risks[index:index + 3]) for hypothesis in hypotheses
                 for index in range(0, len(risks), 3)]
        _save_exact(directory / "adjudicator.plan.json", {
            "format": PLANNING_FORMAT, "hypotheses_sha256": digest(hypotheses),
            "outputs_sha256": digest(outputs), "risk_batches": tasks})

        def risk_check(item):
            hypothesis, batch = item
            ids = [row["risk_id"] for row in batch]
            response = schema["properties"]["candidates"]["items"]["properties"]["risk_responses"]["items"]
            response = deepcopy(response)
            response["properties"]["risk_id"] = {"type": "string", "enum": ids}
            risk_schema = {"type": "object", "required": ["risk_responses"], "additionalProperties": False,
                "properties": {"risk_responses": {"type": "array", "items": response,
                    "x-id-field": "risk_id", "x-required-ids": ids, "minItems": len(ids), "maxItems": len(ids)}}}
            label = hypothesis["id"].lower() + "_" + str(risks.index(batch[0])).zfill(3)
            result = structured_task(client, "adjudicator_risks_" + label,
                context + "\n# Your task\n" + SUFFICIENCY_POLICY
                + "\nAddress ONLY these original fatal-risk IDs for this hypothesis. "
                  "State the concrete design or scope that handles each, or which actual observation is missing. "
                  "Do not decide other candidates or add unrelated scientific requirements.\n"
                + canonical({"hypothesis": hypothesis, "risks": batch}),
                lambda value: _validate_shape(value, risk_schema), schema=risk_schema)
            return hypothesis["id"], result["risk_responses"]

        checked = {hypothesis["id"]: [] for hypothesis in hypotheses}
        # ModelClient's own semaphore remains the global limit across all roles.
        with task_pool(client) as pool:
            for hid, rows in pool.map(risk_check, tasks):
                checked[hid].extend(rows)
        candidates, decision_audits = [], {}
        for hypothesis in hypotheses:
            candidate_schema = deepcopy(schema["properties"]["candidates"]["items"])
            candidate_schema["properties"]["hypothesis_id"]["enum"] = [hypothesis["id"]]
            candidate_schema["properties"].pop("risk_responses", None)
            candidate_schema["required"] = [field for field in candidate_schema["required"]
                                             if field != "risk_responses"]
            candidate_schema["additionalProperties"] = False
            decision_prompt = (context + "\n# Your task\n" + SUFFICIENCY_POLICY
                + "\nMake one sufficiency decision for this candidate. Risk assessments below are already "
                  "recorded; do not repeat them. Name only concrete unresolved defects in missing_controls. "
                  "A risk requiring an unavailable observation cannot be advanced.\n"
                + canonical({"hypothesis": hypothesis, "risk_responses": checked[hypothesis["id"]],
                             "skeptic_controls": outputs["skeptic"].get("required_controls", []),
                             "measurement": outputs["measurement_auditor"]}))

            def recover_decision(_directory):
                from discovery_decision import assess_candidate
                reduced = assess_candidate(client, context, outputs, hypothesis,
                    role="adjudicator_decision", risk_responses=checked[hypothesis["id"]])
                decision_audits[hypothesis["id"]] = reduced["audit"]
                return {key: value for key, value in reduced["candidate"].items() if key != "risk_responses"}

            candidate = _with_length_recovery(client, "adjudicator_decision_" + hypothesis["id"].lower(),
                decision_prompt, lambda value: _validate_shape(value, candidate_schema),
                candidate_schema, recover_decision)
            candidate["risk_responses"] = checked[hypothesis["id"]]
            # Preserve the response even when its advance label contradicts a
            # recorded blocker. The shared round gates account for every risk,
            # classify missing observations and amend fixable controls. Raising
            # after accepting this task would make every resume fail on the
            # same checkpoint instead of recording that scientific outcome.
            candidates.append(candidate)
        # New planning produces one candidate. When importing multiple candidates,
        # declared order is the fixed preference; no second stochastic selection.
        selected = next((row["hypothesis_id"] for row in candidates if row["decision"] == "advance"), None)
        result = {"candidates": candidates, "next_experiment": selected,
                  "stop_reason": "" if selected else "No candidate is executable; see its recorded concrete blockers."}
        if decision_audits:
            result["obligation_audits"] = decision_audits
        _validate_shape(result, schema)
        validator(result)
        _save_exact(directory / "adjudicator.merged.json", result)
        return result

    return _with_length_recovery(client, "adjudicator", full_prompt, validator, schema, recover)
