"""Gate feedback becomes actionable without laundering a rejection into approval."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from test_prior import FAKE_DSH, LAB, facts, lab, make_project, row, spec_of


PURPOSE_REASON = (
    "Independently check the extraction-dependent measurement before a biological "
    "comparison; an expected result still tests whether this implementation can be trusted."
)


class TestGateRemedies(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = make_project(self.temp.name)
        self.addCleanup(lab.configure_project, LAB.parent)
        lab.gate_claim.has_web = False

    def audit_spec(self):
        spec = spec_of()
        spec["claim"].update(purpose="measurement_audit", purpose_reason=PURPOSE_REASON)
        return spec

    def test_offline_incomplete_source_stays_rejected_with_attribution_remedy(self):
        spec = self.audit_spec()
        spec["novelty"] = {"queries": [], "sources": [{"url": "https://example.invalid/paper"}]}
        problems, evidence = lab.gate_claim(spec, facts(), lab.problem_profile(), [row()])
        self.assertTrue(any("url and a quote" in problem for problem in problems))
        remedy = next(item for item in evidence["gate_remedies"] if item["gate"] == "source_attribution")
        self.assertEqual([problems[i] for i in remedy["problem_indices"]],
                         [problem for problem in problems if "url and a quote" in problem])
        self.assertIn("curator summary", remedy["instruction"])
        self.assertIn("kc-*", remedy["instruction"])
        self.assertFalse(remedy["automatic_retry"])
        self.assertTrue(remedy["protocol_change_requires_new_review"])

    def test_registered_local_corpus_can_satisfy_offline_check_without_web_sources(self):
        profile = {**lab.problem_profile(), "novelty": "require"}
        spec = self.audit_spec()
        problems, evidence = lab.gate_claim(spec, facts(), profile, [row()])
        self.assertEqual(problems, [])
        self.assertEqual(evidence["novelty_status"], "corpus_checked")
        self.assertEqual(evidence["novelty_queries"], 0)
        self.assertEqual(evidence["gate_remedies"], [])
        self.assertEqual(spec["novelty"], {"queries": [], "sources": []})

    def test_unavailable_search_remedy_does_not_relax_require_mode(self):
        spec = self.audit_spec()
        spec["novelty"]["queries"] = ["an unperformed web search"]
        problems, evidence = lab.gate_claim(spec, facts(),
                                           {**lab.problem_profile(), "novelty": "require"}, [row()])
        self.assertEqual(evidence["novelty_status"], "unsupported")
        remedy = next(item for item in evidence["gate_remedies"] if item["gate"] == "unavailable_search")
        self.assertIn("Do not disable the requirement", remedy["instruction"])
        self.assertIn("no search tool", problems[remedy["problem_indices"][0]])

    def test_known_discovery_and_uncertain_critic_keep_distinct_remedies(self):
        problems = ["gate/novelty: already_tested. Known proposition.",
                    "gate/review: unclear. No completed critic answer."]
        remedies = lab.proposal_gate_remedies(problems, "discovery", {
            "verdict": "unclear", "reason": "critic timeout", "infrastructure_error": "timeout"})
        self.assertEqual([item["gate"] for item in remedies], ["known_claim", "contribution_review"])
        self.assertEqual([item["problem_indices"] for item in remedies], [[0], [1]])
        self.assertIn("explicit", remedies[0]["instruction"])
        self.assertIn("not a scientific rejection", remedies[1]["instruction"])
        self.assertTrue(all(not item["automatic_retry"] for item in remedies))

    def test_review_parser_retains_optional_advice_and_accepts_legacy_shape(self):
        old = lab.parse_review('{"verdict":"trivial","reason":"A recorded critique."}')
        self.assertTrue(old["parsed"])
        self.assertNotIn("next_step", old)
        new = lab.parse_review(json.dumps({"verdict": "trivial", "reason": "The diagnosis is underspecified.",
                                          "next_step": "State which extraction error the independent check can detect."}))
        self.assertEqual(new["verdict"], "trivial")
        remedies = lab.proposal_gate_remedies(["gate/review: trivial."], "measurement_audit", new)
        self.assertEqual(remedies[0]["reviewer_next_step"], new["next_step"])
        self.assertEqual(remedies[0]["reviewer_reason"], new["reason"])
        self.assertIn("expected result", remedies[0]["instruction"])

    def test_rejected_diagnostic_keeps_ledger_reason_and_remedy_for_next_proposal(self):
        # Real author and critic subprocesses: the critic refuses even though the
        # purpose is a diagnostic. The harness records advice, never approval.
        profile = self.root / "problem.toml"
        profile.write_text(profile.read_text().replace('prior = "corpus"', 'prior = "none"')
                           .replace('corpus = "papers"', 'corpus = ""')
                           .replace('[profile]', '[profile]\nreview = "require"'))
        critic = '''
if prompt.startswith("You are the reader"):
    print(json.dumps({"verdict": "trivial", "reason": "The expected check is assumed by specialists.",
                      "next_step": "Identify the extraction uncertainty that could change the later inference."}))
    sys.exit(0)
'''
        script = FAKE_DSH.replace('mode = os.environ.get("FAKE_MODE", "valid")',
                                  critic + '\nmode = os.environ.get("FAKE_MODE", "valid")')
        script = script.replace('[claim]\nstatement =',
                                '[claim]\npurpose = "measurement_audit"\n'
                                f'purpose_reason = "{PURPOSE_REASON}"\n'
                                'expectation = "The expected sign is known, but a separate measurement audit '
                                'checks whether an extraction defect could reverse this inference."\nstatement =')
        agent = self.root / "agent.py"
        agent.write_text(script, encoding="utf-8")
        agent.chmod(0o755)
        env = {**os.environ, "DSH_BIN": str(agent)}
        for args in (("init", "--l0", "l0"),
                     ("propose", "--problem", "Audit the declared extraction measurement.", "--timeout", "10"),
                     ("propose", "--problem", "Use the recorded critique to design the next audit.", "--timeout", "10")):
            result = subprocess.run([sys.executable, str(LAB), "--project", str(self.root), *args],
                                    env=env, capture_output=True, text=True, timeout=20)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        events = lab.events()
        finished = [event for event in events if event["event"] == "proposal_finished"]
        self.assertEqual(len(finished), 2)
        self.assertTrue(all(event["status"] == "rejected_at_gate" for event in finished))
        self.assertFalse(any(event["event"] in ("proposal_adopted", "attempt_started") for event in events))
        remedy = finished[0]["gate_remedies"][0]
        self.assertEqual(remedy["purpose"], "measurement_audit")
        self.assertIn("does not make a necessary check trivial", remedy["instruction"])
        self.assertEqual(remedy["reviewer_verdict"], "trivial")
        self.assertIn("extraction uncertainty", remedy["reviewer_next_step"])
        self.assertNotIn("not worth a run", finished[0]["problems"][0])
        second = self.root / ".lab/proposals/p0002"
        prompt = (second / "prompt.md").read_text()
        feedback = prompt + "\n" + "\n".join(path.read_text() for path in (second / "context").glob("*.md"))
        self.assertIn("remedy (requires review; not permission to run)", feedback)
        self.assertIn("necessary check trivial", feedback)


if __name__ == "__main__":
    unittest.main()
