"""Read-only continuation evidence for the bounded implementation review.

The checkpoint exists before reviewer calls and after authoring. It grants no
authoring, adoption or numerical replay. The caller owns resume-grant policy,
current data/profile checks, model settings and the project lock.
"""

import hashlib
import json
from pathlib import Path
import re
import tomllib

from discovery_budget import _source_file, inspect_sources
from discovery_review import validate_policy


FORMAT = "fdsh-review-pending-v1"
MAX_JSON_BYTES = 16 * 1024 * 1024
MAX_LEDGER_BYTES = 64 * 1024 * 1024


def _canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False,
                      separators=(",", ":"))


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _digest(value):
    return _sha(_canonical(value).encode("utf-8"))


def _valid_sha(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def _json(raw):
    def pairs(items):
        obj = {}
        for key, value in items:
            if key in obj:
                raise ValueError("duplicate JSON key in pending-review evidence")
            obj[key] = value
        return obj

    def invalid(value):
        raise ValueError("nonfinite JSON in pending-review evidence: " + value)

    return json.loads(raw, object_pairs_hook=pairs, parse_constant=invalid)


class _Reader:
    def __init__(self, project):
        self.project, self.snapshots = project, {}

    def relative(self, path):
        path = Path(path)
        try:
            relative = path.relative_to(self.project).as_posix()
        except ValueError as exc:
            raise ValueError("pending-review evidence leaves the project") from exc
        if relative == ".":
            raise ValueError("pending-review evidence must name a file")
        return relative

    def remember(self, path, sha):
        relative = self.relative(path)
        if relative in self.snapshots and self.snapshots[relative] != sha:
            raise ValueError("pending-review evidence changed during inspection: " + relative)
        self.snapshots[relative] = sha

    def raw(self, path, maximum=MAX_JSON_BYTES):
        with _source_file(self.project, self.relative(path)) as handle:
            raw = handle.read(maximum + 1)
        if len(raw) > maximum:
            raise ValueError("pending-review evidence exceeds its read budget")
        self.remember(path, _sha(raw))
        return raw

    def obj(self, path):
        value = _json(self.raw(path))
        if not isinstance(value, dict):
            raise ValueError("pending-review JSON must be an object")
        return value

    def verify(self, relative, expected):
        if not _valid_sha(expected):
            raise ValueError("invalid pending-review evidence digest")
        digest = hashlib.sha256()
        with _source_file(self.project, relative) as handle:
            # Read a fixed initial extent. Concurrent growth must not turn a
            # bounded inspection into an endless stream.
            size = handle.seek(0, 2)
            handle.seek(0)
            remaining = size
            while remaining:
                block = handle.read(min(1024 * 1024, remaining))
                if not block:
                    raise ValueError("pending-review evidence changed during inspection")
                remaining -= len(block)
                digest.update(block)
            if handle.read(1):
                raise ValueError("pending-review evidence grew during inspection")
        if digest.hexdigest() != expected:
            raise ValueError("pending-review evidence changed: " + relative)
        self.remember(self.project / relative, expected)


def _ledger(reader):
    raw = reader.raw(reader.project / ".lab/ledger.jsonl", MAX_LEDGER_BYTES)
    events, previous, sealed = [], "", False
    for line in raw.decode("utf-8").splitlines():
        if not line.strip():
            raise ValueError("blank line in pending-review ledger evidence")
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


def _source_receipt(reader, proposal, spec, receipt, record, check_binding):
    if not isinstance(proposal, str) or not re.fullmatch(r"p[0-9]+", proposal):
        raise ValueError("invalid protected proposal identity")
    directory = reader.project / ".lab/proposals" / proposal
    raw_spec = reader.raw(directory / "experiment.toml")
    if (tomllib.loads(raw_spec.decode("utf-8")) != spec
            or receipt.get("reviewed_spec_file_sha256") != _sha(raw_spec)):
        raise ValueError("protected experiment specification changed")
    check_binding(spec, record)
    for key in ("code", "verifier"):
        relative = (directory.relative_to(reader.project) / spec[key]).as_posix()
        reader.verify(relative, receipt["reviewed_sources"][key])
    return directory, spec, receipt


def _refers_to_protocol(spec, record):
    protocol = spec.get("protocol") or {}
    return (isinstance(protocol, dict) and (protocol.get("round") == record["round"]
            or protocol.get("sha256") == record["protocol_sha256"]))


def _stage_history(reader, destination, record, pending, identities, events, reviews):
    """Reconstruct spent authoring budgets from immutable stage and ledger receipts."""
    evidence = pending["evidence_files"]
    paths = list(destination.glob("implementation_size_*.json"))
    if not 1 <= len(paths) <= record.get("max_implementation_revisions", 0) + record.get("max_implementation_compactions", 0) + 1:
        raise ValueError("implementation stage receipt census exceeds the frozen budget")
    stages = []
    for path in paths:
        if path.relative_to(reader.project).as_posix() not in evidence:
            raise ValueError("pending-review checkpoint omitted an implementation size receipt")
        size = reader.obj(path)
        identity = size.get("proposal")
        starts = [event for event in events if event["event"] == "proposal_started" and event.get("proposal") == identity]
        finishes = [event for event in events if event["event"] == "proposal_finished" and event.get("proposal") == identity]
        if (identity not in identities or len(starts) != 1 or len(finishes) != 1
                or type(starts[0].get("seq")) is not int or type(finishes[0].get("seq")) is not int
                or starts[0]["seq"] >= finishes[0]["seq"]):
            raise ValueError("implementation stage lacks unique ordered authoring receipts")
        stages.append((starts[0], finishes[0], path, size))
    stages.sort(key=lambda item: item[0]["seq"])
    if ([item[1]["proposal"] for item in stages] != list(identities)
            or stages[-1][1] != pending["proposal"]):
        raise ValueError("protected implementation history does not match the complete stage census")
    question = reader.raw(destination / "lab_question.txt").decode("utf-8")
    revision, compactions, active = 0, 0, 0
    history, author_logs = [], set()
    previous_finish, previous_sources, previous_spec = 0, None, None
    profile = stages[0][0].get("agent", {}).get("profile")
    if not isinstance(profile, str) or not profile:
        raise ValueError("implementation authoring profile is missing")
    for index, (start, finish, path, size) in enumerate(stages):
        identity = finish["proposal"]
        item = identities[identity]
        directory = reader.project / ".lab/proposals" / identity
        if (start["seq"] <= previous_finish or start.get("exposure") != "full"
                or start.get("problem") != question or start.get("agent", {}).get("profile") != profile
                or finish.get("status") != "valid" or finish.get("l0_intact") is not True
                or set(finish.get("files", {})) != {"experiment.toml", "derive.py", "verify.py"}):
            raise ValueError("implementation stage authoring changed its frozen task or deliverable")
        for name, digest in finish["files"].items():
            reader.verify(f".lab/proposals/{identity}/{name}", digest)
        stage = {"revision": revision, "proposal": identity, "proposal_status": "valid",
                 "protocol_sha256": record["protocol_sha256"], "compaction": active}
        suffix = f"_compaction_{active:02d}" if active else ""
        size_name = f"implementation_size_{revision:02d}{suffix}.json"
        report = inspect_sources(directory, item["spec"])
        spec_sha = item["receipt"]["reviewed_spec_file_sha256"]
        expected_size = {**report, **stage, "spec_sha256": spec_sha}
        if path.name != size_name or _canonical(size) != _canonical(expected_size):
            raise ValueError("implementation stage size receipt or consumed budget changed")
        commitments = {key: value for key, value in item["spec"].items() if key not in ("code", "verifier")}
        if _canonical(commitments) != _canonical(pending["original_spec"]):
            raise ValueError("an earlier implementation changed the original specification")
        tag = (f"propose-compaction-{active:02d}" if active else
               "propose" if revision == 0 else f"propose-revision-{revision:02d}")
        log_path = destination / f"lab-{tag}.json"
        author_logs.add(log_path.name)
        if log_path.relative_to(reader.project).as_posix() not in evidence:
            raise ValueError("pending-review checkpoint omitted an authoring receipt")
        log = reader.obj(log_path)
        args = log.get("args", [])
        try:
            timeout = args[args.index("--timeout") + 1]
            if str(int(timeout)) != timeout or int(timeout) < 1:
                raise ValueError("invalid authoring timeout")
        except (ValueError, IndexError):
            raise ValueError("implementation stage has an invalid authoring command") from None
        expected_args = ["propose", "--problem-file", str(destination / "lab_question.txt"),
                         "--profile", profile, "--timeout", timeout, "--exposure", "full"]
        context = start.get("revision_context")
        if index:
            kind = "implementation_compaction" if active else "implementation_revision"
            counter = active if active else revision
            expected_args += ["--revision-context", str(destination / f"{kind}_{counter:02d}")]
            manifest = (context or {}).get("manifest", {})
            expected_context = {"schema_version": 1, "kind": kind, "round": record["round"],
                                "revision": counter, "protocol_sha256": record["protocol_sha256"]}
            expected_files = {"previous-code.py": previous_sources["code"],
                              "previous-verifier.py": previous_sources["verifier"],
                              "previous-spec.toml": previous_spec,
                              "frozen-protocol.json": _sha((_canonical(record["selected_hypothesis"]) + "\n").encode())}
            if (set(manifest) != {*expected_context, "files"}
                    or any(manifest.get(key) != value for key, value in expected_context.items())
                    or set(manifest["files"]) != {*expected_files, "implementation-review.json"}
                    or any(manifest["files"].get(key) != value for key, value in expected_files.items())
                    or not _valid_sha(manifest["files"].get("implementation-review.json"))
                    or finish.get("revision_context_intact") is not True):
                raise ValueError("implementation stage repair context changed its type, counter or prior sources")
        elif context is not None:
            raise ValueError("initial implementation unexpectedly consumes a repair context")
        if type(log.get("returncode")) is not int or log["returncode"] != 0 or args != expected_args:
            raise ValueError("implementation stage authoring command is inconsistent")
        stage.update(size_file=size_name, spec_sha256=spec_sha,
                     source_sizes={key: value["bytes"] for key, value in report["sources"].items()})
        previous_sources = {key: value["sha256"] for key, value in report["sources"].items()}
        previous_spec, previous_finish = spec_sha, finish["seq"]
        if index == len(stages) - 1:
            if not report["within_budget"] or revision != pending["revision"]:
                raise ValueError("pending target is not the next eligible bounded review stage")
            break
        if not report["within_budget"]:
            stage["review_skipped_reason"] = "source_budget_exceeded"
            compactions += 1
            active = compactions
            if compactions > record.get("max_implementation_compactions", 0) or not report["repair_context_available"]:
                raise ValueError("implementation stage exceeded the consumed compaction budget")
        else:
            if revision >= len(reviews):
                raise ValueError("implementation correctness revision lacks its prior review")
            review = reviews[revision]
            if (review.get("reviewed_sources") != previous_sources
                    or review.get("reviewed_spec_file_sha256") != previous_spec):
                raise ValueError("prior aggregate review does not bind its authored stage")
            stage.update(review_file=f"implementation_review_{revision:02d}.json",
                         reviewed_sources=previous_sources, review_verdict=review["verdict"])
            revision += 1
            active = 0
        history.append(stage)
    if {path.name for path in destination.glob("lab-propose*.json")} != author_logs:
        raise ValueError("authoring receipt census is incomplete or ambiguous")
    if (pending["compactions_used"] != compactions or pending["active_compaction"] != active
            or _canonical(pending["implementation_history"]) != _canonical(history)):
        raise ValueError("pending implementation history or consumed compaction counters changed")
    return history, compactions, active


def load_pending_review(project, destination, check_binding):
    """Validate an unchanged pre-review checkpoint without inference or writes."""
    try:
        return _load_pending_review(project, destination, check_binding)
    except (OSError, KeyError, TypeError, AttributeError, IndexError) as exc:
        raise ValueError("incomplete or inconsistent pending-review evidence: " + str(exc)) from exc


def _load_pending_review(project, destination, check_binding):
    project, destination = Path(project).resolve(), Path(destination).absolute()
    if destination.parent != project / ".discovery/rounds":
        raise ValueError("pending review must belong to this project's round directory")
    reader = _Reader(project)
    record = reader.obj(destination / "round.json")
    if (record.get("round") != destination.name or record.get("status") != "candidate_not_tested"
            or record.get("blocking_reasons")
            or record.get("protocol_sha256") != _digest(record.get("selected_hypothesis"))):
        raise ValueError("pending review requires the original unblocked frozen round")
    policy = validate_policy(record.get("implementation_review_policy"))
    revision_limit = record.get("max_implementation_revisions", 0)
    compaction_limit = record.get("max_implementation_compactions", 0)
    if (type(revision_limit) is not int or revision_limit < 0
            or type(compaction_limit) is not int or compaction_limit < 0):
        raise ValueError("invalid frozen implementation revision or compaction budget")
    names = list(destination.glob("implementation_pending_*.json"))
    if not names or any(not re.fullmatch(r"implementation_pending_[0-9]{2,}\.json", p.name) for p in names):
        raise ValueError("no unambiguous bounded-review checkpoint exists")
    names.sort(key=lambda path: int(path.stem.removeprefix("implementation_pending_")))
    pending_file = names[-1]
    pending = reader.obj(pending_file)
    revision = pending.get("revision")
    if (pending.get("format") != FORMAT or pending.get("round") != record["round"]
            or type(revision) is not int or not 0 <= revision <= revision_limit
            or pending_file.name != f"implementation_pending_{revision:02d}.json"
            or pending.get("review_policy_sha256") != _digest(policy)):
        raise ValueError("pending-review policy, revision or protocol binding changed")
    for name in ("execution.json", "implementation_review.json", "lab-adopt.json", "lab-run.json",
                 "postmortem.json", f"implementation_review_{revision:02d}.json"):
        if (destination / name).exists() or (destination / name).is_symlink():
            raise ValueError("the round has a completed review, adoption or execution record")
    if {path.name for path in destination.glob("implementation_review_*.json")} != {
            f"implementation_review_{index:02d}.json" for index in range(revision)}:
        raise ValueError("indexed review history is incomplete or extends beyond this checkpoint")
    if reader.obj(destination / "execution_started.json").get("protocol_sha256") != record["protocol_sha256"]:
        raise ValueError("execution start changed the frozen protocol")
    evidence = pending.get("evidence_files")
    if not isinstance(evidence, dict) or not evidence or len(evidence) > 4096:
        raise ValueError("pending-review evidence census is missing or too large")
    for relative, expected in evidence.items():
        reader.verify(relative, expected)
    required = {"problem.toml", ".lab/l0.lock",
                (destination / "round.json").relative_to(project).as_posix(),
                (destination / "inputs.json").relative_to(project).as_posix(),
                (destination / "lab_question.txt").relative_to(project).as_posix()}
    if not required <= set(evidence):
        raise ValueError("pending-review checkpoint omitted required frozen inputs")
    inputs = reader.obj(destination / "inputs.json")
    if not isinstance(inputs.get("files"), dict) or not inputs["files"]:
        raise ValueError("frozen input census is missing")
    for relative, expected in inputs["files"].items():
        path = (destination.relative_to(project) / relative).as_posix()
        if evidence.get(path) != expected:
            raise ValueError("pending-review checkpoint omitted or changed a frozen input")
    raw_ledger, events = _ledger(reader)
    if (type(pending.get("ledger_bytes")) is not int or pending["ledger_bytes"] != len(raw_ledger)
            or pending.get("ledger_sha256") != _sha(raw_ledger)):
        raise ValueError("lab ledger changed after the pending-review checkpoint")

    proposal = pending["proposal"]
    pid = proposal["proposal"]
    if (proposal.get("event") != "proposal_finished" or proposal.get("status") != "valid"
            or proposal.get("l0_intact") is not True
            or len([event for event in events if event == proposal]) != 1
            or sum(event["event"] == "proposal_finished" and event.get("proposal") == pid
                   for event in events) != 1):
        raise ValueError("pending proposal lacks its unique valid ledger receipt")
    starts = [event for event in events if event["event"] == "proposal_started" and event.get("proposal") == pid]
    if (len(starts) != 1 or starts[0].get("exposure") != "full"
            or type(starts[0].get("seq")) is not int or type(proposal.get("seq")) is not int
            or events.index(starts[0]) >= events.index(proposal)):
        raise ValueError("pending proposal start is missing, unsealed or out of order")
    if any(event["event"] in ("proposal_started", "proposal_finished")
           for event in events[events.index(proposal) + 1:]):
        raise ValueError("additional authoring follows the pending target")
    spec = pending["spec"]
    check_binding(spec, record)
    commitments = {key: value for key, value in spec.items() if key not in ("code", "verifier")}
    if _canonical(pending["original_spec"]) != _canonical(commitments):
        raise ValueError("pending implementation changed the original specification")
    if set(proposal["files"]) != {"experiment.toml", "derive.py", "verify.py"}:
        raise ValueError("pending proposal deliverable receipt is incomplete")
    for name, sha in proposal["files"].items():
        reader.verify(f".lab/proposals/{pid}/{name}", sha)
    protected, identities = [], {}
    if (not isinstance(pending["reviewed_proposals"], list)
            or not 1 <= len(pending["reviewed_proposals"]) <= revision_limit + compaction_limit + 1):
        raise ValueError("protected implementation history exceeds the frozen authoring budget")
    for item in pending["reviewed_proposals"]:
        identity = item["proposal"]
        if identity in identities:
            if _canonical(item) != _canonical(identities[identity]):
                raise ValueError("conflicting protected proposal snapshots")
            continue
        identities[identity] = item
        protected.append(_source_receipt(reader, identity, item["spec"], item["receipt"], record, check_binding))
        for name in ("experiment.toml", item["spec"]["code"], item["spec"]["verifier"]):
            relative = f".lab/proposals/{identity}/{name}"
            if relative not in evidence:
                raise ValueError("pending-review checkpoint omitted protected implementation evidence")
    if pid not in identities or identities[pid]["spec"] != spec:
        raise ValueError("pending target has no protected source snapshot")
    reviews = pending["reviews"]
    if not isinstance(reviews, list) or len(reviews) != revision:
        raise ValueError("pending review changed the consumed correctness revision count")
    for index, review in enumerate(reviews):
        if (reader.obj(destination / f"implementation_review_{index:02d}.json") != review
                or review.get("revision") != index or review.get("verdict") != "revise"
                or review.get("protocol_blockers")):
            raise ValueError("prior aggregate review is not an intact revisable checkpoint")
        if (destination / f"implementation_review_{index:02d}.json").relative_to(project).as_posix() not in evidence:
            raise ValueError("pending-review checkpoint omitted a prior aggregate review")
    used, active = pending["compactions_used"], pending["active_compaction"]
    if (type(used) is not int or type(active) is not int
            or not 0 <= active <= used <= compaction_limit):
        raise ValueError("pending review changed the consumed compaction budget")
    history = pending["implementation_history"]
    if (not isinstance(history, list) or any(not isinstance(stage, dict) or stage.get("proposal") not in identities
                                           or stage.get("proposal") == pid for stage in history)):
        raise ValueError("pending implementation history is inconsistent")
    history, used, active = _stage_history(reader, destination, record, pending, identities, events, reviews)
    name = "discovery-" + record["round"]
    experiment_path = "experiments/" + name
    direct_paths = {f".lab/proposals/{identity}" for identity in identities}
    for event in events:
        if event["event"] == "proposal_adopted" and (event.get("proposal") in identities or event.get("name") == name):
            raise ValueError("a protected proposal was already adopted")
        if event["event"] in ("attempt_started", "attempt_finished"):
            raw_path = event.get("experiment_path", "")
            normal = ""
            if isinstance(raw_path, str) and raw_path:
                absolute = (project / raw_path).resolve()
                if absolute.is_relative_to(project):
                    normal = absolute.relative_to(project).as_posix()
            if (normal == experiment_path or normal in direct_paths
                    or (event.get("claim") or {}).get("proposal") in identities):
                raise ValueError("a protected proposal already has an execution attempt")
    if (project / experiment_path).exists() or (project / experiment_path).is_symlink():
        raise ValueError("the adopted experiment directory already exists")
    for pattern in ("experiments/*/experiment.toml", ".lab/runs/*/source/experiment.toml"):
        for path in project.glob(pattern):
            copied = tomllib.loads(reader.raw(path).decode("utf-8"))
            if _refers_to_protocol(copied, record):
                raise ValueError("an adopted or executed source snapshot already binds this protocol")
    for path in project.glob("experiments/*/provenance.json"):
        if reader.obj(path).get("proposal") in identities:
            raise ValueError("alternate-name adoption exists for a protected proposal")
    # The ledger may legitimately append during later adoption/run. Preserve
    # the original prefix separately from files that must remain byte-identical.
    snapshots = dict(reader.snapshots)
    snapshots.pop(".lab/ledger.jsonl", None)
    return {"mode": "review_resume", "pending_file": pending_file.name, "revision": revision,
            "proposal": proposal, "started": starts[0], "spec": spec,
            "reviews": reviews, "reviewed_proposals": protected,
            "implementation_history": history, "original_spec": pending["original_spec"],
            "compactions_used": used, "active_compaction": active,
            "evidence_files": snapshots, "ledger_sha256": _sha(raw_ledger), "ledger_bytes": len(raw_ledger)}
