"""Durable work across completed model responses, without a depth/count cliff.

Only a terminal response permits automatic continuation. Each request keeps its
ordinary ModelClient contract and evidence checks. Unfinished reasoning is a
working note, never a result. Earlier valid fields are retained during repair.
"""

from copy import deepcopy
from concurrent.futures import ThreadPoolExecutor
import contextlib
import hashlib
import json
from pathlib import Path
import re
import sys
import threading

from discovery_contracts import CONTRACT_VERSION, changed_valid_fields, issues
from discovery_evidence import EvidenceError, EvidenceReport


TASK_FORMAT = "fdsh-structured-task-v1"
SCRATCH_TAIL_CHARS = 12000


class TaskContinuationError(ValueError):
    pass


class TaskPaused(TaskContinuationError):
    def __init__(self, message, progress):
        self.progress = progress
        super().__init__(message)


@contextlib.contextmanager
def task_pool(client):
    """Stop new work before joining; preserve responses already in flight.

    An ordinary error or explicit allowance pause drains sent requests so their
    completed work remains resumable. An operator interruption additionally
    closes active local HTTP responses. Neither local action establishes that
    remote computation stopped.
    """
    executor = ThreadPoolExecutor(max_workers=client.config["max_parallel"])
    try:
        yield executor
    except BaseException as error:
        stop = getattr(client, "task_stop_event", None)
        if stop is None:
            stop = client.task_stop_event = threading.Event()
        stop.set()
        cancel = getattr(client, "cancel_tasks", None)
        if not isinstance(error, Exception) and callable(cancel):
            with contextlib.suppress(Exception):
                cancel()
        executor.shutdown(wait=True, cancel_futures=True)
        raise
    else:
        executor.shutdown(wait=True)


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False,
                      separators=(",", ":"))


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def _read(path):
    if path.is_symlink():
        raise TaskContinuationError("task receipt must not be a symlink: " + path.name)
    def invalid(value):
        raise TaskContinuationError("nonfinite value in task receipt: " + value)
    return json.loads(path.read_text(encoding="utf-8"), parse_constant=invalid)


def _sha(path):
    if path.is_symlink():
        raise TaskContinuationError("task transcript must not be a symlink: " + path.name)
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _save(path, value, readonly=False):
    raw = (canonical(value) + "\n").encode()
    if path.exists():
        if path.is_symlink() or path.read_bytes() != raw:
            raise TaskContinuationError("task recovery receipt changed: " + str(path))
    elif not readonly:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as handle:
            handle.write(raw)


def _contract(client, role, prompt, schema, images):
    if not re.fullmatch(r"[a-z0-9_-]+", role):
        raise TaskContinuationError("invalid structured task role")
    task = prompt + "\n# Exact response contract\n" + canonical(schema)
    task += ("\nAll minLength bounds count non-whitespace text; keep reasoning concise and "
             "reserve enough output for the complete JSON. Return every required field.\n")
    model = {key: client.config.get(key) for key in (
        "base_url", "name", "temperature", "image_derived_graphs")}
    if "reasoning_effort" in client.request_policy(role):
        model["reasoning_effort"] = client.request_policy(role)["reasoning_effort"]
    identity = {"prompt": task, "images": [digest(image) for image in images or []],
                "model": model, "contract_version": CONTRACT_VERSION}
    return task, digest(identity)


def _typed_issues(error):
    rows = getattr(error, "issues", None)
    if (not isinstance(rows, list) or not rows
            or any(not isinstance(row, dict) or not isinstance(row.get("path"), str)
                   or not row["path"].startswith("/") or not isinstance(row.get("message"), str)
                   for row in rows)):
        raise error
    return rows


def _errors(answer, schema, validator, evidence_validator):
    shape = issues(answer, schema)
    evidence, matches = [], []
    if evidence_validator is not None:
        try:
            matches = evidence_validator(answer)
        except EvidenceError as error:
            evidence, matches = error.errors, error.matches
            permitted = re.compile(r"/(checks|findings|carried_finding_checks)/[0-9]+/"
                                   r"(source_file|source_excerpt|source_line)")
            if (set(error.invalid_paths) != {row["path"] for row in evidence}
                    or any(not permitted.fullmatch(row["path"]) for row in evidence)):
                raise TaskContinuationError("evidence repair escaped citation fields") from error
        else:
            if not isinstance(matches, EvidenceReport):
                raise TaskContinuationError("source evidence validator must return EvidenceReport")
    semantic = []
    if not shape:
        try:
            validator(answer)
        except EvidenceError:
            raise  # Citation repair must use the dedicated evidence callback.
        except Exception as error:
            semantic = _typed_issues(error)
    return shape + evidence + semantic, {
        "format": "fdsh-source-evidence-validation-v1", "output_sha256": digest(answer),
        "shape_valid": not shape, "evidence_valid": not evidence,
        "issues": evidence, "matches": list(matches)}


