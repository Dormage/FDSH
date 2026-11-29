"""Resume interpretation of an observed result without running an experiment.

The lab ledger, sealed implementation and numerical artifacts remain the source
of truth.  This module has no path to proposal, adoption or numerical execution.
An interrupted model response can be continued; an unknown transport outcome is
left alone.  Inspection is read-only unless ``execute=True`` is explicit.
"""

from contextlib import nullcontext
import json
from pathlib import Path
import tomllib


FORMAT = "fdsh-postmortem-pending-v1"


def _file(discovery, path, label):
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        raise discovery.ContractError(f"interpretation requires an unchanged regular {label}: {path}")
    return path


def _frozen_inputs(discovery, destination, config):
    receipt = discovery.read_json(_file(discovery, destination / "inputs.json", "input receipt"))
    if receipt.get("contract_version") != discovery.CONTRACT_VERSION:
        raise discovery.ContractError("interpretation input contract differs from the saved round")
    files = receipt.get("files")
    required = {"settings.json", "brief.md", "retrieval.json", "history.json"}
    if not isinstance(files, dict) or not required <= set(files):
        raise discovery.ContractError("interpretation input receipt does not bind the frozen round inputs")
    for name, expected in files.items():
        path = discovery.contained(destination, name)
        if discovery.file_hash(_file(discovery, path, "round input")) != expected:
            raise discovery.ContractError("round checkpoint input changed: " + name)
    settings = discovery.read_json(destination / "settings.json")
    for key in ("base_url", "name", "temperature", "image_derived_graphs", "reasoning_effort"):
        if settings.get(key) != config.get(key):
            raise discovery.ContractError("interpretation resume cannot change scientific/model setting " + key)
    brief = (destination / "brief.md").read_text(encoding="utf-8")
    if discovery.file_hash(destination / "brief.md") != settings.get("brief_sha256"):
        raise discovery.ContractError("frozen interpretation brief changed")
    retrieval = discovery.read_json(destination / "retrieval.json")
    history = discovery.read_json(destination / "history.json")
    packet_path = destination / "packet/packet.json"
    packet = discovery.validate_packet(packet_path) if settings.get("images_supplied") else None
    environment = (discovery.read_json(destination / "preflight.json")
                   if "preflight.json" in files else None)
    data_profile = (discovery.read_json(destination / "data_profile.json")
                    if "data_profile.json" in files else None)
    context = discovery.planning_context(settings["question"], brief, retrieval, history, packet,
        environment, planning_policy=settings.get("planning_policy"), data_profile=data_profile)
    if discovery.digest(context) != receipt.get("context_sha256"):
        raise discovery.ContractError("frozen interpretation context changed")


def _observed_execution(discovery, project, destination, record, execution):
    """Bind a numerical result to its original ledger events and sealed files."""
    selected = record.get("selected_hypothesis")
    if (record.get("round") != destination.name or not isinstance(selected, dict)
            or discovery.digest(selected) != record.get("protocol_sha256")):
        raise discovery.ContractError("interpretation's frozen protocol identity changed")
    started_path = destination / "execution_started.json"
    if started_path.exists():
        started = discovery.read_json(_file(discovery, started_path, "execution receipt"))
        if started.get("protocol_sha256") != record["protocol_sha256"]:
            raise discovery.ContractError("execution receipt names a different protocol")
    attempt = execution.get("attempt")
    if not attempt:
        if execution.get("tested") or execution.get("verdict"):
            raise discovery.ContractError("recorded numerical result has no original lab attempt")
        return
    if not isinstance(attempt, str) or execution.get("tested") is not True:
        raise discovery.ContractError("recorded attempt has inconsistent numerical execution state")
    run_dir = discovery.contained(project / ".lab/runs", attempt)
    if run_dir.parent != (project / ".lab/runs").resolve() or not run_dir.is_dir():
        raise discovery.ContractError("recorded numerical attempt directory is missing")
    ledger = _file(discovery, project / ".lab/ledger.jsonl", "lab ledger")
    try:
        events = [json.loads(line) for line in ledger.read_text(encoding="utf-8").splitlines() if line.strip()]
    except (json.JSONDecodeError, UnicodeError) as exc:
        raise discovery.ContractError("lab ledger cannot establish the observed numerical result") from exc
    starts = [event for event in events if event.get("event") == "attempt_started"
              and event.get("attempt") == attempt]
    finishes = [event for event in events if event.get("event") == "attempt_finished"
                and event.get("attempt") == attempt]
    experiment = "experiments/discovery-" + record["round"]
    if (len(starts) != 1 or len(finishes) != 1
            or starts[0].get("experiment_path") != experiment
            or finishes[0].get("experiment_path") != experiment
            or finishes[0] != execution.get("verdict")
            or finishes[0].get("status") != execution.get("status")):
        raise discovery.ContractError("execution.json does not match the original terminal lab verdict")
    sealed = starts[0].get("protocol", {})
    paths = {"code": "derive.py", "verifier": "verify.py", "experiment": "experiment.toml"}
    for role, name in paths.items():
        expected = sealed.get(role, {}).get("sha256")
        source = _file(discovery, run_dir / "source" / name, "sealed implementation")
        if not expected or discovery.file_hash(source) != expected:
            raise discovery.ContractError("sealed numerical implementation changed: " + role)
    with (run_dir / "source/experiment.toml").open("rb") as handle:
        spec = tomllib.load(handle)
    discovery.check_binding(spec, record)
    artifacts = finishes[0].get("artifacts", [])
    if not isinstance(artifacts, list):
        raise discovery.ContractError("recorded numerical artifact inventory is invalid")
    names = set()
    for artifact in artifacts:
        if not isinstance(artifact, dict) or not isinstance(artifact.get("name"), str):
            raise discovery.ContractError("recorded numerical artifact has no valid identity")
        name = artifact["name"]
        if name in names:
            raise discovery.ContractError("duplicate recorded numerical artifact: " + name)
        names.add(name)
        path = discovery.contained(run_dir / "out", name)
        if discovery.file_hash(_file(discovery, path, "numerical artifact")) != artifact.get("sha256"):
            raise discovery.ContractError("recorded numerical artifact changed: " + name)


