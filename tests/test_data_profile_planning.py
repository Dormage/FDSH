"""Frozen input semantics and eligibility must reach planning before authoring."""

import copy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from test_discovery_recovery import ScriptedEndpoint, scripted_endpoint, proposed, adjudicated, fixtures, discovery

ROOT = Path(__file__).resolve().parents[1]


class TestDataProfilePlanning(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.project = discovery.bootstrap(self.root / "study")
        self.agent, self.programs = fixtures.computation_agent(self.root)
        self.contract = {
            "format": "fdsh-data-contract-v1",
            "graph_definition": {"status": "declared", "description": "All explicitly exported fixture edges; no biological graph claim."},
            "edge_fields": {"id": "gid", "active": "active"},
            "denominator": {"kind": "all_declared_edges"},
            "width_fields": {"key": "tid", "value": "width_px", "unit": "pixel"},
            "mapping_fields": {"graph_id": "gid", "width_key": "tid"},
            "colonies": [],
        }
        for name in ("c1", "c2"):
            folder = self.project / "l0/graphs" / name
            folder.mkdir(parents=True)
            rows = [{"gid": f"g{i}", "active": False} for i in range(4)]
            (folder / "edges.jsonl").write_text("".join(json.dumps(row) + "\n" for row in rows))
            (folder / "widths.csv").write_text("tid,width_px\nt0,2\nt1,3\n")
            (folder / "join.csv").write_text("gid,tid\n" + "".join(f"g{i},t{i}\n" for i in range(4)))
            self.contract["colonies"].append({"id": name, "split": "development",
                "edges": f"graphs/{name}/edges.jsonl", "widths": f"graphs/{name}/widths.csv",
                "mapping": f"graphs/{name}/join.csv"})
        self.contract["colonies"].append({"id": "held", "split": "holdout",
            "edges": "not-opened/edges.jsonl", "widths": "not-opened/widths.csv", "mapping": "not-opened/join.csv"})
        extra = self.project / "l0/graphs/undeclared"
        extra.mkdir()
        (extra / "edges.jsonl").write_text("not JSON: must never become a declared colony\n")
        self.contract_path = self.project / "data_contract.json"
        fixtures.write_json(self.contract_path, self.contract)
        self.initialize()

    def initialize(self):
        for args in (("init", "--l0", "l0"),
                     ("claims", "add", "--file", str(self.project / "l0/papers/fungal_networks/curated_claims.json"))):
            result = subprocess.run([sys.executable, str(ROOT / "lab"), "--project", str(self.project), *args],
                                    capture_output=True, text=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def config(self, url):
        cfg = fixtures.config(self.project, url, require_graphs=False)
        with cfg.open("a") as handle:
            handle.write('data_contract = "data_contract.json"\nmax_implementation_revisions = 1\n')
        return cfg

    def proposal(self, *, widths=True, coverage=0.8, scope="every_colony", synthetic=False):
        result = proposed()
        hyp = result["hypotheses"][0]
        hyp.update(purpose="measurement_audit", uses_images=False,
                   data_scope="synthetic_only" if synthetic else "development_data")
        hyp["input_requirements"] = {
            "data_contract_sha256": discovery.digest(self.contract), "colony_ids": ["c1", "c2"],
            "uses_widths": widths, "minimum_width_coverage": coverage if widths else None,
            "coverage_scope": scope if widths else "not_applicable",
        }
        return result

    def run_round(self, cfg, **options):
        env = {"DSH_BIN": str(self.agent), "FDSH_TEST_PROGRAMS": str(self.programs),
               "FDSH_TEST_KEY": "profile-test-secret"}
        with patch.dict(os.environ, env):
            return discovery.run_round(self.project, cfg, self.project / "l0/papers/fungal_networks",
                "Which graph reconstruction measurements remain identifiable under width uncertainty?",
                self.project / "development_brief.md", **options)

    def test_real_permitted_view_profiles_only_declared_colonies_without_a_trial(self):
        ledger = (self.project / ".lab/ledger.jsonl").read_bytes()
        report = discovery.prepare_data_profile(self.project, self.contract_path)
        self.assertEqual(report["pooled"]["widths"]["fraction"], 0.5)
        self.assertEqual(report["pooled"]["denominator_edges"], 8)
        self.assertEqual(report["pooled"]["active"]["counts"], {"boolean:false": 8})
        self.assertEqual(report["excluded_holdout_colonies"], ["held"])
        self.assertFalse(any("undeclared" in name or "not-opened" in name for name in report["files"]))
        self.assertEqual(ledger, (self.project / ".lab/ledger.jsonl").read_bytes())
        self.assertEqual(report, discovery.prepare_data_profile(self.project, self.contract_path))

    def test_width_ineligibility_vetoes_advance_before_dsh_even_with_execute(self):
        state = ScriptedEndpoint({"proposer": [{"answer": self.proposal()}]})
        with scripted_endpoint(state) as url, patch.object(discovery, "execute_in_lab") as execute:
            destination = self.run_round(self.config(url), execute=True)
            execute.assert_not_called()
        row = discovery.read_json(destination / "round.json")
        self.assertEqual(row["status"], "needs_revision_or_data")
        self.assertTrue(any("below the frozen minimum 0.800000" in value for value in row["blocking_reasons"]))
        self.assertFalse((destination / "lab_question.txt").exists())
        proposer = next(row for row in state.requests if row["role"] == "proposer")
        prompt = proposer["body"]["messages"][1]["content"][0]["text"]
        self.assertIn('"boolean:false":8', prompt)
        self.assertIn('"fraction":0.5', prompt)
        self.assertTrue((destination / "data_profile.json").is_file())
        frozen = discovery.read_json(destination / "inputs.json")["files"]
        self.assertIn("data_profile.json", frozen)
        self.assertIn("data_contract.json", frozen)

    def test_topology_question_does_not_inherit_an_unrelated_width_threshold(self):
        state = ScriptedEndpoint({"proposer": [{"answer": self.proposal(widths=False)}]})
        with scripted_endpoint(state) as url:
            destination = self.run_round(self.config(url))
        row = discovery.read_json(destination / "round.json")
        self.assertEqual(row["status"], "candidate_not_tested")
        self.assertEqual(row["blocking_reasons"], [])
        question = (destination / "lab_question.txt").read_text()
        self.assertIn('"graph_id":"gid","width_key":"tid"', question)
        self.assertIn("Do not glob for extra colonies", question)
        self.assertEqual(row["selected_hypothesis"]["input_requirements"]["minimum_width_coverage"], None)

    def test_empty_active_graph_is_exposed_and_cannot_be_reinterpreted_by_advance(self):
        self.contract["denominator"] = {"kind": "field_equals", "field": "active", "equals": True}
        fixtures.write_json(self.contract_path, self.contract)
        state = ScriptedEndpoint({"proposer": [{"answer": self.proposal(widths=False)}]})
        with scripted_endpoint(state) as url, patch.object(discovery, "execute_in_lab") as execute:
            destination = self.run_round(self.config(url), execute=True)
            execute.assert_not_called()
        row = discovery.read_json(destination / "round.json")
        self.assertTrue(any("empty_denominator" in value for value in row["blocking_reasons"]))
        self.assertEqual(row["data_contract"]["denominator"], self.contract["denominator"])

    def test_unknown_graph_meaning_blocks_functional_claim_but_allows_scoped_audit(self):
        self.contract["graph_definition"]["status"] = "unresolved"
        fixtures.write_json(self.contract_path, self.contract)
        report = discovery.prepare_data_profile(self.project, self.contract_path)
        hyp = self.proposal(widths=False)["hypotheses"][0]
        self.assertEqual(discovery.data_requirement_blocks(hyp, report), [])
        hyp["purpose"] = "discovery"
        self.assertTrue(any("graph meaning is unresolved" in item for item in discovery.data_requirement_blocks(hyp, report)))

    def test_exact_colony_ids_and_contract_hash_are_required(self):
        profile = discovery.prepare_data_profile(self.project, self.contract_path)
        for mutate in (lambda h: h["input_requirements"].update(colony_ids=["c1", "c1"]),
                       lambda h: h["input_requirements"].update(data_contract_sha256="0" * 64),
                       lambda h: h["input_requirements"].update(minimum_width_coverage=None),
                       lambda h: h.pop("input_requirements")):
            proposal = self.proposal()
            mutate(proposal["hypotheses"][0])
            with self.assertRaises(discovery.ContractError):
                discovery.validate_profiled_hypotheses(proposal, {"FNG-001"}, profile)

    def test_data_contract_is_protected_during_design_revision(self):
        original = self.proposal()["hypotheses"][0]
        schema = discovery.role_schema("protocol_reviser", source_ids={"FNG-001"}, target=original,
                                       controls=[{"id": "C1", "text": "Fix the join."}])
        item = schema["properties"]["hypotheses"]["items"]
        self.assertIn("input_requirements", item["required"])
        self.assertEqual(item["properties"]["input_requirements"]["enum"], [original["input_requirements"]])
        altered = copy.deepcopy(original)
        altered["input_requirements"]["minimum_width_coverage"] = 0.4
        document = {"hypotheses": [altered], "abstain_reason": "", "change_summary": "Attempt to evade the declared eligibility requirement.",
                    "control_responses": [{"control_id": "C1", "disposition": "addressed",
                        "justification": "The threshold was lowered to make the data look sufficient.",
                        "protocol_fields": ["input_requirements"]}]}
        with self.assertRaisesRegex(discovery.ProtectedDesignFieldError,
                                    "protected protocol fields: input_requirements") as caught:
            discovery.validate_design_revision(document, original, {"FNG-001"},
                                               [{"id": "C1", "text": "Fix the join."}])
        self.assertEqual([row["path"] for row in caught.exception.issues],
                         ["/hypotheses/0/input_requirements"])
        self.assertIn("exact original value", caught.exception.issues[0]["message"])

    def test_changed_lock_or_profiled_bytes_cannot_inherit_old_eligibility(self):
        state = ScriptedEndpoint({"proposer": [{"answer": self.proposal(widths=False)}]})
        with scripted_endpoint(state) as url:
            destination = self.run_round(self.config(url))
        row = discovery.read_json(destination / "round.json")
        discovery.check_frozen_data_profile(self.project, destination, row)
        lock_path = self.project / ".lab/l0.lock"
        original_lock = lock_path.read_bytes()
        lock = discovery.read_json(lock_path)
        lock["files"]["graphs/c1/widths.csv"] = "0" * 64
        fixtures.write_json(lock_path, lock)
        with self.assertRaisesRegex(discovery.ContractError, "L0 version changed"):
            discovery.check_frozen_data_profile(self.project, destination, row)
        lock_path.write_bytes(original_lock)
        (self.project / "l0/graphs/c1/widths.csv").write_text("tid,width_px\nt0,999\n")
        with self.assertRaisesRegex(discovery.ContractError, "profiled input changed"):
            discovery.check_frozen_data_profile(self.project, destination, row)

    def test_resume_uses_frozen_contract_and_original_implementation_budget(self):
        state = ScriptedEndpoint({"proposer": [{"answer": self.proposal(widths=False)}],
            "adjudicator": [{"answer": adjudicated(), "finish_reason": "length"}, {"answer": adjudicated()}]})
        with scripted_endpoint(state) as url:
            cfg = self.config(url)
            with self.assertRaisesRegex(discovery.ContractError, "finish_reason=length"):
                self.run_round(cfg)
            destination = next((self.project / ".discovery/rounds").iterdir())
            original = (destination / "data_profile.json").read_bytes()
            changed = copy.deepcopy(self.contract)
            changed["graph_definition"]["description"] = "Changed external proposal of meaning must not rewrite the frozen context."
            fixtures.write_json(self.contract_path, changed)
            cfg.write_text(cfg.read_text().replace("max_implementation_revisions = 1", "max_implementation_revisions = 2"))
            self.run_round(cfg, resume=destination.name)
        self.assertEqual((destination / "data_profile.json").read_bytes(), original)
        row = discovery.read_json(destination / "round.json")
        self.assertEqual(row["max_implementation_revisions"], 1)
        self.assertEqual(state.counts["proposer"], 1)
        self.assertEqual(row["data_contract"], self.contract)

    def test_cli_requires_explicit_contract_and_does_not_overwrite_l0(self):
        base = [sys.executable, str(ROOT / "discovery.py"), "inspect-data", "--project", str(self.project)]
        missing = subprocess.run(base, capture_output=True, text=True, timeout=30)
        self.assertNotEqual(missing.returncode, 0)
        self.assertIn("semantics are never guessed", missing.stderr)
        invalid = subprocess.run(base + ["--contract", str(self.contract_path), "--out", str(self.project / "l0/report.json")],
                                 capture_output=True, text=True, timeout=30)
        self.assertNotEqual(invalid.returncode, 0)
        self.assertFalse((self.project / "l0/report.json").exists())
        target = self.project / "profile.json"
        valid = subprocess.run(base + ["--contract", str(self.contract_path), "--out", str(target)],
                               capture_output=True, text=True, timeout=30)
        self.assertEqual(valid.returncode, 0, valid.stderr)
        self.assertEqual(discovery.read_json(target)["pooled"]["widths"]["fraction"], 0.5)


if __name__ == "__main__":
    unittest.main()
