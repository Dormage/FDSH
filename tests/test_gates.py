"""Tests for the gates.

The point of this file is not that the gates work on the toy. It is that the
gates do not know what the toy is. Every case below is built from a profile and
a claim dict, with no file format, no discipline and no statistic baked into the
call. If these pass, a new kind of problem needs a new profile and nothing else.
"""

import importlib.util
import unittest
from pathlib import Path

LAB = Path(__file__).resolve().parent.parent / "lab"
spec = importlib.util.spec_from_loader("labmod", loader=None)
lab = importlib.util.module_from_spec(spec)
lab.__dict__["__file__"] = str(LAB)  # the spine computes ROOT from __file__
exec(compile(LAB.read_text(), str(LAB), "exec"), lab.__dict__)  # noqa: S102


def profile(checks=("metric",), comps=("null",), prior="none"):
    return {"check_kinds": list(checks), "comparisons": list(comps),
            "prior": prior, "exposure": "blind", "question": ""}


def claim(**over):
    base = {
        "statement": "Group A exceeds group B by more than the permuted-label null.",
        "falsifier": "The observed gap is below the 95th percentile of the null.",
        "check": "metric",
        "against": "null",
        "predicate": "mean of A exceeds mean of B under permutation",
        "object": "the two groups",
        "evidence": ["table.csv"],
    }
    base.update(over)
    return base


def spec_of(claim_body=None, p=0.6, prior=None, novelty=None):
    return {
        "p_confirm": p,
        "claim": claim_body if claim_body is not None else claim(),
        "prior": prior or {"nearest": [], "difference": ""},
        "novelty": novelty or {"queries": [], "sources": []},
    }


def facts(total=100, shown=0, names=("table.csv",)):
    return {n: {"bytes": 10, "shown": shown, "total": total} for n in names}


class TestLiteratureGate(unittest.TestCase):
    def setUp(self):
        lab.gate_claim.has_web = True

    def gate(self, novelty, prof=None):
        return lab.gate_claim(spec_of(novelty=novelty), facts(), prof or profile(), [])

    def test_a_claim_the_literature_already_makes_is_refused(self):
        # The point of the check is not to grade novelty; it is to stop compute
        # being spent on a sentence someone already published.
        problems, f = self.gate({"verdict": "already_tested",
                                 "queries": ["effect of x on y", "x y replication"],
                                 "sources": [{"url": "https://e.org/x",
                                              "quote": "The effect of x on y is positive."}]})
        self.assertEqual(f["novelty_status"], "already_tested")
        self.assertTrue(any("already_tested" in p for p in problems))

    def test_require_mode_refuses_a_claim_with_no_literature_check(self):
        prof = profile()
        prof["novelty"] = "require"
        problems, f = self.gate({"queries": [], "sources": []}, prof)
        self.assertEqual(f["novelty_status"], "missing")
        self.assertTrue(any("require" in p for p in problems))

    def test_a_source_without_a_quote_is_not_a_source(self):
        problems, _ = self.gate({"verdict": "related", "queries": ["a b", "c d"],
                                 "sources": [{"url": "https://e.org/x"}]})
        self.assertTrue(any("url and a quote" in p for p in problems))


class TestFormGate(unittest.TestCase):
    def setUp(self):
        lab.gate_claim.has_web = False

    def test_every_comparison_kind_is_admissible_when_the_profile_admits_it(self):
        for kind in lab.COMPARISON_KINDS:
            with self.subTest(kind=kind):
                prof = profile(comps=(kind,))
                problems, _ = lab.gate_claim(
                    spec_of(claim(against=kind)), facts(), prof, [])
                self.assertEqual(problems, [], f"{kind} was rejected")

    def test_every_check_kind_is_admissible_when_the_profile_admits_it(self):
        for kind in lab.CHECK_KINDS:
            with self.subTest(kind=kind):
                prof = profile(checks=(kind,))
                problems, _ = lab.gate_claim(
                    spec_of(claim(check=kind)), facts(), prof, [])
                self.assertEqual(problems, [], f"{kind} was rejected")

    def test_a_property_report_is_rejected_under_every_profile(self):
        # No falsifier: this is the shape of "the graph has four bridges", or
        # "the model reaches 0.9", or "the theorem holds". All the same defect.
        for kind in lab.COMPARISON_KINDS:
            with self.subTest(kind=kind):
                prof = profile(comps=(kind,))
                problems, _ = lab.gate_claim(
                    spec_of(claim(against=kind, falsifier="")), facts(), prof, [])
                self.assertTrue(any("falsifier" in p for p in problems))

    def test_check_kind_outside_the_profile_is_rejected(self):
        prof = profile(checks=("metric",))
        problems, _ = lab.gate_claim(spec_of(claim(check="formal")), facts(), prof, [])
        self.assertTrue(any("not admitted" in p for p in problems))

    def test_confidence_must_be_strict(self):
        prof = profile()
        for p, ok in ((0.5, True), (0.01, True), (0.99, True), (0, False), (1, False)):
            with self.subTest(p=p):
                problems, _ = lab.gate_claim(spec_of(p=p), facts(), prof, [])
                rejected = any("p_confirm" in x for x in problems)
                self.assertEqual(rejected, not ok)

    def test_evidence_must_exist_in_l0(self):
        prof = profile()
        problems, _ = lab.gate_claim(
            spec_of(claim(evidence=["missing.csv"])), facts(), prof, [])
        self.assertTrue(any("not a file under L0" in p for p in problems))