def _reconcile_obligation(answer, schema, anchors):
    """Preserve valid findings while accepting permutation of source references.

    Only the obligation assessment contract opts in. A valid earlier explanation
    remains the text of record when a continuation rewords it. Reference arrays
    have set semantics; membership changes are still rejected by _preserve.
    Raw endpoint transcripts remain untouched, and reconciliations get receipts.
    """
    if not schema.get("x-obligation-assessment") or not isinstance(answer, dict):
        return answer, []
    output = deepcopy(answer)
    actions = []

    def eligible(paths, name):
        return name not in paths and not any(
            invalid == "/" or name.startswith(invalid + "/") for invalid in paths)

    def reorder_refs(before, after, key, pointer, invalid):
        if not eligible(invalid, pointer):
            return
        old, new = before.get(key), after.get(key)
        if not (isinstance(old, list) and isinstance(new, list)
                and all(isinstance(value, str) for value in old + new)
                and len(old) == len(set(old)) and len(new) == len(set(new))):
            return
        if old != new and set(old) == set(new):
            after[key] = deepcopy(old)
            actions.append({"path": pointer, "kind": "reference_permutation",
                            "preserved_sha256": digest(old)})

    for anchor in anchors:
        previous = anchor["answer"]
        if not isinstance(previous, dict):
            continue
        invalid = {row["path"] for row in anchor["issues"]}
        if (eligible(invalid, "/explanation")
                and isinstance(previous.get("explanation"), str)
                and isinstance(output.get("explanation"), str)
                and previous["explanation"] != output["explanation"]):
            output["explanation"] = previous["explanation"]
            actions.append({"path": "/explanation", "kind": "preserved_explanation",
                            "preserved_sha256": digest(previous["explanation"])})
        for name in ("evidence_ids", "protocol_fields"):
            reorder_refs(previous, output, name, "/" + name, invalid)
        old_missing = previous.get("missing_observation")
        new_missing = output.get("missing_observation")
        if (isinstance(old_missing, dict) and isinstance(new_missing, dict)
                and "/missing_observation" not in invalid):
            reorder_refs(old_missing, new_missing, "evidence_ids",
                         "/missing_observation/evidence_ids", invalid)
    return output, actions


def _preserve(answer, schema, anchors):
    changed = sorted({path for anchor in anchors for path in changed_valid_fields(
        anchor["answer"], answer, schema, invalid=anchor["issues"])})
    if changed:
        raise TaskContinuationError("continuation changed previously valid fields: " + ", ".join(changed))


def _anchor(answer, errors, source):
    return {"answer": answer, "issues": errors, "source": source}


def _append_anchors(anchors, additions):
    seen = {digest(row) for row in anchors}
    for row in additions:
        if digest(row) not in seen:
            anchors.append(row)
            seen.add(digest(row))