def _pending(discovery, destination, record):
    expected = {"format": FORMAT, "round": destination.name,
                "protocol_sha256": record["protocol_sha256"], "execution_file": "execution.json",
                **{key + "_sha256": discovery.file_hash(destination / (name + ".json"))
                   for key, name in (("execution", "execution"), ("round", "round"),
                                     ("inputs", "inputs"), ("settings", "settings"))}}
    path = destination / "postmortem-pending.json"
    if path.exists() and discovery.read_json(_file(discovery, path, "postmortem receipt")) != expected:
        raise discovery.ContractError("postmortem pending receipt no longer matches the recorded execution")
    return expected


def resume_interpretation(project, round_id, config_path=None, execute=False):
    """Inspect or continue postmortem inference; never rerun numerical execution."""
    # Lazy import avoids a CLI/module cycle and keeps the no-execution boundary
    # visible: only immutable readers, ModelClient and interpret_execution appear.
    import discovery

    project = Path(project).resolve()
    rounds = (project / ".discovery/rounds").resolve()
    supplied = Path(round_id)
    destination = supplied.resolve() if supplied.is_absolute() else discovery.contained(rounds, str(supplied))
    if destination.parent != rounds or not destination.is_dir():
        raise discovery.ContractError("interpretation resume must name an existing round in this project")
    config = discovery.model_config(config_path or project / "discovery.toml")
    # Inspection intentionally does not acquire project_lock: that lock writes
    # owner metadata. Executing inference checks all identities after locking.
    with discovery.project_lock(project) if execute else nullcontext():
        record = discovery.read_json(_file(discovery, destination / "round.json", "frozen round"))
        execution = discovery.read_json(_file(discovery, destination / "execution.json", "recorded execution"))
        _frozen_inputs(discovery, destination, config)
        _observed_execution(discovery, project, destination, record, execution)
        receipt = _pending(discovery, destination, record)
        calls = destination / "calls"
        if calls.is_symlink() or not calls.is_dir():
            raise discovery.ContractError("interpretation requires the original round transcript directory")
        client = discovery.ModelClient(config, calls)
        inspected = discovery.interpret_execution(client, project, record, execution, inspect_only=True)
        if inspected.get("status") == "technical_stop_without_model_interpretation":
            task = {"state": "complete", "complete": True}
            completed = inspected
        else:
            task = inspected["task"]
            completed = ({"status": "model_interpretation_not_verification",
                          "interpretation": task["result"], "evidence": inspected["evidence"]}
                         if task.get("complete") else None)
        saved_path = destination / "postmortem.json"
        saved = discovery.read_json(_file(discovery, saved_path, "saved postmortem")) if saved_path.exists() else None
        if saved is not None and saved != completed:
            raise discovery.ContractError("saved postmortem differs from its validated model transcript or evidence")
        status = {"round": destination.name, "scope": "model_interpretation_only",
                  "attempt": execution.get("attempt"), "numerical_status": execution.get("status"),
                  "execution_sha256": receipt["execution_sha256"], "task_state": task["state"],
                  "eligible": task["state"] != "ambiguous_transport",
                  "status": "postmortem_complete" if saved is not None else "interpretation_pending",
                  "numerical_execution_repeated": False}
        if saved is not None or not execute:
            return status
        if not status["eligible"]:
            raise discovery.ContractError("postmortem request has no complete response; no automatic replay. "
                "Establish that endpoint work stopped before explicit transport recovery.")
        try:
            output = discovery.interpret_execution(client, project, record, execution)
            discovery.save_stage_output(destination, "postmortem", output)
            discovery.append_event(project, {"event": "interpretation_resumed", "round": destination.name,
                "execution_sha256": receipt["execution_sha256"], "attempt": execution.get("attempt")})
        except Exception as exc:
            discovery.record_round_failure(project, destination, exc)
            raise
        return {**status, "task_state": "complete", "status": "postmortem_complete"}
