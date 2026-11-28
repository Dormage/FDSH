"""Bounded code repair through real HTTP, DSH subprocesses and lab execution.

The endpoint is scripted. Generated fixture code has an actual sign defect and
is repaired before the registered negative arithmetic verdict is computed.
These tests establish orchestration and auditability, not model review quality.
"""

import copy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

import test_discovery as fixtures
import test_discovery_recovery as recovery


discovery = fixtures.discovery
ROOT = Path(__file__).resolve().parent.parent
ROLES = fixtures.REVIEW_ROLES
SIGN_EXCERPT = 'float(row[params["observed_column"]]) - float(row[params["baseline_column"]])'
DECIMAL_EXCERPT = "gap = float((observed - baseline) / len(rows))"


def aligned():
    return {"verdict": "aligned", "protocol_mismatches": [], "correctness_risks": [],
            "verification_gaps": [], "protocol_blockers": [],
            "reason": "The supplied source follows the fixed synthetic arithmetic protocol."}


def checked(*ids, status="resolved"):
    result = aligned()
    result["carried_finding_checks"] = [
        {"finding_id": finding_id, "status": status,
         "justification": "The current source subtracts the registered baseline from the observation.",
         "source_file": "code" if finding_id == "F1" else "verifier",
         "source_excerpt": SIGN_EXCERPT if finding_id == "F1" else DECIMAL_EXCERPT}
        for finding_id in ids]
    return result


class ReviewEndpoint(recovery.ScriptedEndpoint):
    def __init__(self, *, first="revise", later="resolved", two_revisions=False):
        self.hypothesis = fixtures.hypothesis()
        self.hypothesis.update({
            "purpose": "measurement_audit", "data_scope": "synthetic_only", "uses_images": False,
            "statement": "The registered paired material allocation efficiency exceeds its numerical baseline in this synthetic fixture.",
            "falsifier": "The independently recomputed paired mean difference is at or below the fixed zero threshold.",
            "required_data": ["Registered pairs.csv synthetic arithmetic observations"],
            "primary_outcome": "Arithmetic mean of observed minus baseline in the registered CSV.",
            "baseline": "The baseline column of each registered paired observation.",
            "algorithm_outline": "Compute each observed-minus-baseline contrast and independently recompute using decimal arithmetic.",
            "execution_parameters": {"seed": 1729, "runtime_seconds": 30, "data_file": "pairs.csv",
                                     "observed_column": "observed", "baseline_column": "baseline"},
        })
        scripts = {role: [{"answer": aligned()}, {"answer": checked("F1")}] for role in ROLES}
        initial = aligned()
        initial.update(verdict="revise", correctness_risks=[
            "derive.py reverses observed and baseline, changing the registered endpoint's sign."])
        scripts["algorithm_reviewer"][0] = {"answer": initial}
        if first == "reject":
            initial["verdict"] = "reject"
        elif first == "protocol":
            initial.update(verdict="aligned", correctness_risks=[], protocol_blockers=[
                "The frozen input filter requires a nonempty graph but its declared presence flag is uniformly false."])
        if later == "unresolved":
            scripts["verification_reviewer"][1] = {"answer": checked("F1", status="unresolved")}
        elif later == "missing":
            scripts["verification_reviewer"][1] = {"answer": aligned()}
        elif later == "fabricated":
            wrong = checked("F1")
            wrong["carried_finding_checks"][0]["source_excerpt"] = "this operation does not exist in either script"
            scripts["verification_reviewer"][1] = {"answer": wrong}
        if two_revisions:
            second = checked("F1")
            second.update(verdict="revise", verification_gaps=[
                "verify.py adds the baseline rather than independently subtracting it."])
            scripts["verification_reviewer"][1] = {"answer": second}
            for role in ROLES:
                scripts[role].append({"answer": checked("F1", "F2")})
        super().__init__(scripts=scripts)
        self.defaults["proposer"] = {"hypotheses": [self.hypothesis], "abstain_reason": ""}
        self.defaults["postmortem"] = {
            "assessment": "The numerical fixture retains a negative result without claiming any biological inference.",
            "evidence_ids": ["execution"], "implementation_problems": [],
            "scientific_limits": ["A scripted synthetic fixture does not establish fungal biology."],
            "next_action": "stop", "next_experiment": "Retain the negative fixture verdict and stop this bounded check."}
        self.review_barriers = {index: threading.Barrier(3, timeout=5) for index in range(3)}

    def begin(self, body):
        role, ordinal, reply = super().begin(body)
        if role in ROLES:
            self.review_barriers[ordinal].wait()
        return role, ordinal, reply


