"""Read-only evidence import for the old, pre-review implementation size failure.

This is deliberately narrower than general execution resume. It accepts the
specific failure emitted before any reviewer saw the final proposal, preserves
all earlier reviews and their consumed revision budget, and refuses evidence of
adoption or execution. It cannot prove that an author never ran code on its own.
The caller checks current planning/data/model bindings and owns the recovery
grant, project lock and subsequent subprocesses.
"""

import hashlib
import json
from pathlib import Path
import re
import stat
import tomllib

from discovery_budget import inspect_sources


ROLES = ("implementation_reviewer", "algorithm_reviewer", "verification_reviewer")
OUTPUTS = ("experiment.toml", "derive.py", "verify.py")
CONTEXT_FILES = ("previous-code.py", "previous-verifier.py", "previous-spec.toml",
                 "frozen-protocol.json", "implementation-review.json")
LEGACY_MESSAGE = "generated script exceeds the implementation-review budget"


def _canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False,
                      separators=(",", ":"))


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _digest(value):
    return _sha(_canonical(value).encode("utf-8"))


def _json(raw):
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError("duplicate JSON key in recovery evidence")
            result[key] = value
        return result

    def invalid(_value):
        raise ValueError("nonfinite JSON in recovery evidence")

    return json.loads(raw, object_pairs_hook=pairs, parse_constant=invalid)


class _Reader:
    def __init__(self, project):
        self.project = project
        self.snapshots = {}

    def bytes(self, path, *, ledger=False):
        path = Path(path)
        try:
            relative = path.relative_to(self.project)
        except ValueError as exc:
            raise ValueError("recovery evidence leaves the project") from exc
        current = self.project
        for part in relative.parts:
            current /= part
            if current.is_symlink():
                raise ValueError("symlink in recovery evidence: " + relative.as_posix())
        if not stat.S_ISREG(path.stat().st_mode):
            raise ValueError("recovery evidence is not a regular file: " + relative.as_posix())
        maximum = 64 * 1024 * 1024 if ledger else 16 * 1024 * 1024
        with path.open("rb") as handle:
            raw = handle.read(maximum + 1)
        if len(raw) > maximum:
            raise ValueError("recovery evidence exceeds its read budget: " + relative.as_posix())
        raw.decode("utf-8")
        if not ledger:
            key, digest = relative.as_posix(), _sha(raw)
            if key in self.snapshots and self.snapshots[key] != digest:
                raise ValueError("recovery evidence changed while being read: " + key)
            self.snapshots[key] = digest
        return raw

    def obj(self, path):
        value = _json(self.bytes(path))
        if not isinstance(value, dict):
            raise ValueError("recovery JSON must be an object: " + str(path))
        return value


def _ledger(reader):
    raw = reader.bytes(reader.project / ".lab/ledger.jsonl", ledger=True)
    events, previous, sealed = [], "", False
    for line in (line for line in raw.decode("utf-8").splitlines() if line.strip()):
        event = _json(line)
        if not isinstance(event, dict) or not isinstance(event.get("event"), str):
            raise ValueError("invalid lab ledger event")
        if "seq" in event or "prev" in event:
            if (type(event.get("seq")) is not int or event["seq"] != len(events) + 1
                    or event.get("prev") != previous):
                raise ValueError("lab ledger hash chain is inconsistent")
            sealed = True
        elif sealed:
            raise ValueError("unsealed event follows the sealed lab ledger")
        previous = _sha(line.encode("utf-8"))
        events.append(event)
    return raw, events