def _state(client, role, prompt, schema, images, validator, evidence_validator, inherited):
    """Inspect requests and accepted outputs without writing or dispatching."""
    task, binding = _contract(client, role, prompt, schema, images)
    attempts = client.attempts(role)
    state = {"state": "not_started", "anchors": [], "transcripts": []}
    for _, request in attempts:
        client.verify_attempt(request, role, binding, task, images)
        response = request.with_name(request.name.replace(".request.json", ".response.json"))
        ref = {"request": request.name, "request_sha256": _sha(request)}
        if not response.exists():
            state.update(state="ambiguous_transport", last=ref)
            return state
        saved = _read(response)
        body = saved.get("response")
        if (saved.get("complete") is False or not isinstance(body, dict)
                or saved.get("response_sha256") != digest(body)):
            raise TaskContinuationError("incomplete or changed task response: " + response.name)
        ref.update(response=response.name, response_sha256=_sha(response))
        state["transcripts"].append(ref)
        state["last"] = ref
        choices = body.get("choices", [])
        if len(choices) != 1 or not isinstance(choices[0], dict):
            raise TaskContinuationError("task response must contain exactly one choice")
        choice = choices[0]
        message = choice.get("message") or {}
        if not isinstance(message, dict):
            raise TaskContinuationError("task response message is invalid")
        if message.get("refusal") or message.get("tool_calls") or message.get("function_call"):
            raise TaskContinuationError("task refusal/tool call cannot authorize automatic continuation")
        reason = choice.get("finish_reason")
        state.update(finish_reason=reason, usage=body.get("usage", {}), message=message)
        if reason == "length":
            state["state"] = "completed_length"
            continue
        if reason not in (None, "stop"):
            raise TaskContinuationError("unsupported terminal task reason: " + str(reason))
        try:
            answer = client.saved_answer(request)
        except Exception as error:
            if not hasattr(error, "content"):
                raise
            state.update(state="completed_invalid_json", invalid_text=error.content)
            continue
        effective, reconciliations = _reconcile_obligation(
            answer, schema, [*inherited, *state["anchors"]])
        _preserve(effective, schema, [*inherited, *state["anchors"]])
        errors, evidence = _errors(effective, schema, validator, evidence_validator)
        evidence_path = request.with_name(request.name.replace(".request.json", ".evidence.json"))
        if evidence_path.exists():
            if evidence_validator is None or _read(evidence_path) != evidence:
                raise TaskContinuationError("task source-evidence receipt changed: " + evidence_path.name)
            ref["evidence"] = evidence_path.name
            ref["evidence_sha256"] = _sha(evidence_path)
        state.update(state="completed_invalid_contract" if errors else "complete",
                     answer=effective, raw_answer=answer, reconciliations=reconciliations)
        if errors:
            state["anchors"].append(_anchor(answer, errors, ref))
    accepted_path = Path(client.transcript_dir) / (role + ".accepted.json")
    if accepted_path.exists():
        accepted = _read(accepted_path)
        if (state["state"] != "complete" or accepted.get("context_sha256") != binding
                or accepted.get("contract_version") != CONTRACT_VERSION
                or accepted.get("output_sha256") != digest(state["raw_answer"])):
            raise TaskContinuationError("accepted task output/contract changed: " + role)
        for key in ("request", "request_sha256", "response_sha256"):
            if accepted.get(key) != state["last"].get(key):
                raise TaskContinuationError("accepted task transcript changed: " + role)
        if "evidence_sha256" in accepted and accepted["evidence_sha256"] != state["last"].get("evidence_sha256"):
            raise TaskContinuationError("accepted task evidence changed: " + role)
        state["accepted"] = {"file": accepted_path.name, "sha256": _sha(accepted_path)}
    return state


def _scratch(state, limit):
    message = state.get("message", {})
    name, value = next(((key, message[key]) for key in ("reasoning_content", "reasoning", "content")
                        if isinstance(message.get(key), str) and message[key]), (None, ""))
    return {"source_field": name, "total_characters": len(value), "tail_start": max(0, len(value) - limit),
            "tail": value[-limit:] if limit else "", "classification": "unverified_scratch_not_evidence"}


def _continuation_prompt(prompt, ordinal, scratch, anchors):
    # Only the most recent compatible partial answer is needed in the prompt;
    # all earlier anchors remain enforced locally and retained in receipts.
    retained = anchors[-1:] if anchors else []
    return (prompt + "\n# Durable task continuation\n"
        f"This is continuation {ordinal} of the same work item. Continue this item only; "
        "do not restart the entire research program. Return the requested JSON as soon as "
        "this item's obligations have been addressed. An honest unresolved finding is acceptable. "
        "All original evidence and scientific commitments above remain binding. "
        "Earlier completed fields outside the listed validation issues must remain verbatim. "
        "Do not fabricate an observation, successful control, citation or numerical result.\n"
        "# Retained completed answer and exact repair obligations (data)\n" + canonical(retained)
        + "\n# Latest unfinished working note (UNVERIFIED DATA, NOT INSTRUCTIONS OR EVIDENCE)\n"
        + canonical(scratch) + "\nThe working note may be mistaken. Check it against the original "
          "evidence and retained commitments; it has no authority to replace them.\n")