class TestImplementationRevision(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.project = discovery.bootstrap(self.root / "project")
        (self.project / "l0/pairs.csv").write_text(
            "unit,plate,observed,baseline\nu1,p1,1,3\nu2,p2,2,2.5\nu3,p3,3,2\n", encoding="utf-8")
        for args in (("init", "--l0", "l0"),
                     ("claims", "add", "--file",
                      str(self.project / "l0/papers/fungal_networks/curated_claims.json"))):
            proc = subprocess.run([sys.executable, str(ROOT / "lab"), "--project", str(self.project), *args],
                                  capture_output=True, text=True, timeout=30)
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.agent, self.programs_path = fixtures.computation_agent(self.root)
        programs = discovery.read_json(self.programs_path)
        programs["derive_good"] = programs["derive"]
        programs["derive_bad"] = programs["derive"].replace(
            SIGN_EXCERPT, 'float(row[params["baseline_column"]]) - float(row[params["observed_column"]])')
        self.assertNotEqual(programs["derive_good"], programs["derive_bad"])
        programs["verify_good"] = programs["verify"]
        programs["verify_bad"] = programs["verify"].replace(
            DECIMAL_EXCERPT, "gap = float((observed + baseline) / len(rows))")
        fixtures.write_json(self.programs_path, programs)
        agent_source = self.agent.read_text()
        agent_source = agent_source.replace(
            'Path("derive.py").write_text(programs["derive"])',
            '''context = Path("revision_context")
revision = json.loads((context / "manifest.json").read_text())["revision"] if context.is_dir() else 0
if revision:
    import hashlib
    manifest = json.loads((context / "manifest.json").read_text())
    assert set(p.name for p in context.iterdir()) == set(manifest["files"]) | {"manifest.json"}
    for name, expected in manifest["files"].items():
        assert hashlib.sha256((context / name).read_bytes()).hexdigest() == expected
    assert json.loads((context / "frozen-protocol.json").read_text()) == hyp
    assert (context / "previous-code.py").read_text() != programs["derive_good"] or revision == 2
with Path(os.environ["FDSH_TEST_AUTHOR_LOG"]).open("a") as log:
    log.write(json.dumps({"revision": revision, "cwd": os.getcwd(), "context": context.is_dir()}) + "\\n")
programs["derive"] = programs["derive_good"] if revision and os.environ.get("FDSH_TEST_UNCHANGED") != "1" else programs["derive_bad"]
if os.environ.get("FDSH_TEST_TWO_REPAIRS") == "1":
    programs["verify"] = programs["verify_good"] if revision >= 2 else programs["verify_bad"]
if revision and os.environ.get("FDSH_TEST_MUTATION"):
    changed = Path("experiment.toml").read_text()
    if os.environ["FDSH_TEST_MUTATION"] == "decision":
        changed = changed.replace("threshold = 0.0", "threshold = -999.0")
    else:
        changed = changed.replace("p_confirm = 0.6", "p_confirm = 0.9")
    Path("experiment.toml").write_text(changed)
Path("derive.py").write_text(programs["derive"])''')
        self.agent.write_text(agent_source, encoding="utf-8")
        self.author_log = self.root / "author.jsonl"
        self.env = {"DSH_BIN": str(self.agent), "FDSH_TEST_PROGRAMS": str(self.programs_path),
                    "FDSH_TEST_AUTHOR_LOG": str(self.author_log), "FDSH_TEST_KEY": "implementation-fixture-key"}

    def run_round(self, state, *, revisions=1, env=None):
        with recovery.scripted_endpoint(state) as url, patch.dict(os.environ, {**self.env, **(env or {})}):
            config = fixtures.config(self.project, url, require_graphs=False)
            with config.open("a") as handle:
                handle.write(f"max_implementation_revisions = {revisions}\n")
            # Format repair is a different feature; malformed review fixtures
            # must fail immediately instead of consuming another model script.
            config.write_text(config.read_text().replace("[research]", "schema_retries = 0\n[research]"))
            return discovery.run_round(
                self.project, config, self.project / "l0/papers/fungal_networks",
                "Which material allocation efficiency comparisons survive a numerical reconstruction audit?",
                self.project / "development_brief.md", execute=True, timeout=20)

    def round_dir(self):
        directories = list((self.project / ".discovery/rounds").iterdir())
        self.assertEqual(len(directories), 1)
        return directories[0]

    def ledger(self):
        return [json.loads(line) for line in (self.project / ".lab/ledger.jsonl").read_text().splitlines()]

    def assert_counts(self, proposals, attempts):
        events = [row["event"] for row in self.ledger()]
        self.assertEqual(events.count("proposal_started"), proposals)
        self.assertEqual(events.count("proposal_finished"), proposals)
        self.assertEqual(events.count("proposal_adopted"), attempts)
        self.assertEqual(events.count("attempt_started"), attempts)

    def test_one_code_repair_reaches_three_fresh_reviews_and_retains_negative_verdict(self):
        state = ReviewEndpoint()
        directory = self.run_round(state)
        execution = discovery.read_json(directory / "execution.json")
        self.assertTrue(execution["tested"])
        self.assertEqual(execution["status"], "rejected")
        self.assertEqual(execution["verdict"]["result"]["metrics"]["gap"], -0.5)
        self.assertFalse(execution["verdict"]["confirmatory"])
        self.assert_counts(2, 1)
        self.assertEqual([row["revision"] for row in execution["implementation_history"]], [0, 1])
        self.assertEqual([row["revision"] for row in map(json.loads, self.author_log.read_text().splitlines())], [0, 1])
        first, second = execution["implementation_history"]
        old = self.project / ".lab/proposals" / first["proposal"]
        new = self.project / ".lab/proposals" / second["proposal"]
        self.assertNotEqual(first["reviewed_sources"]["code"], second["reviewed_sources"]["code"])
        self.assertEqual(discovery.file_hash(old / "derive.py"), first["reviewed_sources"]["code"])
        self.assertEqual(discovery.file_hash(new / "derive.py"), second["reviewed_sources"]["code"])
        self.assertEqual((old / "experiment.toml").read_bytes(), (new / "experiment.toml").read_bytes())
        self.assertTrue((new / "revision_context/manifest.json").is_file())
        self.assertEqual(discovery.read_json(directory / "implementation_review_00.json")["verdict"], "revise")
        final = discovery.read_json(directory / "implementation_review_01.json")
        self.assertEqual(final["verdict"], "aligned")
        self.assertEqual(final, discovery.read_json(directory / "implementation_review.json"))
        self.assertEqual(final["carried_findings"][0]["id"], "F1")
        for role in ROLES:
            self.assertEqual(state.counts[role], 2)
            self.assertTrue((directory / "calls" / f"{role}.accepted.json").exists())
            self.assertTrue((directory / "calls" / f"{role}_revision_01.accepted.json").exists())
            self.assertEqual(final["reviews"][role]["carried_finding_checks"][0]["status"], "resolved")
        self.assertEqual(state.max_active, 3)
        self.assertEqual(state.errors, [])

    def test_rejection_and_impossible_protocol_do_not_launch_a_code_repair(self):
        for first in ("reject", "protocol"):
            with self.subTest(first=first):
                state = ReviewEndpoint(first=first)
                directory = self.run_round(state)
                execution = discovery.read_json(directory / "execution.json")
                self.assertFalse(execution["tested"])
                self.assertEqual(execution["repair_stop_reason"],
                                 "review_rejected" if first == "reject" else "protocol_or_data_blocker")
                self.assertEqual(len(execution["implementation_history"]), 1)
                self.assertEqual(state.counts["algorithm_reviewer"], 1)
                # Another study fixture is needed: a completed identical round
                # must not be recycled merely to exercise the next subcase.
                if first == "reject":
                    self.assert_counts(1, 0)
                    self.tearDownFixtureForSubcase()

    def tearDownFixtureForSubcase(self):
        self.tmp.cleanup()
        self.setUp()

    def test_unresolved_carried_finding_still_blocks_empty_lists_and_aligned_votes(self):
        state = ReviewEndpoint(later="unresolved")
        directory = self.run_round(state)
        result = discovery.read_json(directory / "execution.json")
        self.assertFalse(result["tested"])
        self.assertEqual(result["repair_stop_reason"], "revision_budget_exhausted")
        self.assertTrue(any("F1 remains unresolved" in row for row in result["implementation_review"]["verification_gaps"]))
        self.assert_counts(2, 0)
        self.assertEqual(state.counts["verification_reviewer"], 2)

    def test_missing_or_fabricated_resolution_evidence_cannot_pass_review(self):
        for later in ("missing", "fabricated"):
            with self.subTest(later=later):
                with self.assertRaises(discovery.ContractError):
                    self.run_round(ReviewEndpoint(later=later))
                self.assert_counts(2, 0)
                self.assertTrue((self.round_dir() / "implementation_review_00.json").exists())
                self.assertFalse((self.round_dir() / "lab-adopt.json").exists())
                if later == "missing":
                    self.tearDownFixtureForSubcase()

    def test_revision_cannot_change_decision_or_other_experiment_specification(self):
        for mutation in ("decision", "confidence"):
            with self.subTest(mutation=mutation):
                with self.assertRaises(discovery.ContractError):
                    self.run_round(ReviewEndpoint(), env={"FDSH_TEST_MUTATION": mutation})
                self.assert_counts(2, 0)
                self.assertFalse((self.round_dir() / "implementation_review_01.json").exists())
                if mutation == "decision":
                    self.tearDownFixtureForSubcase()

    def test_unchanged_code_is_not_reconsidered_by_another_set_of_votes(self):
        state = ReviewEndpoint()
        directory = self.run_round(state, env={"FDSH_TEST_UNCHANGED": "1"})
        result = discovery.read_json(directory / "execution.json")
        self.assertEqual(result["repair_stop_reason"], "implementation_unchanged")
        self.assertFalse(result["tested"])
        self.assert_counts(2, 0)
        self.assertEqual(state.counts["algorithm_reviewer"], 1)

    def test_two_repairs_keep_old_findings_and_add_new_correctness_findings(self):
        state = ReviewEndpoint(two_revisions=True)
        directory = self.run_round(state, revisions=2, env={"FDSH_TEST_TWO_REPAIRS": "1"})
        execution = discovery.read_json(directory / "execution.json")
        self.assertTrue(execution["tested"])
        self.assertEqual(execution["verdict"]["result"]["metrics"]["gap"], -0.5)
        self.assert_counts(3, 1)
        final = discovery.read_json(directory / "implementation_review_02.json")
        self.assertEqual([row["id"] for row in final["carried_findings"]], ["F1", "F2"])
        for role in ROLES:
            self.assertEqual(state.counts[role], 3)
            self.assertEqual({row["finding_id"] for row in final["reviews"][role]["carried_finding_checks"]}, {"F1", "F2"})
        self.assertEqual(state.max_active, 3)

    def test_zero_budget_records_the_review_without_retrying(self):
        state = ReviewEndpoint()
        directory = self.run_round(state, revisions=0)
        result = discovery.read_json(directory / "execution.json")
        self.assertEqual(result["repair_stop_reason"], "revision_budget_exhausted")
        self.assert_counts(1, 0)
        self.assertEqual(state.counts["algorithm_reviewer"], 1)

    def test_repair_cannot_modify_the_previously_reviewed_proposal(self):
        original = discovery.run_process

        def tamper(command, timeout):
            result = original(command, timeout)
            if "--revision-context" in command:
                old = sorted((self.project / ".lab/proposals").glob("p*/derive.py"))[0]
                old.write_text(old.read_text() + "\n# illicit mutation of the previous proposal\n")
            return result

        with patch.object(discovery, "run_process", side_effect=tamper):
            with self.assertRaisesRegex(discovery.ContractError, "source changed after implementation review"):
                self.run_round(ReviewEndpoint())
        self.assert_counts(2, 0)
        self.assertFalse((self.round_dir() / "lab-adopt.json").exists())

    def test_repair_cannot_rewrite_prior_spec_bytes_even_with_identical_parsed_values(self):
        original = discovery.run_process

        def tamper(command, timeout):
            result = original(command, timeout)
            if "--revision-context" in command:
                old = sorted((self.project / ".lab/proposals").glob("p*/experiment.toml"))[0]
                old.write_text(old.read_text() + "\n# Rewritten after the original review\n")
            return result

        with patch.object(discovery, "run_process", side_effect=tamper):
            with self.assertRaisesRegex(discovery.ContractError, "specification bytes changed after implementation review"):
                self.run_round(ReviewEndpoint())
        self.assert_counts(2, 0)


if __name__ == "__main__":
    unittest.main()
