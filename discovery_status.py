"""Read-only progress inspection; never dispatch work or infer backend idleness.

Only allowlisted receipt metadata is returned. Prompts, reasoning, generated
source, error messages, endpoint URLs and configuration secrets are not exposed.
No project lock is acquired and no L0 data is inspected.
"""

from datetime import datetime, timezone
import json
import math
from pathlib import Path
import re
import time

import lab_jobs


ROUND_STATES = {"candidate_not_tested", "needs_revision_or_data", "needs_protocol_revision",
                "needs_new_data", "rejected_before_execution", "abstained"}
EXECUTION_STATES = {"passed", "rejected", "inconclusive", "crashed", "verifier_error", "invalid",
                    "missing_executable_contract", "implementation_needs_revision",
                    "implementation_size_budget_exhausted"}
FINISH_REASONS = {"stop", "length", "tool_calls", "function_call", "content_filter"}
STREAM_FIELDS = ("wire_bytes", "events", "chunks", "content_bytes", "reasoning_bytes",
                 "done", "finish_reason", "duration_s")


def _read(path):
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError, UnicodeError):
        # Writers create some receipts directly. An unfinished JSON document
        # observed mid-write is not a terminal failure or a completed response.
        return {}


def _tail(path):
    try:
        with path.open("rb") as handle:
            handle.seek(max(0, path.stat().st_size - 32768))
            lines = handle.read().splitlines()
        for line in reversed(lines):
            try:
                value = json.loads(line)
                if isinstance(value, dict):
                    return value
            except (ValueError, UnicodeError):
                continue
    except OSError:
        pass
    return {}


def _mtime(path):
    try:
        return path.stat().st_mtime
    except OSError:
        return 0


def _select(values, fields):
    return {key: values[key] for key in fields if key in values}


def _dict(value):
    return value if isinstance(value, dict) else {}


def _number(value):
    return type(value) in (int, float) and math.isfinite(value)


def _identity(value):
    if not isinstance(value, dict) or type(value.get("pid")) is not int:
        return None
    ticks = value.get("start_ticks")
    if not isinstance(ticks, str) or not ticks.isdigit():
        return None
    return {"pid": value["pid"], "start_ticks": ticks}


def _stream(values):
    values = _dict(values)
    result = {key: values[key] for key in STREAM_FIELDS if key in values
              and (_number(values[key]) or type(values[key]) is bool)}
    if isinstance(values.get("finish_reason"), str) and values["finish_reason"] in FINISH_REASONS:
        result["finish_reason"] = values["finish_reason"]
    return result


