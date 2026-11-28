"""Legacy size failure import requires affirmative, unchanged pre-review evidence."""

import copy
import hashlib
import json
from pathlib import Path
import shutil
import tempfile
import unittest

import discovery_size_recovery as recovery


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def check_binding(spec, record):
    selected = record["selected_hypothesis"]
    expected = {"round": record["round"], "hypothesis_id": selected["id"],
                "sha256": record["protocol_sha256"], "spec_json": canonical(selected)}
    if spec.get("protocol") != expected:
        raise ValueError("changed protocol binding")


class LegacyFixture:
    """A minimal trace with the same durable receipts as the real legacy path."""

    def __init__(self, root, revision=1):
        self.project = root / "project"
        self.destination = self.project / ".discovery/rounds/r-test-size"
        self.calls = self.destination / "calls"
        self.calls.mkdir(parents=True)
        self.proposals = self.project / ".lab/proposals"
        self.proposals.mkdir(parents=True)
        self.selected = {"id": "H1", "statement": "A fixed synthetic endpoint exceeds zero.",
                         "falsifier": "The fixed endpoint is at or below zero."}
        self.record = {"round": self.destination.name, "selected_hypothesis": self.selected,
                       "protocol_sha256": sha(canonical(self.selected).encode()),
                       "status": "candidate_not_tested", "blocking_reasons": [],
                       "max_implementation_revisions": revision}
        binding = ("\n[protocol]\n" + f'round = "{self.record["round"]}"\n'
                   + 'hypothesis_id = "H1"\n'
                   + f'sha256 = "{self.record["protocol_sha256"]}"\n'
                   + "spec_json = " + json.dumps(canonical(self.selected), ensure_ascii=False) + "\n")
        self.question = "Implement the registered hypothesis.\n" + binding
        (self.destination / "lab_question.txt").write_text(self.question, encoding="utf-8")
        write_json(self.destination / "round.json", self.record)
        write_json(self.destination / "execution_started.json", {"protocol_sha256": self.record["protocol_sha256"]})
        write_json(self.destination / "error.json", {"type": "ContractError", "message": recovery.LEGACY_MESSAGE})
        self.spec = {"id": "fixed-fixture", "code": "derive.py", "verifier": "verify.py",
                     "title": "Fixed experiment", "plan": "Compute the fixed endpoint.",
                     "protocol": {"round": self.record["round"], "hypothesis_id": "H1",
                                  "sha256": self.record["protocol_sha256"], "spec_json": canonical(self.selected)}}
        spec_bytes = ("id = \"fixed-fixture\"\ncode = \"derive.py\"\nverifier = \"verify.py\"\n"
                      "title = \"Fixed experiment\"\nplan = \"Compute the fixed endpoint.\"\n"
                      + binding).encode()
        self.events = [{"event": "init", "l0": "l0"}]
        self.reviews = []
        self.revision = revision
        for index in range(revision + 1):
            pid = f"p{index + 1:04d}"
            directory = self.proposals / pid
            directory.mkdir()
            normal = f"# implementation revision {index}\nprint('exact calculation')\n".encode()
            code = normal + b"#" * 61000 if index == revision else normal
            verifier = b"print('independent verifier')\n"
            payloads = {"experiment.toml": spec_bytes, "derive.py": code, "verify.py": verifier}
            for filename, raw in payloads.items():
                (directory / filename).write_bytes(raw)
            prompt = ("Task: " + self.question).encode()
            (directory / "prompt.md").write_bytes(prompt)
            start = {"event": "proposal_started", "proposal": pid, "problem": self.question,
                     "prompt_sha256": sha(prompt), "exposure": "full", "agent": {"profile": "headless"}}
            args = ["propose", "--problem-file", str(self.destination / "lab_question.txt"),
                    "--profile", "headless", "--timeout", "60", "--exposure", "full"]
            if index:
                context = self.destination / f"implementation_revision_{index:02d}"
                context.mkdir()
                prior = self.proposals / f"p{index:04d}"
                context_payloads = {"previous-code.py": (prior / "derive.py").read_bytes(),
                                    "previous-verifier.py": (prior / "verify.py").read_bytes(),
                                    "previous-spec.toml": (prior / "experiment.toml").read_bytes(),
                                    "frozen-protocol.json": (canonical(self.selected) + "\n").encode(),
                                    "implementation-review.json": (canonical({"reviews": self.reviews,
                                        "carried_findings": self.reviews[-1]["carried_findings"],
                                        "instruction": "Repair the unchanged frozen protocol."}) + "\n").encode()}
                manifest = {"schema_version": 1, "kind": "implementation_revision",
                            "round": self.record["round"], "revision": index,
                            "protocol_sha256": self.record["protocol_sha256"],
                            "files": {name: sha(raw) for name, raw in context_payloads.items()}}
                for name, raw in context_payloads.items():
                    (context / name).write_bytes(raw)
                write_json(context / "manifest.json", manifest)
                context_payloads["manifest.json"] = (context / "manifest.json").read_bytes()
                shutil.copytree(context, directory / "revision_context")
                start["revision_context"] = {"manifest": manifest,
                    "files": {name: {"sha256": sha(raw), "bytes": len(raw)} for name, raw in context_payloads.items()},
                    "scope": "prior authored implementation and review; no additional data partition"}
                write_json(directory / "input_manifest.json", {"revision_context": start["revision_context"]})
                args += ["--revision-context", str(context)]
            finished = {"event": "proposal_finished", "proposal": pid, "status": "valid",
                        "l0_intact": True, "files": {name: sha(raw) for name, raw in payloads.items()}}
            if index:
                finished["revision_context_intact"] = True
            self.events += [start, finished]
            log = "lab-propose.json" if index == 0 else f"lab-propose-revision-{index:02d}.json"
            write_json(self.destination / log, {"returncode": 0, "args": args, "stdout": "", "stderr": ""})
            if index < revision:
                self.write_review(index, payloads)
        self.seal()

    def write_review(self, index, payloads):
        output = {"verdict": "revise", "protocol_mismatches": [],
                  "correctness_risks": ["The fixed sign differs from the registered subtraction."],
                  "verification_gaps": [], "protocol_blockers": [],
                  "reason": "Correct the fixed arithmetic sign under the frozen endpoint."}
        reviews = {role: copy.deepcopy(output) for role in recovery.ROLES}
        sources = {"code": sha(payloads["derive.py"]), "verifier": sha(payloads["verify.py"])}
        aggregate = {"verdict": "revise", "revision": index, "protocol_blockers": [],
                     "protocol_mismatches": [], "correctness_risks": output["correctness_risks"],
                     "verification_gaps": [], "reviews": reviews, "reviewed_sources": sources,
                     "reviewed_spec_file_sha256": sha(payloads["experiment.toml"]),
                     "reviewed_spec_sha256": sha(canonical(self.spec).encode()),
                     "carried_findings": [{"id": "F1", "role": "algorithm_reviewer",
                                           "category": "correctness_risks", "description": output["correctness_risks"][0]}]}
        write_json(self.destination / f"implementation_review_{index:02d}.json", aggregate)
        self.reviews.append(aggregate)
        files = {key: {"sha256": sources[key], "content": payloads[filename].decode()}
                 for key, filename in (("code", "derive.py"), ("verifier", "verify.py"))}
        evidence = ("\n# Protocol\n" + canonical(self.record) + "\n# Spec\n" + canonical(self.spec)
                    + "\n# Sources\n" + canonical(files))
        for role in recovery.ROLES:
            checkpoint = role if index == 0 else f"{role}_revision_{index:02d}"
            body = {"messages": [{"role": "system", "content": "Review independently."},
                                 {"role": "user", "content": [{"type": "text", "text": evidence}]}]}
            request = {"role": checkpoint, "context_sha256": "a" * 64, "contract_version": 2,
                       "request": body, "request_sha256": sha(canonical(body).encode())}
            response_body = {"choices": [{"finish_reason": "stop", "message": {"content": canonical(output)}}]}
            response = {"response": response_body, "response_sha256": sha(canonical(response_body).encode())}
            request_path = self.calls / (checkpoint + ".request.json")
            response_path = self.calls / (checkpoint + ".response.json")
            write_json(request_path, request)
            write_json(response_path, response)
            write_json(self.calls / (checkpoint + ".accepted.json"), {
                "contract_version": 2, "context_sha256": "a" * 64,
                "request": request_path.name, "request_sha256": sha(request_path.read_bytes()),
                "response_sha256": sha(response_path.read_bytes()), "output_sha256": sha(canonical(output).encode())})

    def seal(self):
        rows, previous = [], ""
        for index, item in enumerate(self.events):
            event = {**item, "seq": index + 1, "prev": previous}
            row = json.dumps(event)
            rows.append(row)
            previous = sha(row.encode())
        (self.project / ".lab/ledger.jsonl").write_text("\n".join(rows) + "\n")

    def load(self):
        return recovery.load_legacy_size_failure(self.project, self.destination, self.record,
                                                  check_binding=check_binding)


class SizeRecoveryEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)

    def test_initial_and_revised_size_failures_preserve_consumed_budget_and_are_read_only(self):
        for revision in (0, 1, 2):
            with self.subTest(revision=revision):
                fixture = LegacyFixture(self.root / str(revision), revision)
                before = {p: sha(p.read_bytes()) for p in fixture.project.rglob("*") if p.is_file()}
                result = fixture.load()
                self.assertEqual(result["revision"], revision)
                self.assertEqual(result["proposal"]["proposal"], f"p{revision + 1:04d}")
                self.assertEqual(len(result["reviews"]), revision)
                self.assertEqual(len(result["reviewed_proposals"]), revision)
                self.assertEqual(len(result["implementation_history"]), revision)
                self.assertNotIn("code", result["original_spec"])
                self.assertFalse(result["source_budget"]["within_budget"])
                self.assertEqual(before, {p: sha(p.read_bytes()) for p in fixture.project.rglob("*") if p.is_file()})
                if revision:
                    self.assertEqual(result["reviews"][-1]["carried_findings"][0]["id"], "F1")

    def test_generated_code_or_spec_edits_invalidate_the_sealed_proposal_receipt(self):
        for filename in ("derive.py", "experiment.toml"):
            with self.subTest(filename=filename):
                fixture = LegacyFixture(self.root / filename)
                path = fixture.proposals / "p0002" / filename
                path.write_bytes(path.read_bytes() + b"\n# unreviewed change\n")
                with self.assertRaisesRegex(ValueError, "sealed proposal receipt"):
                    fixture.load()

    def test_prior_review_response_or_acceptance_cannot_be_replaced(self):
        for suffix in ("accepted", "response"):
            with self.subTest(suffix=suffix):
                fixture = LegacyFixture(self.root / suffix)
                path = fixture.calls / f"algorithm_reviewer.{suffix}.json"
                value = json.loads(path.read_text())
                value["output_sha256" if suffix == "accepted" else "response_sha256"] = "0" * 64
                write_json(path, value)
                with self.assertRaisesRegex(ValueError, "hash changed"):
                    fixture.load()

    def test_prior_carried_findings_cannot_disappear_from_saved_context(self):
        fixture = LegacyFixture(self.root)
        path = fixture.destination / "implementation_review_00.json"
        value = json.loads(path.read_text())
        value["carried_findings"] = [{"id": "F2", "description": "A substituted finding"}]
        write_json(path, value)
        with self.assertRaisesRegex(ValueError, "earlier reviews or carried findings"):
            fixture.load()

    def test_partial_review_of_target_is_not_retried_for_better_votes(self):
        fixture = LegacyFixture(self.root)
        write_json(fixture.calls / "algorithm_reviewer_revision_01.request.json", {})
        with self.assertRaisesRegex(ValueError, "already has reviewer activity"):
            fixture.load()

    def test_broken_ledger_chain_and_missing_finish_are_not_resume_evidence(self):
        fixture = LegacyFixture(self.root / "chain")
        path = fixture.project / ".lab/ledger.jsonl"
        rows = path.read_text().splitlines()
        row = json.loads(rows[1])
        row["prev"] = "f" * 64
        rows[1] = json.dumps(row)
        path.write_text("\n".join(rows) + "\n")
        with self.assertRaisesRegex(ValueError, "hash chain"):
            fixture.load()
        fixture = LegacyFixture(self.root / "finish")
        fixture.events.pop()
        fixture.seal()
        with self.assertRaisesRegex(ValueError, "terminal authoring receipt"):
            fixture.load()

    def test_adoption_and_execution_anywhere_in_chain_prevent_recovery(self):
        for mode in ("adopt", "attempt", "direct_proposal_attempt", "alternate_directory", "canonical_directory",
                     "partial_alternate_adoption", "partial_execution_snapshot"):
            with self.subTest(mode=mode):
                fixture = LegacyFixture(self.root / mode)
                if mode == "adopt":
                    fixture.events.append({"event": "proposal_adopted", "proposal": "p0001", "name": "alternate"})
                    fixture.seal()
                elif mode == "attempt":
                    fixture.events.append({"event": "attempt_started", "attempt": "e1",
                                           "experiment_path": "experiments/discovery-r-test-size"})
                    fixture.seal()
                elif mode == "direct_proposal_attempt":
                    fixture.events.append({"event": "attempt_started", "attempt": "e1",
                                           "experiment_path": ".lab/proposals/p0002", "claim": {"proposal": None}})
                    fixture.seal()
                elif mode == "alternate_directory":
                    write_json(fixture.project / "experiments/alternate/provenance.json", {"proposal": "p0002"})
                elif mode in ("partial_alternate_adoption", "partial_execution_snapshot"):
                    target = fixture.project / ("experiments/alternate/experiment.toml"
                             if mode == "partial_alternate_adoption" else ".lab/runs/e1/source/experiment.toml")
                    target.parent.mkdir(parents=True)
                    shutil.copy2(fixture.proposals / "p0002/experiment.toml", target)
                else:
                    (fixture.project / "experiments/discovery-r-test-size").mkdir(parents=True)
                with self.assertRaisesRegex(ValueError, "adopted|execution attempt"):
                    fixture.load()

    def test_terminal_or_new_recovery_artifacts_do_not_grant_another_attempt(self):
        for filename in ("execution.json", "implementation_review.json", "implementation_recovery_started.json",
                         "implementation_size_00.json"):
            with self.subTest(filename=filename):
                fixture = LegacyFixture(self.root / filename)
                write_json(fixture.destination / filename, {})
                with self.assertRaisesRegex(ValueError, "terminal|already has size-recovery"):
                    fixture.load()

    def test_missing_or_changed_authoring_log_and_different_error_refuse(self):
        fixture = LegacyFixture(self.root / "log")
        (fixture.destination / "lab-propose-revision-01.json").unlink()
        with self.assertRaisesRegex(ValueError, "subprocess history"):
            fixture.load()
        fixture = LegacyFixture(self.root / "error")
        write_json(fixture.destination / "error.json", {"type": "ContractError", "message": "review failed"})
        with self.assertRaisesRegex(ValueError, "original pre-review size failure"):
            fixture.load()

    def test_changed_prior_source_context_and_symlinks_refuse(self):
        fixture = LegacyFixture(self.root / "context")
        path = fixture.proposals / "p0002/revision_context/previous-code.py"
        path.write_text("print('substituted')\n")
        with self.assertRaisesRegex(ValueError, "archived revision context differs"):
            fixture.load()
        fixture = LegacyFixture(self.root / "symlink")
        path = fixture.proposals / "p0002/derive.py"
        outside = fixture.project / "alias.py"
        path.rename(outside)
        path.symlink_to(outside)
        with self.assertRaisesRegex(ValueError, "symlink"):
            fixture.load()

    def test_rejection_and_protocol_blockers_cannot_be_recast_as_size_only_repairs(self):
        for key, value in (("verdict", "reject"), ("protocol_blockers", ["The endpoint is undefined."])):
            with self.subTest(key=key):
                fixture = LegacyFixture(self.root / key)
                path = fixture.destination / "implementation_review_00.json"
                review = json.loads(path.read_text())
                review[key] = value
                write_json(path, review)
                with self.assertRaisesRegex(ValueError, "intact revisable checkpoint"):
                    fixture.load()

    def test_byte_only_overflow_does_not_explain_the_legacy_character_exception(self):
        fixture = LegacyFixture(self.root, revision=0)
        path = fixture.proposals / "p0001/derive.py"
        path.write_text("#" + "é" * 31000, encoding="utf-8")
        fixture.events[-1]["files"]["derive.py"] = sha(path.read_bytes())
        fixture.seal()
        with self.assertRaisesRegex(ValueError, "supported legacy size failure"):
            fixture.load()


if __name__ == "__main__":
    unittest.main()
