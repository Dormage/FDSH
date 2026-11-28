"""Oversized authored sources get bounded repair before three complete reviews.

The model endpoint and author are scripted, while lab writes real proposals and
executes the compact arithmetic scripts. No private fungal result is implied.
"""

import hashlib
import json
import os
from unittest.mock import patch
import unittest

import test_implementation_revision as revision_fixtures


discovery = revision_fixtures.discovery
fixtures = revision_fixtures.fixtures
recovery = revision_fixtures.recovery
ROLES = revision_fixtures.ROLES


def review_endpoint(*, revise=False, unresolved=False):
    state = revision_fixtures.ReviewEndpoint(later="unresolved" if unresolved else "resolved")
    if not revise:
        for role in ROLES:
            state.scripts[role] = [{"answer": revision_fixtures.aligned()}]
    return state


class TestImplementationSize(unittest.TestCase):
    round_dir = revision_fixtures.TestImplementationRevision.round_dir
    ledger = revision_fixtures.TestImplementationRevision.ledger
    assert_counts = revision_fixtures.TestImplementationRevision.assert_counts

    def setUp(self):
        revision_fixtures.TestImplementationRevision.setUp(self)
        source = self.agent.read_text()
        start = source.index('context = Path("revision_context")')
        ending = 'Path("derive.py").write_text(programs["derive"])'
        end = source.index(ending, start) + len(ending)
        author = r'''context = Path("revision_context")
manifest = json.loads((context / "manifest.json").read_text()) if context.is_dir() else {}
kind = manifest.get("kind", "initial")
revision = manifest.get("revision", 0)
compaction = kind == "implementation_compaction"
if context.is_dir():
    import hashlib
    assert set(p.name for p in context.iterdir()) == set(manifest["files"]) | {"manifest.json"}
    for name, expected in manifest["files"].items():
        assert hashlib.sha256((context / name).read_bytes()).hexdigest() == expected
    assert json.loads((context / "frozen-protocol.json").read_text()) == hyp
with Path(os.environ["FDSH_TEST_AUTHOR_LOG"]).open("a") as log:
    log.write(json.dumps({"kind": kind, "revision": revision, "cwd": os.getcwd(),
                         "context": context.is_dir()}) + "\n")
mode = os.environ.get("FDSH_TEST_SIZE_MODE", "initial")
programs["derive"] = (programs["derive_bad"] if mode == "revision" and kind == "initial"
                      else programs["derive_good"])
programs["verify"] = programs["verify_good"]
if compaction and os.environ.get("FDSH_TEST_COMPACTION_REVERT"):
    programs["derive"] = programs["derive_bad"]
oversized = (mode == "repeat" or (mode == "initial" and not compaction)
             or (mode == "revision" and kind == "implementation_revision"))
for name in ("derive", "verify"):
    if oversized:
        programs[name] += ("\n# OVERSIZED IMPLEMENTATION SOURCE " + kind + "\n"
                           + "# redundant defensive scaffolding\n" * 2200)
    else:
        programs[name] += "\n# COMPLETE COMPACT SOURCE END\n"
if compaction and os.environ.get("FDSH_TEST_COMPACTION_MUTATION"):
    changed = Path("experiment.toml").read_text()
    if os.environ["FDSH_TEST_COMPACTION_MUTATION"] == "decision":
        changed = changed.replace("threshold = 0.0", "threshold = -999.0")
    else:
        changed = changed.replace("p_confirm = 0.6", "p_confirm = 0.9")
    Path("experiment.toml").write_text(changed)
Path("derive.py").write_text(programs["derive"])
'''
        self.agent.write_text(source[:start] + author + source[end:], encoding="utf-8")

    def run_round(self, state, *, revisions=1, compactions=1, env=None):
        with recovery.scripted_endpoint(state) as url, patch.dict(os.environ, {**self.env, **(env or {})}):
            config = fixtures.config(self.project, url, require_graphs=False)
            with config.open("a") as handle:
                handle.write(f"max_implementation_revisions = {revisions}\n")
                handle.write(f"max_implementation_compactions = {compactions}\n")
            config.write_text(config.read_text().replace("[research]", "schema_retries = 0\n[research]"))
            return discovery.run_round(
                self.project, config, self.project / "l0/papers/fungal_networks",
                "Which material allocation efficiency comparisons survive a numerical reconstruction audit?",
                self.project / "development_brief.md", execute=True, timeout=20)

    def author_kinds(self):
        return [json.loads(line)["kind"] for line in self.author_log.read_text().splitlines()]

    def assert_compact_reviews_are_complete(self, state, proposal_id, *, ordinal):
        proposal = self.project / ".lab/proposals" / proposal_id
        expected = {key: (proposal / filename).read_text(encoding="utf-8")
                    for key, filename in (("code", "derive.py"), ("verifier", "verify.py"))}
        reviewed_roles = set()
        for request in state.requests:
            if request["role"] not in ROLES or request["ordinal"] != ordinal:
                continue
            reviewed_roles.add(request["role"])
            prompt = request["body"]["messages"][1]["content"][0]["text"]
            sources, _ = json.JSONDecoder().raw_decode(prompt.split("\n# Sources\n", 1)[1])
            for key, body in expected.items():
                self.assertEqual(sources[key]["content"], body)
                self.assertEqual(sources[key]["sha256"], hashlib.sha256(body.encode()).hexdigest())
                self.assertTrue(body.endswith("# COMPLETE COMPACT SOURCE END\n"))
                self.assertLessEqual(len(body.encode()), 60000)
            self.assertNotIn("OVERSIZED IMPLEMENTATION SOURCE", prompt)
        self.assertEqual(reviewed_roles, set(ROLES))

    def test_initial_oversize_is_compacted_before_review_without_using_a_correctness_revision(self):
        state = review_endpoint()
        directory = self.run_round(state, revisions=0)
        result = discovery.read_json(directory / "execution.json")
        self.assertTrue(result["tested"])
        self.assertEqual(result["verdict"]["result"]["metrics"]["gap"], -0.5)
        self.assert_counts(2, 1)
        self.assertEqual(self.author_kinds(), ["initial", "implementation_compaction"])
        original = discovery.read_json(directory / "implementation_size_00.json")
        compact = discovery.read_json(directory / "implementation_size_00_compaction_01.json")
        self.assertFalse(original["within_budget"])
        self.assertTrue(compact["within_budget"])
        self.assertEqual(original["protocol_sha256"], compact["protocol_sha256"])
        for key, filename in (("code", "derive.py"), ("verifier", "verify.py")):
            path = self.project / ".lab/proposals" / original["proposal"] / filename
            self.assertEqual(original["sources"][key]["bytes"], path.stat().st_size)
            self.assertGreater(path.stat().st_size, 60000)
        self.assert_compact_reviews_are_complete(state, result["proposal"], ordinal=0)
        self.assertTrue(all(state.counts[role] == 1 for role in ROLES))
        self.assertEqual(state.max_active, 3)
        self.assertEqual(state.errors, [])

    def test_oversized_correctness_repair_preserves_carried_findings_through_compaction(self):
        state = review_endpoint(revise=True)
        directory = self.run_round(state, env={"FDSH_TEST_SIZE_MODE": "revision"})
        result = discovery.read_json(directory / "execution.json")
        self.assertTrue(result["tested"])
        self.assertEqual(result["verdict"]["result"]["metrics"]["gap"], -0.5)
        self.assert_counts(3, 1)
        self.assertEqual(self.author_kinds(), ["initial", "implementation_revision", "implementation_compaction"])
        original = discovery.read_json(directory / "implementation_review_00.json")
        final = discovery.read_json(directory / "implementation_review_01.json")
        self.assertEqual(original["carried_findings"][0]["id"], "F1")
        self.assertEqual(final["carried_findings"][0]["id"], "F1")
        for role in ROLES:
            self.assertEqual(state.counts[role], 2)
            self.assertEqual(final["reviews"][role]["carried_finding_checks"][0]["finding_id"], "F1")
        self.assert_compact_reviews_are_complete(state, result["proposal"], ordinal=1)
        oversized = discovery.read_json(directory / "implementation_size_01.json")
        compact = discovery.read_json(directory / "implementation_size_01_compaction_01.json")
        self.assertFalse(oversized["within_budget"])
        self.assertTrue(compact["within_budget"])

    def test_repeated_oversize_stops_with_receipts_without_review_or_numerical_attempt(self):
        state = review_endpoint()
        directory = self.run_round(state, env={"FDSH_TEST_SIZE_MODE": "repeat"})
        result = discovery.read_json(directory / "execution.json")
        self.assertEqual(result["status"], "implementation_size_budget_exhausted")
        self.assertFalse(result["tested"])
        self.assert_counts(2, 0)
        self.assertTrue(all(state.counts[role] == 0 for role in ROLES))
        self.assertEqual(len(result["implementation_history"]), 2)
        for name in ("implementation_size_00.json", "implementation_size_00_compaction_01.json"):
            receipt = discovery.read_json(directory / name)
            self.assertFalse(receipt["within_budget"])
        self.assertFalse((directory / "implementation_review.json").exists())
        self.assertFalse((directory / "lab-adopt.json").exists())

    def test_compaction_does_not_reset_an_exhausted_correctness_revision_budget(self):
        state = review_endpoint(revise=True, unresolved=True)
        directory = self.run_round(state, env={"FDSH_TEST_SIZE_MODE": "revision"})
        result = discovery.read_json(directory / "execution.json")
        self.assertFalse(result["tested"])
        self.assertEqual(result["repair_stop_reason"], "revision_budget_exhausted")
        self.assert_counts(3, 0)
        self.assertTrue(all(state.counts[role] == 2 for role in ROLES))
        self.assertTrue(any("F1 remains unresolved" in value
                            for value in result["implementation_review"]["verification_gaps"]))

    def test_compaction_cannot_reintroduce_reviewed_source_to_obtain_another_vote(self):
        state = review_endpoint(revise=True)
        directory = self.run_round(state, env={"FDSH_TEST_SIZE_MODE": "revision",
                                               "FDSH_TEST_COMPACTION_REVERT": "1"})
        result = discovery.read_json(directory / "execution.json")
        self.assertFalse(result["tested"])
        self.assertEqual(result["repair_stop_reason"], "implementation_unchanged")
        self.assert_counts(3, 0)
        self.assertEqual(self.author_kinds(), ["initial", "implementation_revision", "implementation_compaction"])
        original = discovery.read_json(directory / "implementation_review_00.json")
        compact = discovery.read_json(directory / "implementation_size_01_compaction_01.json")
        self.assertTrue(compact["within_budget"])
        self.assertEqual({key: row["sha256"] for key, row in compact["sources"].items()},
                         original["reviewed_sources"])
        self.assertTrue(all(state.counts[role] == 1 for role in ROLES))
        self.assertFalse((directory / "implementation_review_01.json").exists())
        self.assertFalse((directory / "lab-adopt.json").exists())

    def test_compaction_cannot_change_a_decision_or_other_specification_field(self):
        for mutation in ("decision", "confidence"):
            with self.subTest(mutation=mutation):
                state = review_endpoint()
                with self.assertRaises(discovery.ContractError):
                    self.run_round(state, env={"FDSH_TEST_COMPACTION_MUTATION": mutation})
                self.assert_counts(2, 0)
                self.assertTrue(all(state.counts[role] == 0 for role in ROLES))
                self.assertFalse((self.round_dir() / "lab-adopt.json").exists())
                if mutation == "decision":
                    self.tmp.cleanup()
                    self.setUp()

    def test_zero_compaction_budget_records_oversize_without_spending_review_calls(self):
        state = review_endpoint()
        directory = self.run_round(state, compactions=0)
        result = discovery.read_json(directory / "execution.json")
        self.assertEqual(result["status"], "implementation_size_budget_exhausted")
        self.assertFalse(result["tested"])
        self.assert_counts(1, 0)
        self.assertTrue(all(state.counts[role] == 0 for role in ROLES))
        self.assertFalse(discovery.read_json(directory / "implementation_size_00.json")["within_budget"])


if __name__ == "__main__":
    unittest.main()