def _call(request, accepted):
    name = request.name[:-len(".request.json")]
    directory = request.parent
    progress = _tail(directory / (name + ".progress.jsonl"))
    transport_files = sorted(directory.glob(name + ".transport-*.*"))
    prefixes = sorted({path.name.split(".transport-", 1)[1].split(".", 1)[0]
                       for path in transport_files})
    transport_prefix = directory / (name + ".transport-" + prefixes[-1]) if prefixes else None
    transport = _read(Path(str(transport_prefix) + ".finished.json")) if transport_prefix else {}
    stream = _stream(_tail(Path(str(transport_prefix) + ".progress.jsonl"))) if transport_prefix else {}
    if not stream:
        stream = _stream(transport.get("stream"))
    response_path = directory / (name + ".response.json")
    error_path = directory / (name + ".error.json")
    partial = bool(list(directory.glob(name + ".transport-*.partial-response.json")))
    current_partial = bool(transport_prefix and Path(str(transport_prefix) + ".partial-response.json").exists())
    result = {"call": name, "request_file": request.name, "request_bytes": request.stat().st_size,
              "response_recorded": response_path.is_file(), "accepted": request.name in accepted,
              "partial_response_recorded": partial, "stream": stream}
    if type(progress.get("pid")) is int:
        result["reported_pid"] = progress["pid"]
        result["reported_pid_exists"] = lab_jobs.process_identity(progress["pid"]) is not None
    identity = _identity(progress.get("process_identity"))
    if identity:
        result["process_identity"] = identity
        result["local_process_alive"] = lab_jobs.is_alive(identity)
    else:
        result["local_process_alive"] = None
    result["pid_identity_verified"] = identity is not None
    if _number(progress.get("elapsed_s")):
        result["elapsed_s"] = progress["elapsed_s"]
        result["last_reported_elapsed_s"] = progress["elapsed_s"]
        if result["local_process_alive"] and progress.get("state") in ("started", "waiting_for_endpoint"):
            result["elapsed_s"] = round(progress["elapsed_s"] + max(0, time.time() - _mtime(directory / (name + ".progress.jsonl"))), 1)
    # Accepted replies need no bulk response read. Failed/unaccepted terminal
    # replies are inspected to distinguish length exhaustion from transport loss.
    response = _read(response_path) if response_path.is_file() and not result["accepted"] else {}
    body = _dict(response.get("response"))
    choices = body.get("choices") if isinstance(body.get("choices"), list) else []
    finish = (choices[0].get("finish_reason") if len(choices) == 1 and isinstance(choices[0], dict)
              else stream.get("finish_reason"))
    if not isinstance(finish, str):
        finish = None
    if finish in FINISH_REASONS:
        result["finish_reason"] = finish
    usage = _dict(body.get("usage"))
    result["usage"] = {key: usage[key] for key in ("prompt_tokens", "completion_tokens", "total_tokens")
                       if type(usage.get(key)) is int}
    details = _dict(usage.get("completion_tokens_details"))
    if type(details.get("reasoning_tokens")) is int:
        result["usage"]["reasoning_tokens"] = details["reasoning_tokens"]
    if len(choices) == 1 and isinstance(choices[0], dict):
        content = _dict(choices[0].get("message")).get("content")
        if isinstance(content, str):
            result["content_chars"] = len(content)
    if result["accepted"]:
        state = "accepted"
    elif finish == "length":
        state = "completed_length"
    elif response:
        state = "response_needs_validation" if not error_path.exists() else "response_failed_validation"
    elif current_partial or transport.get("outcome") in ("transport_error", "incomplete_stream", "http_error"):
        state = "ambiguous_transport"
    elif progress.get("state") in ("started", "waiting_for_endpoint"):
        state = "waiting_for_endpoint" if result["local_process_alive"] is not False else "interrupted_wait"
    elif progress or error_path.exists():
        state = "ambiguous_without_terminal_response"
    else:
        state = "awaiting_dispatch_or_interrupted"
    result["state"] = state
    result["backend_may_still_be_running"] = not (result["accepted"] or finish in FINISH_REASONS)
    if isinstance(transport.get("outcome"), str) and transport["outcome"] in ("response_received", "transport_error", "incomplete_stream", "http_error"):
        result["transport_outcome"] = transport["outcome"]
    if type(transport.get("will_retry")) is bool:
        result["transport_retry_planned"] = transport["will_retry"]
    relevant = [request, response_path, error_path, directory / (name + ".progress.jsonl"),
                *transport_files]
    result["started_unix"] = _mtime(request)
    result["last_activity_unix"] = max(map(_mtime, relevant))
    return result


def _numeric_progress(value):
    result = _select(value, ("attempt", "experiment", "state", "phase", "elapsed_s", "timeout_s",
                             "returncode", "scientific_status", "updated_at", "stdout", "stderr"))
    for key in ("worker", "child"):
        identity = _identity(value.get(key))
        if identity:
            result[key] = identity
            result[key + "_alive"] = lab_jobs.is_alive(identity)
    return result


def _lab(project):
    jobs = []
    for path in sorted((project / ".lab/jobs").glob("j*/request.json")):
        try:
            value = lab_jobs.status(project, path.parent.name)
            result = _select(value, ("job_id", "experiment", "state", "phase", "elapsed_s", "attempt",
                                     "returncode", "scientific_status", "worker_alive", "child_alive", "log"))
            if isinstance(value.get("progress"), dict):
                result["progress"] = _numeric_progress(value["progress"])
            jobs.append(result)
        except (OSError, ValueError):
            jobs.append({"job_id": path.parent.name, "state": "unreadable_receipt"})
    attempts = [{**_numeric_progress(_read(path)), "last_activity_unix": _mtime(path)}
                for path in sorted((project / ".lab/runs").glob("*/progress.json"))]
    return {"jobs": jobs, "attempts": attempts,
            "active_attempts": [value for value in attempts
                                if value.get("state") == "running"
                                and (value.get("worker_alive") or value.get("child_alive"))]}