class TestAlreadyKnownGate(unittest.TestCase):
    def setUp(self):
        lab.gate_claim.has_web = False
        # A row counts as citable only if its quote resolves in the corpus, and
        # resolving it needs a project on disk. These are unit tests of the gate,
        # so verification is stubbed here and tested for real in test_prior.py.
        self._real_quote_state = lab.quote_state
        lab.quote_state = lambda rec: {"state": "ok", "offset": 0, "detail": "stub"}

    def tearDown(self):
        lab.quote_state = self._real_quote_state

    def test_identical_predicate_and_object_is_already_established(self):
        known = [{"id": "kc-0001", "statement": "x", "predicate": "mean of A exceeds mean of B under permutation",
                  "object": "the two groups", "regime": "", "source": {"year": "2020"}}]
        problems, facts_out = lab.gate_claim(
            spec_of(prior={"nearest": ["kc-0001"], "difference": "x" * 90}),
            facts(), profile(prior="corpus"), known)
        self.assertTrue(any("already_established" in p for p in problems))
        self.assertEqual(facts_out["prior_status"], "already_established")

    def test_a_corpus_row_without_a_quote_cannot_be_cited(self):
        """With prior = corpus, a row whose quote cannot be checked is not prior art.

        No stub here: this is the real check, and it fails closed."""
        known = [{"id": "kc-0001", "statement": "s", "predicate": "p", "object": "o"}]
        real, lab.quote_state = lab.quote_state, self._real_quote_state
        try:
            problems, facts_out = lab.gate_claim(
                spec_of(prior={"nearest": ["kc-0001"], "difference": "y" * 90}),
                facts(), profile(prior="corpus"), known)
        finally:
            lab.quote_state = real
        self.assertEqual(facts_out["prior_status"], "stale")
        self.assertTrue(any("does not resolve" in p for p in problems))

    def test_prior_is_not_required_when_the_project_declares_none(self):
        problems, facts_out = lab.gate_claim(spec_of(), facts(), profile(prior="none"), [])
        self.assertEqual(problems, [])
        self.assertEqual(facts_out["prior_status"], "no_prior_source")

    def test_prior_is_required_when_a_corpus_exists(self):
        known = [{"id": "kc-0001", "statement": "s", "predicate": "p", "object": "o",
                  "regime": "", "source": {"year": "2020"}}]
        problems, _ = lab.gate_claim(spec_of(), facts(), profile(prior="corpus"), known)
        self.assertTrue(any("nearest" in p for p in problems))

    def test_unknown_prior_id_is_rejected(self):
        known = [{"id": "kc-0001", "statement": "s", "predicate": "p", "object": "o",
                  "regime": "", "source": {"year": "2020"}}]
        problems, _ = lab.gate_claim(
            spec_of(prior={"nearest": ["kc-9999"], "difference": "y" * 90}),
            facts(), profile(prior="corpus"), known)
        self.assertTrue(any("unknown prior ids" in p for p in problems))


