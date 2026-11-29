"""Citation-only repair through real HTTP, with immutable scientific judgments."""

import copy
import json
from pathlib import Path
import tempfile
import unittest

from discovery_evidence import EvidenceError, EvidenceReport, validate_evidence
from test_discovery_recovery import discovery, ScriptedEndpoint, scripted_endpoint


SOURCES = {
    "code": "def derive(values):\n    return sum(values)\n",
    "verifier": "def verify(values):\n    gap = sum(values) / len(values) - 1.0\n    return gap > 0.0\n",
    "spec": '{"decision":{"metric":"gap","operator":"gt","threshold":0.0}}',
}
CITATION = {
    "source_file": {"type": "string", "enum": list(SOURCES)},
    "source_excerpt": {"type": "string", "minLength": 1},
    "source_line": {"type": "integer", "minimum": 1},
}
SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["checks", "findings", "carried_finding_checks", "more_findings", "reason"],
    "properties": {
        "checks": {"type": "array", "minItems": 2, "maxItems": 2,
                   "x-id-field": "check_id", "x-required-ids": ["C1", "C2"], "items": {
                       "type": "object", "required": ["check_id", "status", "justification",
                                                         "source_file", "source_excerpt"],
                       "properties": {"check_id": {"type": "string", "enum": ["C1", "C2"]},
                                      "status": {"type": "string", "enum": ["satisfied", "defect", "unresolved"]},
                                      "justification": {"type": "string", "minLength": 20}, **CITATION}}},
        "findings": {"type": "array", "items": {"type": "object",
                     "required": ["category", "description", "source_file", "source_excerpt"],
                     "properties": {"category": {"type": "string", "enum": ["correctness_risks"]},
                                    "description": {"type": "string", "minLength": 20}, **CITATION}}},
        "carried_finding_checks": {"type": "array", "maxItems": 0},
        "more_findings": {"type": "boolean"}, "reason": {"type": "string", "minLength": 20},
    },
}


def answer(*, bad=False):
    return {
        "checks": [
            {"check_id": "C1", "status": "defect",
             "justification": "The declared fixture defect remains a blocker while its citation is repaired.",
             "source_file": "verifier",
             "source_excerpt": "    return observed_mean > threshold" if bad else "    return gap > 0.0"},
            {"check_id": "C2", "status": "satisfied",
             "justification": "The independent fixture reference remains unchanged during citation repair.",
             "source_file": "verifier", "source_excerpt": "def verify(values):"},
        ],
        "findings": [{"category": "correctness_risks",
                      "description": "This fixture's reported correctness finding must survive citation repair.",
                      "source_file": "verifier", "source_excerpt": "    gap = sum(values) / len(values) - 1.0"}],
        "carried_finding_checks": [], "more_findings": False,
        "reason": "Every fixed scientific judgment and finding must retain its original value.",
    }