def _round(directory, lab):
    files = list(directory.iterdir())
    calls_dir = directory / "calls"
    accepted = {value for path in calls_dir.glob("*.accepted.json")
                if isinstance(value := _read(path).get("request"), str)}
    calls = [_call(path, accepted) for path in sorted(calls_dir.glob("*.request.json"))]
    record = _read(directory / "round.json")
    execution = _read(directory / "execution.json")
    numerical = [row for row in lab["attempts"]
                 if row.get("experiment") == "experiments/discovery-" + directory.name
                 or execution.get("attempt") and row.get("attempt") == execution["attempt"]]
    active = [row for row in numerical if row.get("state") == "running"
              and (row.get("worker_alive") or row.get("child_alive"))]
    errors = sorted(directory.glob("error*.json"), key=_mtime)
    planning_status = record.get("status") if isinstance(record.get("status"), str) else None
    execution_status = execution.get("status") if isinstance(execution.get("status"), str) else None
    result = {"round": directory.name, "planning_status": planning_status
              if planning_status in ROUND_STATES else None,
              "execution_status": execution_status if execution_status in EXECUTION_STATES else None,
              "tested": execution.get("tested") is True,
              "scientific_status": execution_status
              if execution.get("tested") is True and execution_status in ("passed", "rejected", "inconclusive")
              else None, "calls": calls, "numerical_attempts": numerical,
              "error_receipts": [path.name for path in errors]}
    recent_call = max(calls, key=lambda row: row["last_activity_unix"], default=None)
    waiting = [row for row in calls if row["state"] == "waiting_for_endpoint"]
    result["waiting_calls"] = [row["call"] for row in waiting]
    result["uncertain_calls"] = [row["call"] for row in calls if row["backend_may_still_be_running"]]
    latest_error = _mtime(errors[-1]) if errors else 0
    if execution:
        result.update(state="execution_finished", phase="finished")
    elif active:
        result.update(state="executing", phase=active[-1].get("phase", "numerical"))
    elif waiting:
        result.update(state="waiting_for_endpoint", phase=max(waiting, key=lambda row: row["last_activity_unix"])["call"])
    elif recent_call and recent_call["backend_may_still_be_running"]:
        result.update(state=recent_call["state"], phase=recent_call["call"])
    elif errors and (not recent_call or latest_error >= recent_call["last_activity_unix"]):
        result.update(state="interrupted", phase=recent_call["call"] if recent_call else "preparation")
    elif recent_call and recent_call["state"] in ("completed_length", "response_failed_validation"):
        result.update(state=recent_call["state"], phase=recent_call["call"])
    elif (directory / "execution_started.json").exists():
        result.update(state="implementation_or_execution_pending", phase=recent_call["call"] if recent_call else "implementation")
    elif record:
        result.update(state=result["planning_status"] or "planning_recorded", phase="planning_finished")
    elif recent_call:
        result.update(state="planning_in_progress_or_interrupted", phase=recent_call["call"])
    else:
        result.update(state="preparing_or_interrupted", phase="preparation")
    result["backend_activity_uncertain"] = any(row["backend_may_still_be_running"] for row in calls)
    timestamps = [_mtime(path) for path in files if path.is_file()]
    timestamps += [row[key] for row in calls for key in ("started_unix", "last_activity_unix")]
    timestamps += [row["last_activity_unix"] for row in numerical]
    first = min([value for value in timestamps if value] or [_mtime(directory)])
    last = max(timestamps or [first])
    result["last_activity_at"] = datetime.fromtimestamp(last, timezone.utc).isoformat()
    result["seconds_since_activity"] = round(max(0, time.time() - last), 1)
    result["observed_span_s"] = round(max(0, last - first), 1)
    terminal = result["state"] == "execution_finished" or result["phase"] == "planning_finished"
    result["elapsed_s"] = round(max(0, (last if terminal else time.time()) - first), 1)
    return result


def status(project, round_id=None):
    project = Path(project).resolve()
    root = project / ".discovery/rounds"
    if round_id is not None:
        if not isinstance(round_id, str) or not re.fullmatch(r"r[a-zA-Z0-9_-]+", round_id):
            raise ValueError("invalid discovery round id")
        directory = root / round_id
        if not directory.is_dir() or not directory.resolve().is_relative_to(root.resolve()):
            raise ValueError("discovery round does not exist in this project")
        directories = [directory]
    else:
        directories = [path for path in sorted(root.glob("r*")) if path.is_dir()
                       and path.resolve().is_relative_to(root.resolve())]
    lab = _lab(project)
    return {"project": str(project), "observed_at": datetime.now(timezone.utc).isoformat(),
            "rounds": [_round(directory, lab) for directory in directories], "lab": lab,
            "limitation": "Local receipts cannot establish that an endpoint is idle. An absent, timed-out or partial response may leave backend work running."}