class TestEvidenceMode(unittest.TestCase):
    def setUp(self):
        lab.gate_claim.has_web = False

    def test_blind_input_is_not_confirmation(self):
        _, f = lab.gate_claim(spec_of(), facts(total=100, shown=0), profile(), [])
        self.assertEqual(f["mode"], "blind")
        self.assertFalse(f["confirmatory"])

    def test_partial_view_is_sampled_and_not_confirmatory(self):
        _, f = lab.gate_claim(spec_of(), facts(total=100, shown=5), profile(), [])
        self.assertEqual(f["mode"], "sampled")
        self.assertFalse(f["confirmatory"])

    def test_most_of_the_input_visible_is_sighted_and_not_confirmatory(self):
        _, f = lab.gate_claim(spec_of(), facts(total=14, shown=12), profile(), [])
        self.assertEqual(f["mode"], "sighted")
        self.assertEqual(f["inspection_risk"], "high")
        self.assertFalse(f["confirmatory"])

    def test_a_claim_with_no_data_evidence_is_blind(self):
        # A proof or a construction has no rows to show. It must not be forced
        # into a data-shaped mode.
        _, f = lab.gate_claim(spec_of(claim(evidence=[])), facts(), profile(), [])
        self.assertEqual(f["mode"], "blind")
        self.assertFalse(f["confirmatory"])

    def test_the_mode_does_not_depend_on_the_file_type(self):
        for name in ("table.csv", "corpus.md", "tensor.h5", "notes"):
            with self.subTest(name=name):
                _, f = lab.gate_claim(spec_of(claim(evidence=[name])),
                                      facts(total=10, shown=0, names=(name,)), profile(), [])
                self.assertEqual(f["mode"], "blind")


class TestNovelty(unittest.TestCase):
    def test_required_queries_without_a_search_tool_are_unsupported(self):
        lab.gate_claim.has_web = False
        prof = {**profile(), "novelty": "require"}
        problems, f = lab.gate_claim(
            spec_of(novelty={"queries": ["some query"]}), facts(), prof, [])
        self.assertEqual(f["novelty_status"], "unsupported")
        self.assertTrue(any("gate/novelty" in p for p in problems))

    def test_record_mode_keeps_offline_queries_unverified_without_claiming_a_search(self):
        lab.gate_claim.has_web = False
        queries = ["an unexecuted query", "another unexecuted query"]
        problems, facts_out = lab.gate_claim(
            spec_of(novelty={"verdict": "no_match", "queries": queries}), facts(), profile(), [])
        self.assertEqual(problems, [])
        self.assertEqual(facts_out["novelty_status"], "unverified_offline_report")
        self.assertEqual(facts_out["novelty_scope"], "unverified_offline_report")
        self.assertEqual(facts_out["novelty_queries"], 0)
        self.assertEqual(facts_out["novelty_unverified_queries"], queries)
        self.assertIsNone(facts_out["novelty_verdict"])
        self.assertEqual(facts_out["novelty_reported_verdict"], "no_match")
        self.assertIn("unverified", facts_out["novelty_warning"])

    def test_record_mode_does_not_relax_known_claim_or_malformed_source_gates(self):
        lab.gate_claim.has_web = False
        for payload, expected in (
            ({"verdict": "already_tested", "queries": ["not executed"]}, "already_tested"),
            ({"verdict": "related", "queries": ["not executed"],
              "sources": [{"url": "https://example.org"}]}, "url and a quote"),
        ):
            with self.subTest(payload=payload):
                problems, _ = lab.gate_claim(spec_of(novelty=payload), facts(), profile(), [])
                self.assertTrue(any(expected in problem for problem in problems))

    def test_recorded_searches_are_reported_not_scored(self):
        lab.gate_claim.has_web = True
        problems, f = lab.gate_claim(
            spec_of(novelty={"queries": ["some query"]}), facts(), profile(), [])
        self.assertEqual(f["novelty_status"], "recorded")
        self.assertEqual(problems, [])

    def test_no_search_is_recorded_as_none_not_as_novel(self):
        lab.gate_claim.has_web = True
        _, f = lab.gate_claim(spec_of(), facts(), profile(), [])
        self.assertEqual(f["novelty_status"], "none")


class TestSpineIsContentBlind(unittest.TestCase):
    def test_gate_source_mentions_no_discipline(self):
        """A guard, not a proof: the gate must not branch on content."""
        src = LAB.read_text()
        start = src.index("def gate_claim")
        end = src.index("gate_claim.has_web")
        body = src[start:end].lower()
        for word in ("graph", "csv", "citation", "paper", "node", "edge", "mentor",
                     "mycel", "fungi", "coauthor"):
            with self.subTest(word=word):
                self.assertNotIn(word, body)


if __name__ == "__main__":
    unittest.main(verbosity=2)