def _accepted_review(reader, destination, revision, role, output, evidence):
    checkpoint = role if revision == 0 else f"{role}_revision_{revision:02d}"
    calls = destination / "calls"
    accepted = reader.obj(calls / (checkpoint + ".accepted.json"))
    request_name = accepted.get("request", "")
    if (not isinstance(request_name, str)
            or not re.fullmatch(re.escape(checkpoint) + r"(?:-attempt-[0-9]+)?\.request\.json", request_name)):
        raise ValueError("prior review acceptance names an unexpected request")
    request_path = calls / request_name
    response_path = calls / request_name.replace(".request.json", ".response.json")
    request_raw, response_raw = reader.bytes(request_path), reader.bytes(response_path)
    if (accepted.get("request_sha256") != _sha(request_raw)
            or accepted.get("response_sha256") != _sha(response_raw)
            or accepted.get("output_sha256") != _digest(output)):
        raise ValueError("prior review acceptance/transcript hash changed")
    request, response = _json(request_raw), _json(response_raw)
    if (request.get("role") != checkpoint
            or request.get("context_sha256") != accepted.get("context_sha256")
            or request.get("contract_version") != accepted.get("contract_version")
            or request.get("request_sha256") != _digest(request.get("request"))):
        raise ValueError("prior review request binding changed")
    messages = request["request"].get("messages", [])
    if (len(messages) != 2 or messages[1].get("role") != "user"
            or not isinstance(messages[1].get("content"), list)
            or len(messages[1]["content"]) != 1
            or messages[1]["content"][0].get("type") != "text"
            or evidence not in messages[1]["content"][0].get("text", "")):
        raise ValueError("prior review request does not contain the frozen source evidence")
    body = response.get("response")
    if (not isinstance(body, dict) or response.get("response_sha256") != _digest(body)
            or not isinstance(body.get("choices"), list) or len(body["choices"]) != 1):
        raise ValueError("prior review response is incomplete or changed")
    choice = body["choices"][0]
    message = choice.get("message", {})
    if (choice.get("finish_reason") not in (None, "stop") or message.get("refusal")
            or message.get("tool_calls") or message.get("function_call")
            or not isinstance(message.get("content"), str)):
        raise ValueError("prior review response was not a completed JSON answer")
    content = message["content"].strip()
    fenced = re.fullmatch(r"```(?:json)?\s*([\s\S]*?)\s*```", content)
    if fenced:
        content = fenced[1]
    if _canonical(_json(content)) != _canonical(output):
        raise ValueError("prior review aggregate differs from its accepted answer")


def _revision_context(reader, destination, proposal_dir, start, revision, record,
                      prior_dir, prior_spec, prior_reviews):
    expected_names = set(CONTEXT_FILES) | {"manifest.json"}
    original = destination / f"implementation_revision_{revision:02d}"
    archived = proposal_dir / "revision_context"
    for directory in (original, archived):
        if directory.is_symlink() or set(p.name for p in directory.iterdir()) != expected_names:
            raise ValueError("prior revision context is missing, aliased or has unexpected files")
    payloads = {name: reader.bytes(original / name) for name in expected_names}
    if any(reader.bytes(archived / name) != body for name, body in payloads.items()):
        raise ValueError("archived revision context differs from the original")
    manifest = _json(payloads["manifest.json"])
    expected_manifest = {"schema_version": 1, "kind": "implementation_revision",
                         "round": record["round"], "revision": revision,
                         "protocol_sha256": record["protocol_sha256"],
                         "files": {name: _sha(payloads[name]) for name in CONTEXT_FILES}}
    if manifest != expected_manifest:
        raise ValueError("prior revision manifest does not bind its payloads/protocol")
    receipt = start.get("revision_context")
    if (not isinstance(receipt, dict) or receipt.get("manifest") != manifest
            or receipt.get("files") != {name: {"sha256": _sha(raw), "bytes": len(raw)}
                                         for name, raw in payloads.items()}):
        raise ValueError("prior revision context does not match its sealed ledger receipt")
    if reader.obj(proposal_dir / "input_manifest.json").get("revision_context") != receipt:
        raise ValueError("prior revision input manifest changed")
    comparisons = {"previous-code.py": prior_dir / prior_spec["code"],
                   "previous-verifier.py": prior_dir / prior_spec["verifier"],
                   "previous-spec.toml": prior_dir / "experiment.toml"}
    if any(payloads[name] != reader.bytes(path) for name, path in comparisons.items()):
        raise ValueError("prior revision context no longer matches the preceding implementation")
    if _canonical(_json(payloads["frozen-protocol.json"])) != _canonical(record["selected_hypothesis"]):
        raise ValueError("prior revision context changed the frozen protocol")
    feedback = _json(payloads["implementation-review.json"])
    if (feedback.get("reviews") != prior_reviews
            or feedback.get("carried_findings") != prior_reviews[-1]["carried_findings"]):
        raise ValueError("prior revision context changed the earlier reviews or carried findings")