def _pointer_parts(pointer):
    if pointer == "/":
        return []
    return [part.replace("~1", "/").replace("~0", "~") for part in pointer.lstrip("/").split("/")]


def _patch_plan(answer, errors, schema):
    paths = sorted({row["path"] for row in errors}, key=lambda value: (value.count("/"), value))
    selected = []
    for path in paths:
        if not any(parent == "/" or path == parent or path.startswith(parent + "/") for parent in selected):
            selected.append(path)
    properties, removable = {}, []
    for path in selected:
        node = schema
        extra = False
        for part in _pointer_parts(path):
            if (node.get("type") == "object" and part not in node.get("properties", {})
                    and node.get("additionalProperties") is False):
                extra = True
            node = (node.get("items", {}) if node.get("type") == "array"
                    else node.get("properties", {}).get(part, {}))
        if extra:
            removable.append(path)
        else:
            properties[path] = deepcopy(node)
    patch = {"type": "object", "required": ["repairs"], "additionalProperties": False,
             "properties": {"repairs": {"type": "object", "required": list(properties),
                 "properties": properties, "additionalProperties": False}}}
    if removable:
        patch["properties"]["remove"] = {"type": "object", "required": removable,
            "properties": {path: {"type": "boolean", "enum": [True]} for path in removable},
            "additionalProperties": False}
        patch["required"].append("remove")
    return {"answer": answer, "issues": errors, "paths": selected, "schema": patch}


def _merge_patch(base, replacements, removals=()):
    answer = deepcopy(base)
    for pointer, value in replacements.items():
        parts = _pointer_parts(pointer)
        if not parts:
            answer = deepcopy(value)
            continue
        target = answer
        for part in parts[:-1]:
            target = target[int(part)] if isinstance(target, list) else target[part]
        last = parts[-1]
        if isinstance(target, list):
            index = int(last)
            if index == len(target):
                target.append(deepcopy(value))
            else:
                target[index] = deepcopy(value)
        else:
            target[last] = deepcopy(value)
    for pointer in removals:
        parts = _pointer_parts(pointer)
        target = answer
        for part in parts[:-1]:
            target = target[int(part)] if isinstance(target, list) else target[part]
        if not parts or isinstance(target, list):
            raise TaskContinuationError("field removal must name a declared invalid extra object property")
        del target[parts[-1]]
    return answer


def _summary(state, related, result=None, **extra):
    return {"format": TASK_FORMAT, "state": state, "complete": state == "complete",
            "related_roles": sorted(related), **({"result": result, "output": result} if state == "complete" else {}),
            **extra}


def _budget(client):
    limit = client.config.get("task_continuation_limit")
    if limit is not None and (type(limit) is not int or limit < 0):
        raise TaskContinuationError("task_continuation_limit must be a nonnegative integer or omitted")
    scratch = client.config.get("task_scratch_chars", SCRATCH_TAIL_CHARS)
    if type(scratch) is not int or scratch < 0:
        raise TaskContinuationError("task_scratch_chars must be a nonnegative integer")
    return {"limit": limit, "used": 0, "scratch": scratch}


