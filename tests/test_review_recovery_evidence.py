"""Only an unchanged new bounded-review checkpoint can continue review work."""

import copy
import hashlib
import json
from pathlib import Path
import shutil
import tempfile
import unittest

import discovery_review_recovery as recovery
from discovery_review import DEFAULT_POLICY
from discovery_budget import inspect_sources


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(canonical(value) + "\n", encoding="utf-8")


def check_binding(spec, record):
    selected = record["selected_hypothesis"]
    expected = {"round": record["round"], "hypothesis_id": selected["id"],
                "sha256": record["protocol_sha256"], "spec_json": canonical(selected)}
    if spec.get("protocol") != expected:
        raise ValueError("changed protocol binding")


class PendingFixture:
    """Durable pre-review receipts; no inferencing or experiment execution."""

    def __init__(self, root, revision=0, compactions=None):
        self.project = root / "project"
        self.destination = self.project / ".discovery/rounds/r-review"
        self.destination.mkdir(parents=True)
        self.proposals = self.project / ".lab/proposals"
        self.proposals.mkdir(parents=True)
        selected = {"id": "H1", "statement": "Evaluate a registered synthetic algorithm endpoint."}
        self.record = {"round": self.destination.name, "status": "candidate_not_tested",
                       "blocking_reasons": [], "selected_hypothesis": selected,
                       "protocol_sha256": sha(canonical(selected).encode()),
                       "max_implementation_revisions": 2, "max_implementation_compactions": 2,
                       "implementation_review_policy": dict(DEFAULT_POLICY)}
        self.spec = {"id": "fixed", "code": "derive.py", "verifier": "verify.py",
                     "protocol": {"round": self.record["round"], "hypothesis_id": "H1",
                                  "sha256": self.record["protocol_sha256"], "spec_json": canonical(selected)}}
        binding = "\n[protocol]\n" + "\n".join(f"{key} = {json.dumps(value)}"
                                                   for key, value in self.spec["protocol"].items()) + "\n"
        self.spec_raw = ('id = "fixed"\ncode = "derive.py"\nverifier = "verify.py"\n' + binding).encode()
        (self.project / "problem.toml").write_text('[profile]\nreview = "require"\n')
        write_json(self.project / ".lab/l0.lock", {"l0": "l0", "files": {}})
        write_json(self.destination / "round.json", self.record)
        write_json(self.destination / "settings.json", {"implementation_review_policy": DEFAULT_POLICY})
        (self.destination / "lab_question.txt").write_text("Implement the frozen protocol.\n" + binding)
        write_json(self.destination / "execution_started.json", {"protocol_sha256": self.record["protocol_sha256"]})
        write_json(self.destination / "inputs.json", {"files": {"settings.json": sha(
            (self.destination / "settings.json").read_bytes())}})
        self.events, protected, history, reviews = [], [], [], []
        plan, used = [], 0
        for correctness_revision in range(revision + 1):
            active = 0
            for step in range((compactions or {}).get(correctness_revision, 0) + 1):
                oversized = step < (compactions or {}).get(correctness_revision, 0)
                plan.append((correctness_revision, active, oversized))
                if oversized:
                    used += 1
                    active = used
        previous_sources = None
        for index, (correctness_revision, active, oversized) in enumerate(plan):
            pid = f"p{index + 1:04d}"
            directory = self.proposals / pid
            directory.mkdir()
            code = f"print({index})\n".encode() + (b"# padding\n" * 6100 if oversized else b"")
            payloads = {"experiment.toml": self.spec_raw, "derive.py": code,
                        "verify.py": b"print('independent check')\n"}
            for name, raw in payloads.items():
                (directory / name).write_bytes(raw)
            start = {"event": "proposal_started", "proposal": pid, "exposure": "full",
                     "problem": (self.destination / "lab_question.txt").read_text(),
                     "agent": {"profile": "headless"}}
            finish = {"event": "proposal_finished", "proposal": pid, "status": "valid", "l0_intact": True,
                      "files": {name: sha(raw) for name, raw in payloads.items()}}
            args = ["propose", "--problem-file", str(self.destination / "lab_question.txt"),
                    "--profile", "headless", "--timeout", "20", "--exposure", "full"]
            tag = (f"propose-compaction-{active:02d}" if active else
                   "propose" if correctness_revision == 0 else f"propose-revision-{correctness_revision:02d}")
            if index:
                kind = "implementation_compaction" if active else "implementation_revision"
                counter = active if active else correctness_revision
                manifest = {"schema_version": 1, "kind": kind, "round": self.record["round"],
                            "revision": counter, "protocol_sha256": self.record["protocol_sha256"],
                            "files": {"previous-code.py": previous_sources["code"],
                                      "previous-verifier.py": previous_sources["verifier"],
                                      "previous-spec.toml": sha(self.spec_raw),
                                      "frozen-protocol.json": sha((canonical(selected) + "\n").encode()),
                                      "implementation-review.json": sha(canonical(reviews).encode())}}
                start["revision_context"] = {"manifest": manifest}
                finish["revision_context_intact"] = True
                args += ["--revision-context", str(self.destination / f"{kind}_{counter:02d}")]
            self.events.extend([start, finish])
            write_json(self.destination / f"lab-{tag}.json", {"args": args, "returncode": 0})
            receipt = {"reviewed_sources": {"code": sha(payloads["derive.py"]),
                                             "verifier": sha(payloads["verify.py"])},
                       "reviewed_spec_file_sha256": sha(self.spec_raw)}
            previous_sources = receipt["reviewed_sources"]
            protected.append({"proposal": pid, "spec": self.spec, "receipt": receipt})
            stage = {"revision": correctness_revision, "proposal": pid, "proposal_status": "valid",
                     "protocol_sha256": self.record["protocol_sha256"], "compaction": active}
            size = inspect_sources(directory, self.spec)
            suffix = f"_compaction_{active:02d}" if active else ""
            size_file = f"implementation_size_{correctness_revision:02d}{suffix}.json"
            write_json(self.destination / size_file, {**size, **stage, "spec_sha256": sha(self.spec_raw)})
            stage.update(size_file=size_file, spec_sha256=sha(self.spec_raw),
                         source_sizes={key: value["bytes"] for key, value in size["sources"].items()})
            if oversized:
                stage["review_skipped_reason"] = "source_budget_exceeded"
            elif index < len(plan) - 1:
                review = {"revision": correctness_revision, "verdict": "revise", "protocol_blockers": [],
                          "carried_findings": [{"id": "F1", "description": "Repair the registered fixed subtraction."}],
                          **receipt}
                reviews.append(review)
                stage.update(review_file=f"implementation_review_{correctness_revision:02d}.json",
                             reviewed_sources=receipt["reviewed_sources"], review_verdict="revise")
                write_json(self.destination / f"implementation_review_{correctness_revision:02d}.json", review)
            if index < len(plan) - 1:
                history.append(stage)
        self.pid = pid
        self.directory = directory
        self.pending_file = self.destination / f"implementation_pending_{revision:02d}.json"
        self.seal()
        self.pending = {"format": recovery.FORMAT, "round": self.record["round"], "revision": revision,
                        "proposal": self.events[-1], "spec": self.spec,
                        "original_spec": {key: value for key, value in self.spec.items() if key not in ("code", "verifier")},
                        "reviews": reviews, "reviewed_proposals": protected, "implementation_history": history,
                        "compactions_used": used, "active_compaction": active,
                        "review_policy_sha256": sha(canonical(DEFAULT_POLICY).encode())}
        self.capture()

    def seal(self):
        rows, previous = [], ""
        for index, event in enumerate(self.events):
            event.update(seq=index + 1, prev=previous)
            row = canonical(event)
            rows.append(row)
            previous = sha(row.encode())
        (self.project / ".lab/ledger.jsonl").write_text("\n".join(rows) + "\n")

    def capture(self):
        paths = [self.project / "problem.toml", self.project / ".lab/l0.lock"]
        paths += [self.destination / name for name in (
            "round.json", "settings.json", "inputs.json", "lab_question.txt")]
        paths += list(self.destination.glob("implementation_review_*.json"))
        paths += list(self.destination.glob("implementation_size_*.json"))
        paths += list(self.destination.glob("lab-propose*.json"))
        for item in self.pending["reviewed_proposals"]:
            paths += [self.proposals / item["proposal"] / name
                      for name in ("experiment.toml", "derive.py", "verify.py")]
        self.pending["evidence_files"] = {path.relative_to(self.project).as_posix(): sha(path.read_bytes()) for path in paths}
        self.capture_ledger()

    def capture_ledger(self):
        raw = (self.project / ".lab/ledger.jsonl").read_bytes()
        self.pending.update(ledger_bytes=len(raw), ledger_sha256=sha(raw))
        self.save()

    def save(self):
        write_json(self.pending_file, self.pending)

    def load(self):
        return recovery.load_pending_review(self.project, self.destination, check_binding)


class PendingReviewEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)

    def test_read_only_resume_preserves_current_and_prior_evidence_and_budget(self):
        for revision in (0, 1, 2):
            with self.subTest(revision=revision):
                fixture = PendingFixture(self.root / str(revision), revision)
                before = {path: path.read_bytes() for path in fixture.project.rglob("*") if path.is_file()}
                state = fixture.load()
                self.assertEqual(state["mode"], "review_resume")
                self.assertEqual(state["pending_file"], fixture.pending_file.name)
                self.assertIsInstance(state["pending_file"], str)
                self.assertEqual(state["revision"], revision)
                self.assertEqual(state["compactions_used"], 0)
                self.assertEqual(len(state["reviews"]), revision)
                self.assertEqual(len(state["reviewed_proposals"]), revision + 1)
                self.assertEqual(state["reviewed_proposals"][-1][0], fixture.directory)
                self.assertNotIn(".lab/ledger.jsonl", state["evidence_files"])
                self.assertIn(fixture.pending_file.relative_to(fixture.project).as_posix(), state["evidence_files"])
                for path, expected in fixture.pending["evidence_files"].items():
                    self.assertEqual(state["evidence_files"][path], expected)
                after = {path: path.read_bytes() for path in fixture.project.rglob("*") if path.is_file()}
                self.assertEqual(before, after)

    def test_explicit_larger_authoring_allowances_preserve_consumed_history(self):
        fixture = PendingFixture(self.root, revision=8, compactions={0: 3})
        fixture.record.update(max_implementation_revisions=8, max_implementation_compactions=8)
        write_json(fixture.destination / "round.json", fixture.record)
        fixture.capture()
        state = fixture.load()
        self.assertEqual(state["revision"], 8)
        self.assertEqual(state["compactions_used"], 3)
        self.assertEqual(len(state["reviews"]), 8)
        self.assertEqual(len(state["implementation_history"]), 11)

    def test_three_digit_revision_is_selected_after_older_two_digit_checkpoint(self):
        fixture = PendingFixture(self.root, revision=100)
        fixture.record.update(max_implementation_revisions=100)
        write_json(fixture.destination / "round.json", fixture.record)
        fixture.capture()
        # Completed older stages have their reviews and authoring in the
        # protected history. Their pending checkpoint is no longer the target.
        old = copy.deepcopy(fixture.pending)
        old["revision"] = 99
        write_json(fixture.destination / "implementation_pending_99.json", old)
        state = fixture.load()
        self.assertEqual(state["pending_file"], "implementation_pending_100.json")
        self.assertEqual(state["revision"], 100)
        self.assertEqual(len(state["reviews"]), 100)

    def test_compaction_and_correctness_revisions_preserve_their_distinct_counters(self):
        scenarios = ((0, {0: 1}, 1, 1), (0, {0: 2}, 2, 2),
                     (1, {0: 1}, 1, 0), (1, {1: 1}, 1, 1), (1, {0: 1, 1: 1}, 2, 2))
        for index, (revision, compactions, used, active) in enumerate(scenarios):
            with self.subTest(revision=revision, compactions=compactions):
                fixture = PendingFixture(self.root / str(index), revision, compactions)
                state = fixture.load()
                self.assertEqual((state["compactions_used"], state["active_compaction"]), (used, active))
                self.assertEqual(state["implementation_history"], fixture.pending["implementation_history"])
                self.assertEqual(len(state["implementation_history"]), revision + used)
                for path in fixture.destination.glob("implementation_size_*.json"):
                    self.assertIn(path.relative_to(fixture.project).as_posix(), state["evidence_files"])

    def test_pending_counter_only_edits_cannot_refund_a_consumed_compaction(self):
        fixture = PendingFixture(self.root, compactions={0: 1})
        self.assertEqual(fixture.load()["compactions_used"], 1)
        ledger = (fixture.project / ".lab/ledger.jsonl").read_bytes()
        for used, active in ((0, 0), (1, 0), (2, 1), (2, 2)):
            with self.subTest(used=used, active=active):
                fixture.pending.update(compactions_used=used, active_compaction=active)
                fixture.save()
                with self.assertRaisesRegex(ValueError, "consumed compaction counters"):
                    fixture.load()
        self.assertEqual((fixture.project / ".lab/ledger.jsonl").read_bytes(), ledger)

    def test_pending_history_edits_cannot_erase_or_reclassify_a_stage(self):
        fixture = PendingFixture(self.root, revision=1, compactions={0: 1})
        original = copy.deepcopy(fixture.pending["implementation_history"])
        for mutation in (lambda history: history.clear(),
                         lambda history: history.pop(0),
                         lambda history: history.reverse(),
                         lambda history: history[0].update(review_skipped_reason="not_needed"),
                         lambda history: history[1].update(compaction=0),
                         lambda history: history[1].update(review_verdict="aligned")):
            fixture.pending["implementation_history"] = copy.deepcopy(original)
            mutation(fixture.pending["implementation_history"])
            fixture.save()
            with self.assertRaisesRegex(ValueError, "pending implementation history"):
                fixture.load()

    def test_size_and_authoring_receipts_are_required_and_bound(self):
        fixture = PendingFixture(self.root, compactions={0: 1})
        for name in ("implementation_size_00.json", "implementation_size_00_compaction_01.json",
                     "lab-propose.json", "lab-propose-compaction-01.json"):
            with self.subTest(name=name):
                path = fixture.destination / name
                relative = path.relative_to(fixture.project).as_posix()
                expected = fixture.pending["evidence_files"].pop(relative)
                fixture.save()
                with self.assertRaisesRegex(ValueError, "omitted an? (implementation size|authoring) receipt"):
                    fixture.load()
                fixture.pending["evidence_files"][relative] = expected
                fixture.save()
                raw = path.read_bytes()
                path.write_bytes(raw + b"\n")
                with self.assertRaisesRegex(ValueError, "evidence changed"):
                    fixture.load()
                path.write_bytes(raw)
        # Even a re-captured source-size claim must match the actual archived code.
        path = fixture.destination / "implementation_size_00.json"
        value = json.loads(path.read_text())
        value["within_budget"] = True
        write_json(path, value)
        fixture.capture()
        with self.assertRaisesRegex(ValueError, "stage size receipt"):
            fixture.load()

    def test_repair_type_and_counter_must_match_the_sealed_authoring_context(self):
        fixture = PendingFixture(self.root, compactions={0: 1})
        manifest = fixture.events[-2]["revision_context"]["manifest"]
        manifest.update(kind="implementation_revision", revision=1)
        fixture.seal()
        fixture.capture_ledger()
        with self.assertRaisesRegex(ValueError, "repair context changed"):
            fixture.load()

    def test_review_task_receipts_are_allowed_but_downstream_work_is_not(self):
        fixture = PendingFixture(self.root)
        write_json(fixture.destination / "calls/task.accepted.json", {"accepted": True})
        write_json(fixture.destination / "review_tasks/task.json", {"output": "partial review evidence"})
        fixture.load()
        for name in ("execution.json", "implementation_review.json", "implementation_review_00.json",
                     "implementation_review_01.json", "lab-adopt.json", "lab-run.json", "postmortem.json"):
            with self.subTest(name=name):
                path = fixture.destination / name
                write_json(path, {})
                with self.assertRaises(ValueError):
                    fixture.load()
                path.unlink()

    def test_frozen_profile_lock_sources_and_prior_review_cannot_change(self):
        fixture = PendingFixture(self.root, revision=1)
        paths = [fixture.project / "problem.toml", fixture.project / ".lab/l0.lock",
                 fixture.directory / "derive.py", fixture.proposals / "p0001/verify.py",
                 fixture.destination / "implementation_review_00.json"]
        for path in paths:
            with self.subTest(path=path):
                original = path.read_bytes()
                path.write_bytes(original + b"\n")
                with self.assertRaisesRegex(ValueError, "evidence changed"):
                    fixture.load()
                path.write_bytes(original)

    def test_any_ledger_append_prevents_implicit_replay(self):
        fixture = PendingFixture(self.root)
        fixture.events.append({"event": "proposal_started", "proposal": "p9999", "exposure": "full"})
        fixture.seal()
        with self.assertRaisesRegex(ValueError, "ledger changed"):
            fixture.load()
        # Even an independently re-captured checkpoint cannot hide later authoring.
        fixture.capture_ledger()
        with self.assertRaisesRegex(ValueError, "additional authoring"):
            fixture.load()

    def test_broken_hash_chain_is_rejected_even_if_checkpoint_hash_is_updated(self):
        fixture = PendingFixture(self.root)
        fixture.events[1]["prev"] = "0" * 64
        (fixture.project / ".lab/ledger.jsonl").write_text("\n".join(canonical(event) for event in fixture.events) + "\n")
        fixture.capture_ledger()
        with self.assertRaisesRegex(ValueError, "hash chain"):
            fixture.load()

    def test_direct_attempt_and_alternate_adoption_receipts_block_resume(self):
        for index, event in enumerate((
            {"event": "attempt_started", "experiment_path": "./.lab/proposals/p0001/"},
            {"event": "attempt_finished", "claim": {"proposal": "p0001"}},
            {"event": "proposal_adopted", "proposal": "p0001", "name": "alias"},
        )):
            with self.subTest(event=event):
                fixture = PendingFixture(self.root / str(index))
                fixture.events.append(event)
                fixture.seal()
                fixture.capture_ledger()
                with self.assertRaisesRegex(ValueError, "already (has|adopted)"):
                    fixture.load()

    def test_orphan_experiment_and_run_snapshots_block_resume_without_ledger_events(self):
        for index, relative in enumerate(("experiments/alias/experiment.toml", ".lab/runs/a0001/source/experiment.toml")):
            with self.subTest(relative=relative):
                fixture = PendingFixture(self.root / str(index))
                path = fixture.project / relative
                path.parent.mkdir(parents=True)
                path.write_bytes(fixture.spec_raw)
                with self.assertRaisesRegex(ValueError, "source snapshot"):
                    fixture.load()
        fixture = PendingFixture(self.root / "provenance")
        write_json(fixture.project / "experiments/alias/provenance.json", {"proposal": fixture.pid})
        with self.assertRaisesRegex(ValueError, "alternate-name adoption"):
            fixture.load()

    def test_invalid_policy_or_old_workflow_cannot_acquire_a_new_budget(self):
        for index, mutation in enumerate((
            lambda pending: pending.update(review_policy_sha256="0" * 64),
            lambda pending: pending.update(revision=1),
            lambda pending: pending.update(compactions_used=3),
            lambda pending: pending.update(format="legacy"),
        )):
            with self.subTest(index=index):
                fixture = PendingFixture(self.root / str(index))
                mutation(fixture.pending)
                fixture.save()
                with self.assertRaises(ValueError):
                    fixture.load()
        fixture = PendingFixture(self.root / "old")
        fixture.record["implementation_review_policy"] = {"mode": "whole"}
        write_json(fixture.destination / "round.json", fixture.record)
        fixture.capture()
        with self.assertRaisesRegex(ValueError, "policy"):
            fixture.load()

    def test_missing_or_conflicting_input_source_and_history_receipts_fail_closed(self):
        for index, mutation in enumerate((
            lambda pending: pending["evidence_files"].pop(".discovery/rounds/r-review/settings.json"),
            lambda pending: pending["evidence_files"].pop(".lab/proposals/p0001/derive.py"),
            lambda pending: pending.update(reviewed_proposals=[]),
            lambda pending: pending["original_spec"].update(id="changed"),
            lambda pending: pending["proposal"].update(files={}),
        )):
            with self.subTest(index=index):
                fixture = PendingFixture(self.root / str(index))
                mutation(fixture.pending)
                fixture.save()
                with self.assertRaises(ValueError):
                    fixture.load()

    def test_ambiguous_completion_and_checkpoint_names_are_rejected(self):
        fixture = PendingFixture(self.root)
        fixture.events.append(copy.deepcopy(fixture.events[-1]))
        fixture.events[-1]["status"] = "invalid"
        fixture.seal()
        fixture.capture_ledger()
        with self.assertRaisesRegex(ValueError, "unique valid ledger"):
            fixture.load()
        fixture = PendingFixture(self.root / "name")
        shutil.copyfile(fixture.pending_file, fixture.destination / "implementation_pending_final.json")
        with self.assertRaisesRegex(ValueError, "unambiguous"):
            fixture.load()

    def test_duplicate_json_keys_symlinks_and_traversal_are_not_trusted(self):
        fixture = PendingFixture(self.root)
        raw = fixture.pending_file.read_text()
        fixture.pending_file.write_text(raw.replace('"format":', '"format":"duplicate","format":', 1))
        with self.assertRaisesRegex(ValueError, "duplicate JSON"):
            fixture.load()
        fixture.save()
        path = fixture.directory / "derive.py"
        outside = self.root / "same-source.py"
        outside.write_bytes(path.read_bytes())
        path.unlink()
        path.symlink_to(outside)
        with self.assertRaisesRegex(ValueError, "cannot read implementation source"):
            fixture.load()
        path.unlink()
        path.write_bytes(outside.read_bytes())
        fixture.pending["evidence_files"]["../same-source.py"] = sha(outside.read_bytes())
        fixture.save()
        with self.assertRaisesRegex(ValueError, "explicit relative path"):
            fixture.load()


if __name__ == "__main__":
    unittest.main()
