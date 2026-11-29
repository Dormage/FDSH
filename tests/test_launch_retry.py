"""Retry a proved prelaunch failure without recycling an actual experiment.

The legacy fixture retains the exact frozen task and the old harness's E2BIG
diagnostic. Missing results, model errors, and completed numeric trials do not
stand in for that evidence. HTTP replies remain plans, never observations.
"""

from collections import Counter
import contextlib
import copy
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

import test_discovery_recovery as recovery


fixtures = recovery.fixtures
discovery = fixtures.discovery
ROOT = Path(__file__).resolve().parent.parent
QUESTION = "Which material allocation efficiency claims survive reconstruction uncertainty?"


def snapshot(directory):
    return {path.relative_to(directory).as_posix(): path.read_bytes()
            for path in directory.rglob("*") if path.is_file()}


class TestLaunchRetry(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.project = discovery.bootstrap(self.root / "project")
        (self.project / "l0/pairs.csv").write_text(
            "unit,plate,observed,baseline\nu1,p1,1,3\nu2,p2,2,2.5\nu3,p3,3,2\n",
            encoding="utf-8")
        self.lab("init", "--l0", "l0")
        self.ledger = self.project / ".lab/ledger.jsonl"
        self.old = self.project / ".discovery/rounds/r20261128T100000-launch-failed"
        self.old.mkdir(parents=True)
        self.proposal = "p0001"
        self.proposal_dir = self.project / ".lab/proposals" / self.proposal
        self.proposal_dir.mkdir(parents=True)
        selected = recovery.proposed()["hypotheses"][0]
        selected.update({
            "purpose": "measurement_audit",
            "statement": "The registered paired material allocation efficiency exceeds its numerical baseline in this synthetic fixture.",
            "falsifier": "The independently recomputed paired mean difference is at or below the fixed zero threshold.",
            "required_data": ["The registered pairs.csv synthetic numeric fixture"],
            "primary_outcome": "The arithmetic mean of observed minus baseline values in pairs.csv.",
            "baseline": "The predeclared paired baseline column of the synthetic numeric fixture.",
            "minimum_effect": "The paired mean difference must be strictly above zero.",
            "algorithm_outline": "Compute paired differences and independently recompute the difference of sums using decimal arithmetic.",
            "computational_budget": "One pass through the three registered rows and no parameter search.",
            "execution_parameters": {"seed": 1729, "runtime_seconds": 30,
                                     "data_file": "pairs.csv", "observed_column": "observed",
                                     "baseline_column": "baseline"},
        })
        self.selected = selected
        brief = (self.project / "development_brief.md").read_text(encoding="utf-8")
        self.retrieval = discovery.search_corpus(
            self.project / "l0/papers/fungal_networks", QUESTION + " " + brief, 8)
        (self.old / "brief.md").write_text(brief, encoding="utf-8")
        self.record = {
            "schema_version": 1, "round": self.old.name,
            "status": "candidate_not_tested", "blocking_reasons": [],
            "hypotheses": [selected], "selected_hypothesis": selected,
            "brief_sha256": discovery.file_hash(self.old / "brief.md"),
            "corpus_sha256": self.retrieval["corpus_sha256"],
            "protocol_sha256": discovery.digest(selected), "confirmatory": False,
        }
        self.write(self.old / "round.json", self.record)
        outputs = {"skeptic": fixtures.audit(), "measurement_auditor": fixtures.audit()}
        self.question = discovery.execution_prompt(self.record, outputs)
        (self.old / "lab_question.txt").write_text(self.question, encoding="utf-8")
        (self.proposal_dir / "prompt.md").write_text(
            "Frozen legacy input\n" + self.question, encoding="utf-8")
        self.append({"event": "proposal_started", "proposal": self.proposal,
                     "problem": self.question, "started_at": "2026-11-28T10:00:00Z"})
        self.write(self.old / "lab-propose.json", {
            "args": ["propose", "--problem", self.question, "--exposure", "full"],
            "returncode": 2, "stdout": "p0001 asking headless for one experiment\n",
            "stderr": "lab: could not run the agent (/usr/bin/dsh): [Errno 7] Argument list too long: '/usr/bin/dsh'\n",
        })
        self.write(self.old / "error.json", {
            "type": "ContractError", "message": "lab propose failed; see lab-propose.json"})

    def lab(self, *args):
        proc = subprocess.run(
            [sys.executable, str(ROOT / "lab"), "--project", str(self.project), *args],
            capture_output=True, text=True, timeout=30)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        return proc

    def write(self, path, document):
        path.parent.mkdir(parents=True, exist_ok=True)
        fixtures.write_json(path, document)

    def append(self, event):
        lines = self.ledger.read_text(encoding="utf-8").splitlines() if self.ledger.exists() else []
        lines = [line for line in lines if line.strip()]
        previous = hashlib.sha256(lines[-1].encode("utf-8")).hexdigest() if lines else ""
        row = {**event, "seq": len(lines) + 1, "prev": previous}
        with self.ledger.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(row) + "\n")

    def evidence(self):
        return discovery.launch_retry_evidence(
            self.project, self.old, discovery.read_json(self.old / "round.json"))

    @contextlib.contextmanager
    def variant(self):
        original = snapshot(self.project)
        try:
            yield
        finally:
            shutil.rmtree(self.project)
            for relative, data in original.items():
                path = self.project / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)

    def config(self, url, **extra):
        path = self.project / "endpoint.toml"
        lines = ["[model]", "base_url = " + json.dumps(url), 'name = "launch-retry-fixture"',
                 'api_key_env = "FDSH_TEST_KEY"', "max_parallel = 3", "timeout_s = 10"]
        lines.extend(f"{key} = {json.dumps(value)}" for key, value in extra.items())
        # This fixture resumes the legacy adjudicator call after a terminal
        # length response; fresh planning decomposes that response immediately.
        lines.extend(["[research]", 'planning_mode = "legacy"', "image_derived_graphs = false",
                      'implementation_review = "whole"'])  # legacy three-review endpoint fixture
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return path

    def round(self, cfg, **kwargs):
        with patch.dict(os.environ, {"FDSH_TEST_KEY": "launch-retry-fixture-secret"}):
            return discovery.run_round(
                self.project, cfg, self.project / "l0/papers/fungal_networks", QUESTION,
                self.project / "development_brief.md", **kwargs)

    def test_legacy_e2big_receipt_is_bound_read_only_and_kept_in_history(self):
        before = snapshot(self.project)
        proof = self.evidence()
        self.assertIsNotNone(proof)
        self.assertEqual(proof["kind"], "legacy_e2big")
        self.assertEqual(proof["round"], self.old.name)
        self.assertEqual(proof["proposal"], self.proposal)
        self.assertEqual(proof["protocol_sha256"], self.record["protocol_sha256"])
        self.assertEqual(proof["ledger_sha256"], discovery.file_hash(self.ledger))
        self.assertEqual(proof["proof_sha256"], discovery.file_hash(self.old / "lab-propose.json"))
        self.assertEqual(self.project / proof["proof_file"], self.old / "lab-propose.json")
        history = discovery.research_history(self.project)
        self.assertEqual(len(history), 1)
        self.assertTrue(history[0]["retryable_launch_failure"])
        self.assertEqual(history[0]["launch_retry_evidence"], proof)
        self.assertEqual(history[0]["execution_status"], "not_tested")
        self.assertIsNone(history[0]["result"])
        self.assertEqual(snapshot(self.project), before)

    def test_structured_prelaunch_failure_is_eligible_without_a_legacy_error_string(self):
        (self.old / "lab-propose.json").unlink()
        finish = {"event": "proposal_finished", "proposal": self.proposal,
                  "status": "invalid", "agent_exit": -1, "files": {},
                  "launch_error": {"type": "AgentLaunchError", "errno": 7,
                                   "message": "E2BIG before DSH started", "agent_started": False}}
        self.append(finish)
        self.write(self.old / "execution.json", {
            "status": "invalid", "tested": False, "proposal": self.proposal})
        (self.proposal_dir / "agent.log").write_text("E2BIG before DSH started\n", encoding="utf-8")
        before = snapshot(self.project)
        proof = self.evidence()
        self.assertEqual(proof["kind"], "structured_agent_launch_failure")
        self.assertEqual(proof["proof_sha256"], discovery.file_hash(self.ledger))
        self.assertEqual(snapshot(self.project), before)
        for case in ("started", "non_boolean", "successful_exit", "program_files", "missing_message"):
            with self.subTest(case=case), self.variant():
                self.assertEqual(self.evidence()["kind"], "structured_agent_launch_failure")
                lines = self.ledger.read_text(encoding="utf-8").splitlines()
                changed = copy.deepcopy(finish)
                if case == "started":
                    changed["launch_error"]["agent_started"] = True
                elif case == "non_boolean":
                    changed["launch_error"]["agent_started"] = 0
                elif case == "successful_exit":
                    changed["agent_exit"] = 0
                elif case == "program_files":
                    changed["files"] = {"derive.py": "a" * 64}
                else:
                    changed["launch_error"].pop("message")
                self.ledger.write_text("\n".join(lines[:-1]) + "\n", encoding="utf-8")
                self.append(changed)
                self.assertIsNone(self.evidence())

    def test_absent_or_malformed_provenance_never_grants_a_retry(self):
        for case in ("missing_ledger", "empty_ledger", "malformed_ledger", "nonobject_event",
                     "broken_seal", "missing_lock", "malformed_lock", "missing_question", "missing_log"):
            with self.subTest(case=case), self.variant():
                if case == "missing_ledger":
                    self.ledger.unlink()
                elif case == "empty_ledger":
                    self.ledger.write_text("", encoding="utf-8")
                elif case == "malformed_ledger":
                    with self.ledger.open("a") as handle:
                        handle.write("{partial event\n")
                elif case == "nonobject_event":
                    with self.ledger.open("a") as handle:
                        handle.write("[]\n")
                elif case == "broken_seal":
                    self.append({"event": "unrelated_note"})
                    self.ledger.write_text(self.ledger.read_text().replace('"seq": 2', '"seq": 9'))
                elif case == "missing_lock":
                    (self.project / ".lab/l0.lock").unlink()
                elif case == "malformed_lock":
                    self.write(self.project / ".lab/l0.lock", {"l0": "l0", "files": []})
                elif case == "missing_question":
                    (self.old / "lab_question.txt").unlink()
                else:
                    (self.old / "lab-propose.json").unlink()
                self.assertIsNone(self.evidence())

    def test_protocol_linkage_requires_one_exact_task_and_matching_round_digest(self):
        for case in ("digest", "round", "different_task", "unbound_task", "ambiguous_proposal"):
            with self.subTest(case=case), self.variant():
                if case in ("digest", "round"):
                    record = copy.deepcopy(self.record)
                    record["protocol_sha256" if case == "digest" else "round"] = "wrong"
                    self.write(self.old / "round.json", record)
                elif case == "different_task":
                    (self.old / "lab_question.txt").write_text(self.question + "\nChanged task.\n")
                elif case == "unbound_task":
                    (self.old / "lab_question.txt").write_text("Unbound execution request.\n")
                    self.ledger.unlink()
                    self.append({"event": "proposal_started", "proposal": self.proposal,
                                 "problem": "Unbound execution request.\n"})
                else:
                    self.append({"event": "proposal_started", "proposal": "p0002", "problem": self.question})
                self.assertIsNone(self.evidence())

    def test_timeout_or_an_agent_reported_size_error_is_not_a_prelaunch_receipt(self):
        for case in ("zero_exit", "timeout", "agent_message", "agent_log", "invalid_implementation"):
            with self.subTest(case=case), self.variant():
                log = discovery.read_json(self.old / "lab-propose.json")
                if case == "zero_exit":
                    log["returncode"] = 0
                elif case == "timeout":
                    log = {"args": ["propose"], "status": "interrupted", "timeout_s": 900,
                           "stderr": "The agent timed out after starting", "scientific_verdict": None}
                elif case == "agent_message":
                    log["stderr"] = "An experiment tool reported [Errno 7] Argument list too long"
                elif case == "agent_log":
                    (self.proposal_dir / "agent.log").write_text("An agent actually returned output.\n")
                else:
                    self.append({"event": "proposal_finished", "proposal": self.proposal,
                                 "status": "invalid", "agent_exit": 1, "files": {},
                                 "problems": ["Generated verifier omitted the fixed threshold"]})
                self.write(self.old / "lab-propose.json", log)
                self.assertIsNone(self.evidence())

    def test_any_adoption_attempt_or_downstream_artifact_vetoes_retry_including_aliases(self):
        cases = ("adopt_log", "run_log", "review_log", "experiment_dir", "program_file",
                 "adopted_alias", "adopted_round_name", "attempt_path", "attempt_claim_alias",
                 "partial_alias_adoption", "tested", "attempt", "verdict", "wrong_execution_status")
        for case in cases:
            with self.subTest(case=case), self.variant():
                if case in ("adopt_log", "run_log", "review_log"):
                    name = {"adopt_log": "lab-adopt.json", "run_log": "lab-run.json",
                            "review_log": "implementation_review.json"}[case]
                    self.write(self.old / name, {})
                elif case == "experiment_dir":
                    (self.project / "experiments" / ("discovery-" + self.old.name)).mkdir(parents=True)
                elif case == "program_file":
                    (self.proposal_dir / "derive.py").write_text("print('already generated')\n")
                elif case == "adopted_alias":
                    self.append({"event": "proposal_adopted", "proposal": self.proposal, "name": "other-name"})
                elif case == "adopted_round_name":
                    self.append({"event": "proposal_adopted", "proposal": "p0099", "name": "discovery-" + self.old.name})
                elif case == "attempt_path":
                    self.append({"event": "attempt_started", "attempt": "exp-0001",
                                 "experiment_path": "experiments/discovery-" + self.old.name})
                elif case == "attempt_claim_alias":
                    self.append({"event": "attempt_finished", "attempt": "exp-0001", "status": "rejected",
                                 "claim": {"proposal": self.proposal}, "experiment_path": "experiments/alias"})
                elif case == "partial_alias_adoption":
                    self.write(self.project / "experiments/alias/provenance.json", {"proposal": self.proposal})
                else:
                    execution = {"status": "invalid", "tested": False, "proposal": self.proposal}
                    if case == "tested":
                        execution["tested"] = True
                    elif case == "attempt":
                        execution["attempt"] = "exp-0001"
                    elif case == "verdict":
                        execution["verdict"] = {"status": "rejected", "result": {"metrics": {"gap": -0.5}}}
                    else:
                        execution["status"] = "implementation_needs_revision"
                    self.write(self.old / "execution.json", execution)
                self.assertIsNone(self.evidence())

    def test_resumed_round_requires_current_proof_not_a_frozen_retry_exemption(self):
        for case in ("adopted_since_checkpoint", "old_round_no_longer_present"):
            with self.subTest(case=case), self.variant():
                state = recovery.ScriptedEndpoint({
                    "proposer": [{"answer": {"hypotheses": [self.selected], "abstain_reason": ""}}],
                    "adjudicator": [{"answer": recovery.adjudicated(), "finish_reason": "length"},
                                    {"answer": recovery.adjudicated()}],
                })
                with recovery.scripted_endpoint(state) as url:
                    cfg = self.config(url, schema_retries=0)
                    with self.assertRaises(discovery.ContractError):
                        self.round(cfg)
                    interrupted = next(path for path in self.old.parent.iterdir() if path != self.old)
                    frozen_history = (interrupted / "history.json").read_bytes()
                    self.assertTrue(json.loads(frozen_history)[0]["retryable_launch_failure"])
                    if case == "adopted_since_checkpoint":
                        self.append({"event": "proposal_adopted", "proposal": self.proposal, "name": "later-alias"})
                    else:
                        shutil.rmtree(self.old)
                    with patch.object(discovery, "execute_in_lab") as execute:
                        resumed = self.round(cfg, resume=interrupted.name)
                    execute.assert_not_called()
                record = discovery.read_json(resumed / "round.json")
                self.assertEqual(record["status"], "needs_revision_or_data")
                self.assertTrue(any("identical hypothesis" in reason for reason in record["blocking_reasons"]))
                self.assertEqual(record["retry_of_launch_failures"], [])
                self.assertFalse((resumed / "execution.json").exists())
                self.assertEqual((interrupted / "history.json").read_bytes(), frozen_history)
                self.assertEqual(state.counts, {"proposer": 1, "skeptic": 1, "measurement": 1, "adjudicator": 2})
                self.assertEqual(state.errors, [])

    def test_new_http_round_retries_launch_failure_through_review_and_numeric_gates(self):
        self.lab("claims", "add", "--file", str(self.project / "l0/papers/fungal_networks/curated_claims.json"))
        agent, programs = fixtures.computation_agent(self.root)
        state = fixtures.EndpointState()
        state.hypothesis = copy.deepcopy(self.selected)
        state.review_barrier = threading.Barrier(3, timeout=5)
        state.post_evidence = ["execution", "code.log", "verifier.log", "artifact:result.json"]
        old_files = snapshot(self.old)
        old_proposal = snapshot(self.proposal_dir)
        old_ledger = self.ledger.read_bytes()
        env = {"DSH_BIN": str(agent), "DSH_PROMPT_TRANSPORT": "stdin",
               "FDSH_TEST_PROGRAMS": str(programs), "FDSH_TEST_KEY": "launch-retry-fixture-secret"}
        with fixtures.endpoint(state) as url, patch.dict(os.environ, env), contextlib.redirect_stdout(io.StringIO()):
            destination = self.round(self.config(url), execute=True, timeout=20)
        self.assertNotEqual(destination, self.old)
        record = discovery.read_json(destination / "round.json")
        self.assertEqual(record["protocol_sha256"], self.record["protocol_sha256"])
        self.assertEqual(record["blocking_reasons"], [])
        self.assertEqual(record["retry_of_launch_failures"], [self.old.name])
        self.assertFalse(record["confirmatory"])
        execution = discovery.read_json(destination / "execution.json")
        self.assertTrue(execution["tested"])
        self.assertEqual(execution["status"], "rejected")
        self.assertAlmostEqual(execution["verdict"]["result"]["metrics"]["gap"], -0.5)
        self.assertFalse(execution["verdict"]["result"]["decision"]["computed_passed"])
        review = discovery.read_json(destination / "implementation_review.json")
        self.assertEqual(set(review["reviews"]), set(fixtures.REVIEW_ROLES))
        self.assertEqual(state.max_active_reviews, 3)
        roles = Counter(request["role"] for request in state.requests)
        for role in ("proposer", "skeptic", "measurement", "adjudicator", *fixtures.REVIEW_ROLES, "postmortem"):
            self.assertEqual(roles[role], 1)
        self.assertEqual(state.max_active, 3)
        self.assertEqual(state.errors, [])
        self.assertEqual(snapshot(self.old), old_files)
        self.assertEqual(snapshot(self.proposal_dir), old_proposal)
        self.assertTrue(self.ledger.read_bytes().startswith(old_ledger))
        events = [json.loads(line) for line in self.ledger.read_text().splitlines()]
        self.assertEqual(sum(row["event"] == "attempt_started" for row in events), 1)
        self.assertEqual(sum(row["event"] == "proposal_started" for row in events), 2)
        self.assertEqual(sum(row["event"] == "proposal_adopted" for row in events), 1)
        history = discovery.research_history(self.project)
        measured = next(row for row in history if row["round"] == destination.name)
        self.assertFalse(measured["retryable_launch_failure"])
        self.assertEqual(measured["execution_status"], "rejected")
        for path in (self.project / ".discovery").rglob("*"):
            if path.is_file():
                self.assertNotIn(b"launch-retry-fixture-secret", path.read_bytes())


if __name__ == "__main__":
    unittest.main()