class TestEvidenceRepair(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def client(self, url, *, name="calls", retries=2):
        return discovery.ModelClient({
            "base_url": url, "name": "evidence-repair-fixture", "api_key_env": "",
            "max_parallel": 3, "timeout_s": 2, "max_tokens": 4096, "temperature": 0.2,
            "schema_retries": retries, "http_retries": 0, "stream": False,
            "image_derived_graphs": False,
        }, self.root / name)

    def run_call(self, client, *, validator=None, evidence=True, role="implementation_reviewer_r00_decision"):
        return client.structured_call(
            role, "Inspect the fixed decision while preserving every original scientific finding.",
            validator or (lambda _value: None), schema=SCHEMA,
            evidence_validator=(lambda value: validate_evidence(value, SOURCES)) if evidence else None)

    def state(self, *answers):
        return ScriptedEndpoint({"probe": [{"answer": row} for row in answers]})

    def test_citation_repair_preserves_blocker_and_records_exact_source_evidence(self):
        bad, good = answer(bad=True), answer()
        state = self.state(bad, good)
        with scripted_endpoint(state) as url:
            client = self.client(url)
            output = self.run_call(client)
            before = {path.name: path.read_bytes() for path in client.transcript_dir.glob("*") if path.is_file()}
            self.assertEqual(self.run_call(client), output)
            after = {path.name: path.read_bytes() for path in client.transcript_dir.glob("*") if path.is_file()}
        self.assertEqual(output, good)
        self.assertEqual(output["checks"][0]["status"], "defect")
        self.assertEqual(output["findings"], bad["findings"])
        self.assertEqual(state.counts["probe"], 2)
        self.assertEqual(before, after)
        requests = [discovery.read_json(path) for _, path in client.attempts("implementation_reviewer_r00_decision")]
        self.assertEqual([row["kind"] for row in requests], ["initial", "schema_repair"])
        repair_prompt = requests[-1]["request"]["messages"][1]["content"][0]["text"]
        self.assertIn("# Citation repair boundary", repair_prompt)
        self.assertIn("/checks/0/source_excerpt", repair_prompt)
        receipts = [discovery.read_json(path) for path in client.transcript_dir.glob("*.evidence.json")]
        self.assertEqual(sorted(row["evidence_valid"] for row in receipts), [False, True])
        self.assertTrue(all(row["matches"] for row in receipts))
        accepted = discovery.read_json(client.transcript_dir / "implementation_reviewer_r00_decision.accepted.json")
        self.assertEqual(accepted["evidence_sha256"], discovery.file_hash(
            client._evidence_path(client.attempts("implementation_reviewer_r00_decision")[-1][1])))

    def test_repair_cannot_change_science_drop_findings_or_replace_valid_citations(self):
        mutations = {
            "status": lambda value: value["checks"][0].update(status="satisfied"),
            "justification": lambda value: value["checks"][0].update(justification="A different scientific reason is prohibited here."),
            "finding": lambda value: value.update(findings=[]),
            "description": lambda value: value["findings"][0].update(description="A rewritten finding must not disappear during repair."),
            "scope": lambda value: value.update(more_findings=True),
            "valid_quote": lambda value: value["checks"][1].update(source_excerpt="    return gap > 0.0"),
        }
        for name, mutate in mutations.items():
            with self.subTest(name=name):
                good = answer()
                mutate(good)
                state = self.state(answer(bad=True), good)
                with scripted_endpoint(state) as url:
                    client = self.client(url, name=name)
                    with self.assertRaisesRegex(discovery.ContractError, "changed previously valid fields"):
                        self.run_call(client)
                self.assertEqual(state.counts["probe"], 2)
                self.assertFalse(list(client.transcript_dir.glob("*.accepted.json")))

    def test_invalid_citation_tuple_can_change_file_and_add_line_with_stable_id_reordering(self):
        bad = answer()
        bad["checks"][0]["source_file"] = "code"
        good = answer()
        good["checks"][0]["source_line"] = 3
        good["checks"].reverse()
        state = self.state(bad, good)
        with scripted_endpoint(state) as url:
            output = self.run_call(self.client(url))
        self.assertEqual(output, good)
        self.assertEqual(state.counts["probe"], 2)

    def test_shape_and_evidence_failures_are_repaired_together_without_freezing_a_bad_quote(self):
        bad = answer(bad=True)
        del bad["reason"]
        state = self.state(bad, answer())
        with scripted_endpoint(state) as url:
            client = self.client(url)
            self.assertEqual(self.run_call(client), answer())
        first = discovery.read_json(client.transcript_dir / "implementation_reviewer_r00_decision.evidence.json")
        self.assertFalse(first["shape_valid"])
        self.assertFalse(first["evidence_valid"])
        self.assertEqual(state.counts["probe"], 2)

    def test_incomplete_citation_tuple_does_not_freeze_its_ungrounded_sibling_field(self):
        for missing in ("source_file", "source_excerpt"):
            with self.subTest(missing=missing):
                bad = answer(bad=True)
                bad["checks"][0]["source_file"] = "code"
                del bad["checks"][0][missing]
                state = self.state(bad, answer())
                with scripted_endpoint(state) as url:
                    self.assertEqual(self.run_call(self.client(url, name=missing)), answer())
                self.assertEqual(state.counts["probe"], 2)

    def test_a_citation_that_becomes_valid_is_frozen_during_the_next_repair(self):
        original = answer(bad=True)
        original["checks"][1]["source_excerpt"] = "def verify(unknown_parameters):"
        partial = copy.deepcopy(original)
        partial["checks"][0]["source_excerpt"] = answer()["checks"][0]["source_excerpt"]
        changed = answer()
        changed["checks"][0]["source_excerpt"] = "def verify(values):"
        state = self.state(original, partial, changed)
        with scripted_endpoint(state) as url:
            client = self.client(url)
            with self.assertRaisesRegex(discovery.ContractError, "changed previously valid fields"):
                self.run_call(client)
        self.assertEqual(state.counts["probe"], 3)
        self.assertFalse(list(client.transcript_dir.glob("*.accepted.json")))

    def test_old_complete_semantic_failure_resumes_into_citation_repair_without_repeating_initial_call(self):
        state = self.state(answer(bad=True), answer())
        with scripted_endpoint(state) as url:
            client = self.client(url)
            def old_validator(_value):
                raise ValueError("bounded review evidence must be an exact excerpt of a supplied source")
            with self.assertRaisesRegex(ValueError, "exact excerpt"):
                self.run_call(client, validator=old_validator, evidence=False)
            old_files = {path.name: path.read_bytes() for path in client.transcript_dir.glob("*") if path.is_file()}
            output = self.run_call(self.client(url))
        self.assertEqual(output, answer())
        self.assertEqual(state.counts["probe"], 2)
        for name, raw in old_files.items():
            self.assertEqual((client.transcript_dir / name).read_bytes(), raw)
        self.assertEqual(discovery.read_json(client.attempts("implementation_reviewer_r00_decision")[-1][1])["kind"], "schema_repair")

    def test_evidence_repairs_share_the_finite_schema_budget_across_continuations(self):
        state = self.state(answer(bad=True))
        with scripted_endpoint(state) as url:
            client = self.client(url, retries=1)
            for _ in range(2):
                with self.assertRaisesRegex(discovery.ContractError, "schema repair budget exhausted"):
                    self.run_call(client)
        self.assertEqual(state.counts["probe"], 2)
        self.assertEqual(len(client.attempts("implementation_reviewer_r00_decision")), 2)

    def test_interrupted_citation_repair_consumes_budget_and_retains_earlier_judgments(self):
        state = ScriptedEndpoint({"probe": [{"answer": answer(bad=True)},
                                             {"answer": answer(), "finish_reason": "length"}]})
        with scripted_endpoint(state) as url:
            client = self.client(url, retries=1)
            with self.assertRaisesRegex(discovery.ContractError, "finish_reason=length"):
                self.run_call(client)
            with self.assertRaisesRegex(discovery.ContractError, "schema repair budget exhausted"):
                self.run_call(client)
        self.assertEqual(state.counts["probe"], 2)
        self.assertFalse(list(client.transcript_dir.glob("*.accepted.json")))

    def test_plain_scientific_semantic_failure_never_enters_citation_repair(self):
        state = self.state(answer())
        with scripted_endpoint(state) as url:
            client = self.client(url)
            def blocked(_value):
                raise ValueError("the scientific scope remains contradicted")
            for _ in range(2):
                with self.assertRaisesRegex(ValueError, "scientific scope"):
                    self.run_call(client, validator=blocked)
        self.assertEqual(state.counts["probe"], 1)
        self.assertFalse(list(client.transcript_dir.glob("*.accepted.json")))

    def test_typed_evidence_error_cannot_authorize_a_scientific_field_change(self):
        state = self.state(answer())
        with scripted_endpoint(state) as url:
            client = self.client(url)
            def wrong_boundary(_value):
                raise EvidenceError([{"path": "/checks/0/status", "message": "must never be repairable"}])
            with self.assertRaisesRegex(discovery.ContractError, "non-citation field"):
                client.structured_call("probe", "A typed exception cannot exempt a scientific decision.",
                                       lambda _value: None, schema=SCHEMA, evidence_validator=wrong_boundary)
        self.assertEqual(state.counts["probe"], 1)
        self.assertFalse(list(client.transcript_dir.glob("*.accepted.json")))

    def test_accepted_sidecar_tampering_or_deletion_fails_before_another_call(self):
        for operation in ("alter", "delete"):
            with self.subTest(operation=operation):
                state = self.state(answer())
                with scripted_endpoint(state) as url:
                    client = self.client(url, name=operation)
                    self.run_call(client)
                    path = next(client.transcript_dir.glob("*.evidence.json"))
                    if operation == "alter":
                        path.write_text(path.read_text() + " ")
                    else:
                        path.unlink()
                    with self.assertRaisesRegex(discovery.CheckpointError, "source-evidence receipt"):
                        self.run_call(client)
                self.assertEqual(state.counts["probe"], 1)

    def test_legacy_accepted_checkpoint_gets_additive_evidence_without_rewriting_accepted_receipt(self):
        state = self.state(answer())
        with scripted_endpoint(state) as url:
            client = self.client(url)
            self.run_call(client, evidence=False)
            accepted = client.transcript_dir / "implementation_reviewer_r00_decision.accepted.json"
            original = accepted.read_bytes()
            self.run_call(client)
            self.assertEqual(accepted.read_bytes(), original)
            self.assertEqual(len(list(client.transcript_dir.glob("*.evidence.json"))), 1)
            path = next(client.transcript_dir.glob("*.evidence.json"))
            data = json.loads(path.read_text())
            data["evidence_valid"] = False
            path.write_text(json.dumps(data))
            with self.assertRaisesRegex(discovery.CheckpointError, "source-evidence receipt changed"):
                self.run_call(client)
        self.assertEqual(state.counts["probe"], 1)


if __name__ == "__main__":
    unittest.main()