def load_legacy_size_failure(project, destination, record, *, check_binding):
    """Return an immutable-evidence continuation seed, or raise ``ValueError``.

    Supports only the original exact size exception and a complete, unadopted
    authoring chain. No files are written and no model or generated code runs.
    """
    try:
        return _load_legacy_size_failure(project, destination, record, check_binding)
    except (OSError, KeyError, TypeError, AttributeError, IndexError) as exc:
        raise ValueError("incomplete or inconsistent implementation recovery evidence: " + str(exc)) from exc


def _load_legacy_size_failure(project, destination, record, check_binding):
    project, destination = Path(project).resolve(), Path(destination).resolve()
    rid, selected = record["round"], record["selected_hypothesis"]
    if (destination.parent != project / ".discovery/rounds" or destination.name != rid
            or not isinstance(selected, dict) or record.get("protocol_sha256") != _digest(selected)
            or record.get("status") != "candidate_not_tested" or record.get("blocking_reasons")):
        raise ValueError("recovery requires the original unblocked frozen round")
    limit = record.get("max_implementation_revisions", 0)
    if type(limit) is not int or not 0 <= limit <= 2:
        raise ValueError("invalid frozen implementation revision budget")
    reader = _Reader(project)
    if reader.obj(destination / "round.json") != record:
        raise ValueError("supplied round differs from its saved record")
    error = reader.obj(destination / "error.json")
    if (error.get("type") != "ContractError" or error.get("message") != LEGACY_MESSAGE
            or {p.name for p in destination.glob("error*.json")} != {"error.json"}):
        raise ValueError("recovery supports only the original pre-review size failure")
    for name in ("execution.json", "implementation_review.json", "lab-adopt.json", "lab-run.json",
                 "postmortem.json"):
        if (destination / name).exists():
            raise ValueError("round already has terminal review, adoption or execution evidence")
    for pattern in ("implementation_budget*", "source_budget*", "implementation_compaction*",
                    "compaction*", "size_recovery*", "implementation_recovery*", "implementation_size_*"):
        if any(destination.glob(pattern)):
            raise ValueError("round already has size-recovery or new budget evidence")
    if reader.obj(destination / "execution_started.json").get("protocol_sha256") != record["protocol_sha256"]:
        raise ValueError("execution start does not bind the frozen protocol")
    question = reader.bytes(destination / "lab_question.txt").decode("utf-8")
    binding = ("\n[protocol]\n" + f'round = "{rid}"\n'
               + f'hypothesis_id = "{selected["id"]}"\n'
               + f'sha256 = "{record["protocol_sha256"]}"\n'
               + "spec_json = " + json.dumps(_canonical(selected), ensure_ascii=False) + "\n")
    if binding not in question:
        raise ValueError("saved authoring question does not bind the frozen protocol")
    ledger_raw, events = _ledger(reader)
    starts = [event for event in events if event["event"] == "proposal_started"
              and event.get("problem") == question]
    if not 1 <= len(starts) <= limit + 1:
        raise ValueError("authoring chain is ambiguous or exceeds the frozen revision budget")
    if any(event["event"] == "proposal_started" and binding in str(event.get("problem", ""))
           and event.get("problem") != question for event in events):
        raise ValueError("another authoring question uses this frozen round")
    pids = [event.get("proposal") for event in starts]
    if (len(set(pids)) != len(pids)
            or any(not isinstance(pid, str) or not re.fullmatch(r"p[0-9]+", pid) for pid in pids)):
        raise ValueError("invalid or duplicate proposal identities in the authoring chain")
    name, experiment_path = "discovery-" + rid, "experiments/discovery-" + rid
    direct_proposal_paths = {".lab/proposals/" + pid for pid in pids}
    if (project / experiment_path).exists():
        raise ValueError("an adopted experiment directory already exists for this round")
    for event in events:
        if event["event"] == "proposal_adopted" and (
                event.get("proposal") in pids or event.get("name") == name):
            raise ValueError("a proposal in this chain was already adopted")
        if event["event"] in ("attempt_started", "attempt_finished") and (
                event.get("experiment_path") in direct_proposal_paths | {experiment_path}
                or (event.get("claim") or {}).get("proposal") in pids):
            raise ValueError("a proposal in this chain already has an execution attempt")
    for path in (project / "experiments").glob("*/provenance.json"):
        if reader.obj(path).get("proposal") in pids:
            raise ValueError("an alternate experiment directory adopted this proposal")
    # A killed adoption may have copied the specification before writing its
    # provenance/ledger event. A direct `lab run .lab/proposals/pNNNN` also has no
    # adoption provenance. The runner snapshots its specification before its
    # attempt_started event; either orphan is ambiguous and requires inspection.
    for directory, pattern in ((project / "experiments", "*/experiment.toml"),
                               (project / ".lab/runs", "*/source/experiment.toml")):
        for path in directory.glob(pattern):
            archived_spec = tomllib.loads(reader.bytes(path).decode("utf-8"))
            protocol = archived_spec.get("protocol") or {}
            if (protocol.get("round") == rid
                    or protocol.get("sha256") == record["protocol_sha256"]):
                raise ValueError("adopted or execution-snapshot specification already binds this protocol")

    reviews, reviewed_proposals, history = [], [], []
    original, prior_dir, prior_spec, previous_finish_position = None, None, None, -1
    last = len(starts) - 1
    expected_logs = {"lab-propose.json" if i == 0 else f"lab-propose-revision-{i:02d}.json"
                     for i in range(last + 1)}
    if {p.name for p in destination.glob("lab-*.json")} != expected_logs:
        raise ValueError("authoring subprocess history is incomplete or ambiguous")
    expected_review_files = {f"implementation_review_{i:02d}.json" for i in range(last)}
    if {p.name for p in destination.glob("implementation_review_*.json")} != expected_review_files:
        raise ValueError("prior indexed reviews are incomplete or the target was already reviewed")
    for path in (destination / "calls").iterdir():
        for role in ROLES:
            match = re.match(re.escape(role) + r"(?:_revision_([0-9]+))?(?:\.|-attempt-)", path.name)
            if match and int(match[1] or 0) >= last:
                raise ValueError("the oversized target already has reviewer activity")

    for revision, start in enumerate(starts):
        pid = start["proposal"]
        if (sum(event["event"] == "proposal_started" and event.get("proposal") == pid
                for event in events) != 1 or type(start.get("seq")) is not int
                or start.get("exposure") != "full"):
            raise ValueError("proposal start is duplicated, unsealed or not full-development exposure")
        finishes = [event for event in events if event["event"] == "proposal_finished"
                    and event.get("proposal") == pid]
        if (len(finishes) != 1 or finishes[0].get("status") != "valid"
                or finishes[0].get("l0_intact") is not True
                or type(finishes[0].get("seq")) is not int):
            raise ValueError("proposal has no unique valid terminal authoring receipt")
        finished = finishes[0]
        if not previous_finish_position < events.index(start) < events.index(finished):
            raise ValueError("proposal authoring events are out of order")
        previous_finish_position = events.index(finished)
        if revision and finished.get("revision_context_intact") is not True:
            raise ValueError("prior revision context was not preserved during authoring")
        proposal_dir = project / ".lab/proposals" / pid
        payloads = {filename: reader.bytes(proposal_dir / filename) for filename in OUTPUTS}
        if finished.get("files") != {filename: _sha(raw) for filename, raw in payloads.items()}:
            raise ValueError("generated implementation changed after its sealed proposal receipt")
        if start.get("prompt_sha256") != _sha(reader.bytes(proposal_dir / "prompt.md")):
            raise ValueError("saved authoring prompt changed after proposal start")
        spec = tomllib.loads(payloads["experiment.toml"].decode("utf-8"))
        if spec.get("code") != "derive.py" or spec.get("verifier") != "verify.py":
            raise ValueError("legacy recovery requires the archived derive.py and verify.py paths")
        check_binding(spec, record)
        commitments = {key: value for key, value in spec.items() if key not in ("code", "verifier")}
        if original is None:
            original = commitments
        elif _canonical(commitments) != _canonical(original):
            raise ValueError("prior implementation revision changed the frozen specification")
        log_name = "lab-propose.json" if revision == 0 else f"lab-propose-revision-{revision:02d}.json"
        log = reader.obj(destination / log_name)
        args = log.get("args", [])
        if (type(log.get("returncode")) is not int or log["returncode"] != 0
                or not isinstance(args, list) or len(args) != (9 if revision == 0 else 11)
                or args[:3] != ["propose", "--problem-file", str(destination / "lab_question.txt")]
                or args[3:5] != ["--profile", start.get("agent", {}).get("profile")]
                or args[5] != "--timeout" or not re.fullmatch(r"[1-9][0-9]*", str(args[6]))
                or args[7:9] != ["--exposure", "full"]
                or (revision and args[9:] != ["--revision-context", str(destination / f"implementation_revision_{revision:02d}")])):
            raise ValueError("proposal subprocess log does not identify the frozen authoring stage")
        if revision:
            _revision_context(reader, destination, proposal_dir, start, revision, record,
                              prior_dir, prior_spec, reviews)
        elif start.get("revision_context"):
            raise ValueError("initial proposal unexpectedly carries a revision context")
        stage = {"revision": revision, "proposal": pid, "proposal_status": "valid",
                 "protocol_sha256": record["protocol_sha256"]}
        if revision < last:
            review_name = f"implementation_review_{revision:02d}.json"
            review = reader.obj(destination / review_name)
            sources = {"code": _sha(payloads["derive.py"]), "verifier": _sha(payloads["verify.py"])}
            if (review.get("verdict") != "revise" or review.get("protocol_blockers")
                    or review.get("revision") != revision or review.get("reviewed_sources") != sources
                    or review.get("reviewed_spec_file_sha256") != _sha(payloads["experiment.toml"])
                    or review.get("reviewed_spec_sha256") != _digest(spec)
                    or not isinstance(review.get("carried_findings"), list)
                    or not 1 <= len(review["carried_findings"]) <= 64
                    or set(review.get("reviews", {})) != set(ROLES)):
                raise ValueError("earlier implementation review is not an intact revisable checkpoint")
            files = {key: {"sha256": sources[key], "content": payloads[filename].decode("utf-8")}
                     for key, filename in (("code", "derive.py"), ("verifier", "verify.py"))}
            evidence = ("\n# Protocol\n" + _canonical(record) + "\n# Spec\n" + _canonical(spec)
                        + "\n# Sources\n" + _canonical(files))
            for role in ROLES:
                _accepted_review(reader, destination, revision, role, review["reviews"][role], evidence)
            stage.update(review_file=review_name, reviewed_sources=sources,
                         review_verdict=review["verdict"], spec_sha256=_sha(payloads["experiment.toml"]))
            history.append(stage)
            reviews.append(review)
            reviewed_proposals.append((proposal_dir, spec, review))
        prior_dir, prior_spec = proposal_dir, spec

    source_budget = inspect_sources(prior_dir, prior_spec)
    # The old exception counted decoded characters. A byte-only overflow could
    # not have produced this particular legacy error and is not recovery proof.
    if (source_budget["within_budget"] or not source_budget["repair_context_available"]
            or not any(len(reader.bytes(prior_dir / prior_spec[key]).decode("utf-8")) > 60000
                       for key in ("code", "verifier"))):
        raise ValueError("final implementation is not the supported legacy size failure")
    return {"revision": last, "proposal": finished, "started": starts[-1], "spec": prior_spec,
            "reviews": reviews, "reviewed_proposals": reviewed_proposals,
            "implementation_history": history, "original_spec": original,
            "source_budget": source_budget, "evidence_files": dict(reader.snapshots),
            "ledger_sha256": _sha(ledger_raw), "ledger_bytes": len(ledger_raw)}