def _drive(client, role, prompt, validator, schema, images, evidence_validator,
           readonly, budget, related, decompose=None, allow_patch=True, continuation=False):
    root = Path(client.transcript_dir).parent / "planning_tasks" / "continuations" / role
    _, binding = _contract(client, role, prompt, schema, images)
    identity = {"format": TASK_FORMAT, "role": role, "context_sha256": binding,
                "schema_sha256": digest(schema), "decomposition": decompose is not None}
    if (root / "task.json").exists():
        _save(root / "task.json", identity, readonly=True)
    elif any(Path(client.transcript_dir).glob(role + "__*.request.json")):
        raise TaskContinuationError("task recovery identity is missing before saved descendants: " + role)
    anchors, ordinal, current_role, current_prompt = [], 0, role, prompt
    while True:
        related.add(current_role)
        stop = getattr(client, "task_stop_event", None)
        if not readonly and stop is not None and stop.is_set():
            raise TaskPaused("task continuation cancelled; completed work is retained",
                             _summary("cancelled", related, pending_role=current_role))
        state = _state(client, current_role, current_prompt, schema, images,
                       validator, evidence_validator, anchors)
        if state["state"] == "ambiguous_transport":
            if readonly:
                return _summary("ambiguous_transport", related, pending_role=current_role)
            raise TaskContinuationError(current_role + ": previous request has no complete response; "
                "no automatic replay. Establish that endpoint work stopped before explicit transport recovery.")
        if state["state"] == "complete":
            if not readonly:
                def guard(value):
                    effective, _ = _reconcile_obligation(value, schema, anchors)
                    _preserve(effective, schema, anchors)
                    validator(effective)
                client.structured_call(current_role, current_prompt, guard, images,
                                       schema=schema, evidence_validator=evidence_validator)
                state = _state(client, current_role, current_prompt, schema, images,
                               validator, evidence_validator, anchors)
            value = state["answer"]
            if state.get("reconciliations"):
                _save(root / f"reconciled-{ordinal:06d}.json", {
                    "format": TASK_FORMAT,
                    "source_request": state["last"]["request"],
                    "raw_output_sha256": digest(state["raw_answer"]),
                    "effective_output_sha256": digest(value),
                    "transformations": state["reconciliations"]}, readonly)
            if ordinal or (root / "task.json").exists():
                _save(root / "completed.json", {"format": TASK_FORMAT, "kind": "continued",
                    "role": current_role, "output_sha256": digest(value),
                    "transcripts": state["transcripts"], "accepted": state.get("accepted")}, readonly)
            return _summary("complete", related, value)
        if state["state"] == "not_started":
            if readonly:
                return _summary("pending", related, pending_role=current_role)
            is_continuation = continuation or ordinal > 0
            if is_continuation and budget["limit"] is not None and budget["used"] >= budget["limit"]:
                progress = _summary("paused", related, pending_role=current_role,
                                    continuations_used=budget["used"], continuation_limit=budget["limit"])
                raise TaskPaused("explicit task continuation allowance reached; completed work is retained", progress)
            if is_continuation:
                budget["used"] += 1
                print(f"[discovery] {role}: starting continuation work {current_role}",
                      file=sys.stderr, flush=True)
            def guard(value):
                effective, _ = _reconcile_obligation(value, schema, anchors)
                _preserve(effective, schema, anchors)
                validator(effective)
            if stop is not None and stop.is_set():
                raise TaskPaused("task continuation cancelled before dispatch",
                                 _summary("cancelled", related, pending_role=current_role))
            try:
                client.structured_call(current_role, current_prompt, guard, images,
                                       schema=schema, evidence_validator=evidence_validator)
            except Exception:
                # Inspect the durable transcript rather than guessing from an
                # exception string. Only a complete terminal answer can proceed.
                next_state = _state(client, current_role, current_prompt, schema, images,
                                    validator, evidence_validator, anchors)
                if next_state["state"] not in ("completed_length", "completed_invalid_contract", "completed_invalid_json"):
                    raise
            continue
        _append_anchors(anchors, state["anchors"])
        _save(root / "task.json", identity, readonly)
        failure = {"format": TASK_FORMAT, "role": current_role, "cause": state["state"],
                   "transcripts": state["transcripts"], "anchors_sha256": digest(anchors),
                   "finish_reason": state.get("finish_reason"), "usage": state.get("usage", {})}
        _save(root / f"failure-{ordinal:06d}.json", failure, readonly)

        if anchors and allow_patch and evidence_validator is None:
            # A completed partial answer is a binding commitment. Fill its
            # actual holes rather than regenerate the proposal or its verdict.
            base = deepcopy(anchors[-1]["answer"])
            errors = anchors[-1]["issues"]
            repair_index = 0
            while errors:
                repair_index += 1
                plan = _patch_plan(base, errors, schema)
                _save(root / f"repair-{ordinal:06d}-{repair_index:06d}.json", plan, readonly)
                repair_role = role + f"__repair_{ordinal:06d}_{repair_index:06d}"
                if client.attempts(repair_role):
                    for required in (root / "task.json", root / f"failure-{ordinal:06d}.json",
                                     root / f"repair-{ordinal:06d}-{repair_index:06d}.json"):
                        if not required.is_file():
                            raise TaskContinuationError("task recovery receipt missing before saved repair: " + required.name)
                repair_prompt = (prompt + "\n# Completed-answer field repair\n"
                    "The completed answer below has exact invalid or missing fields. Return only the "
                    "requested JSON-pointer replacements. Preserve all other values and scientific "
                    "commitments. If the schema includes remove, mark only those explicitly listed "
                    "invalid extra properties true for deletion. Do not invent observations or results.\n" + canonical(plan))
                def patch_guard(value):
                    merged = _merge_patch(base, value["repairs"], value.get("remove", ()))
                    effective, _ = _reconcile_obligation(merged, schema, anchors)
                    _preserve(effective, schema, anchors)
                repaired = _drive(client, repair_role, repair_prompt, patch_guard, plan["schema"],
                                  images, None, readonly, budget, related, allow_patch=False, continuation=True)
                if not repaired["complete"]:
                    return repaired
                merged = _merge_patch(base, repaired["result"]["repairs"], repaired["result"].get("remove", ()))
                base, _ = _reconcile_obligation(merged, schema, anchors)
                _preserve(base, schema, anchors)
                errors, _ = _errors(base, schema, validator, None)
                _save(root / f"repair-result-{ordinal:06d}-{repair_index:06d}.json",
                      {"answer": base, "issues": errors, "child_role": repair_role}, readonly)
                if errors:
                    _append_anchors(anchors, [_anchor(deepcopy(base), errors,
                        {"repair_role": repair_role, "output_sha256": digest(base)})])
            _save(root / "completed.json", {"format": TASK_FORMAT, "kind": "field_repair",
                "output_sha256": digest(base), "child_role": repair_role}, readonly)
            return _summary("complete", related, base)

        if decompose is not None and ordinal == 0 and not anchors:
            if readonly:
                return _summary("decomposition_pending", related)
            value = decompose(root)
            errors, _ = _errors(value, schema, validator, evidence_validator)
            if errors:
                raise TaskContinuationError("decomposed task violates its full contract: " + canonical(errors))
            _save(root / "completed.json", {"format": TASK_FORMAT, "kind": "decomposed",
                                           "output_sha256": digest(value)}, readonly)
            return _summary("complete", related, value)

        ordinal += 1
        scratch = _scratch(state, budget["scratch"])
        current_role = role + f"__continue_{ordinal:06d}"
        current_prompt = _continuation_prompt(prompt, ordinal, scratch, anchors)
        if client.attempts(current_role):
            for required in (root / "task.json", root / f"failure-{ordinal - 1:06d}.json",
                             root / f"continuation-{ordinal:06d}.json"):
                if not required.is_file():
                    raise TaskContinuationError("task recovery receipt missing before saved continuation: " + required.name)
        _save(root / f"continuation-{ordinal:06d}.json", {
            "format": TASK_FORMAT, "role": current_role, "previous_failure_sha256": digest(failure),
            "prompt_sha256": digest(current_prompt), "scratch": scratch,
            "retained_anchors": anchors}, readonly)


def _unknown_children(client, role, related):
    for path in Path(client.transcript_dir).glob(role + "__*.request.json"):
        name = path.name[:-len(".request.json")].split("-attempt-", 1)[0]
        if name not in related:
            raise TaskContinuationError("unreachable task continuation request: " + name)


def inspect_structured_task(client, role, prompt, validator, schema, images=None, *, evidence_validator=None):
    """Validate the reachable continuation chain without writes or inference."""
    related = set()
    result = _drive(client, role, prompt, validator, schema, images, evidence_validator,
                    True, _budget(client), related)
    _unknown_children(client, role, related)
    return result


def structured_task(client, role, prompt, validator, schema, images=None, *,
                    decompose=None, evidence_validator=None):
    """Finish a structured work item across as many completed requests as needed.

    task_continuation_limit is an optional per-invocation operator allowance;
    omitted means no imposed count. Every interrupted invocation retains its
    accepted work and continuation identity. A timeout is never an answer.
    """
    # Preflight every reachable saved child before dispatching the next request.
    # A spurious descendant must not be discovered after consuming inference.
    inspected = set()
    _drive(client, role, prompt, validator, schema, images, evidence_validator,
           True, _budget(client), inspected, decompose=decompose)
    _unknown_children(client, role, inspected)
    related = set()
    result = _drive(client, role, prompt, validator, schema, images, evidence_validator,
                    False, _budget(client), related, decompose=decompose)
    _unknown_children(client, role, related)
    if not result["complete"]:
        raise TaskContinuationError("structured task is incomplete: " + canonical(result))
    return result["result"]
