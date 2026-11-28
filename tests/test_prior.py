"""Tests for the prior-art arm.

Two things are being tested. First, that a quote is a fact about a file: it is
cut out of the corpus, it is checked again before it is stored and again before
it is cited, and a row whose quote has gone cannot be used as prior art. Second,
that the arm does not know what the corpus is about: the same code should work
for papers, standards, patents or a pile of notes, because it only ever asks
whether a string occurs in one paragraph of one file.
"""

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

LAB = Path(__file__).resolve().parent.parent / "lab"
_spec = importlib.util.spec_from_loader("labmod", loader=None)
lab = importlib.util.module_from_spec(_spec)
lab.__dict__["__file__"] = str(LAB)
exec(compile(LAB.read_text(), str(LAB), "exec"), lab.__dict__)  # noqa: S102

PARAGRAPH = ("We find that papers whose authors hold higher degree centrality receive more "
             "citations per paper than papers whose authors hold lower degree centrality, "
             "across the four fields we examine.")

PAPER = f"""# Network effects on something

A Author, B Author (2019). Journal of Examples. doi:10.0/example. Licence CC BY 4.0.

## Abstract

Coauthorship networks have been studied for a long time and the question of
impact remains contested.

## Results

{PARAGRAPH} The effect is small but consistent.

## Conclusions

Centrality is not a substitute for productivity, and we make no claim that it is.
"""


def make_project(tmp, prior="corpus", corpus="papers", holdout=0.25, salt=""):
    root = Path(tmp)
    (root / "l0" / "papers").mkdir(parents=True, exist_ok=True)
    (root / "l0" / "papers" / "paper.txt").write_text(PAPER)
    rows = [f"{i},{(i * 37) % 101}" for i in range(120)]
    (root / "l0" / "t.csv").write_text("n,v\n" + "\n".join(rows) + "\n")
    (root / "problem.toml").write_text(textwrap.dedent(f"""
        [problem]
        question = "does v grow with n"

        [profile]
        check_kinds = ["metric", "statistical"]
        comparisons = ["null"]
        prior = "{prior}"
        corpus = "{corpus}"
        exposure = "blind"

        [split]
        holdout = {holdout}
        mode = "content"
        salt = "{salt}"
    """))
    lab.configure_project(root)
    return root


def row(quote=PARAGRAPH, offset=None, file="papers/paper.txt", **over):
    rec = {"id": "kc-0001",
           "statement": "Degree centrality of an author is associated with higher citations.",
           "predicate": "degree centrality and citation count co-vary",
           "object": "coauthorship networks",
           "regime": "four fields",
           "quote": quote, "file": file,
           "source": {"title": "Network effects on something", "year": "2019"}}
    if offset is not None:
        rec["offset"] = offset
    rec.update(over)
    return rec


def spec_of(nearest=("kc-0001",), difference=None, statement=None, predicate=None,
            object=None, evidence=("t.csv",), p=0.6):
    return {
        "p_confirm": p,
        "claim": {
            "statement": statement or "Above-median degree authors receive more citations "
                                      "than the label-permutation null produces.",
            "falsifier": "The observed citation gap sits inside the permutation distribution.",
            "check": "metric", "against": "null", "scope": "rows",
            "predicate": predicate or "degree and citations co-vary beyond a label permutation",
            "object": object or "the network table",
            "evidence": list(evidence),
        },
        "prior": {"nearest": list(nearest),
                  "difference": difference if difference is not None else "x" * 90},
        "novelty": {"queries": [], "sources": []},
    }


def facts(names=("t.csv",), corpus=("papers/paper.txt",)):
    out = {name: {"bytes": 10, "shown": 0, "total": 120} for name in names}
    for name in corpus:
        out[name] = {"bytes": 10, "shown": 0, "total": 0, "kind": "corpus", "corpus": True}
    return out


class TestFindQuote(unittest.TestCase):
    def test_a_sentence_is_located_and_cut_out_of_the_file(self):
        found = lab.find_quote(PAPER, PARAGRAPH)
        self.assertIsNotNone(found)
        self.assertEqual(found["text"], PARAGRAPH)
        self.assertEqual(PAPER[found["offset"]:found["offset"] + len(PARAGRAPH)], PARAGRAPH)

    def test_whitespace_differences_do_not_change_what_gets_stored(self):
        found = lab.find_quote(PAPER, PARAGRAPH.replace(" ", "  "))
        self.assertEqual(found["text"], PARAGRAPH)

    def test_a_paraphrase_is_not_a_quote(self):
        self.assertIsNone(lab.find_quote(
            PAPER, "Papers by more central authors are cited more often than others."))

    def test_a_splice_of_two_paragraphs_is_refused(self):
        splice = ("Coauthorship networks have been studied for a long time and the question "
                  "of impact remains contested. " + PARAGRAPH.split(", across")[0])
        self.assertIsNone(lab.find_quote(PAPER, splice))

    def test_a_quote_with_an_ellipsis_is_not_found(self):
        mangled = "We find that papers whose authors hold higher degree centrality ... " \
                  "across the four fields we examine."
        self.assertIsNone(lab.find_quote(PAPER, mangled))


class TestQuoteState(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.root = make_project(self.tmp)

    def tearDown(self):
        lab.configure_project(LAB.parent)

    def test_a_stored_quote_resolves(self):
        self.assertEqual(lab.quote_state(row())["state"], "ok")

    def test_an_offset_that_does_not_match_is_reported_as_moved_not_broken(self):
        state = lab.quote_state(row(offset=7))
        self.assertEqual(state["state"], "moved")
        self.assertIsNotNone(state["offset"])

    def test_a_quote_that_is_not_in_the_file_is_missing(self):
        self.assertEqual(lab.quote_state(row(quote="A sentence this paper never wrote, "
                                                  "not even approximately."))["state"],
                         "missing")

    def test_a_file_that_is_not_in_l0_is_nofile(self):
        self.assertEqual(lab.quote_state(row(file="papers/other.txt"))["state"], "nofile")

    def test_a_row_with_no_quote_is_unquoted(self):
        self.assertEqual(lab.quote_state(row(quote=""))["state"], "unquoted")

    def test_a_quote_without_a_file_is_unfiled(self):
        self.assertEqual(lab.quote_state(row(file=""))["state"], "unfiled")

    def test_a_corpus_project_may_only_cite_rows_that_resolve(self):
        profile = {"prior": "corpus", "corpus": "papers"}
        self.assertTrue(lab.citable(row(), profile))
        self.assertFalse(lab.citable(row(quote=""), profile))
        self.assertFalse(lab.citable(row(file=""), profile))

    def test_a_manual_project_may_cite_a_source_it_cannot_point_at(self):
        # A book, a lecture, a private conversation: the quote is a courtesy, and
        # the row says so rather than pretending to be verified.
        profile = {"prior": "manual", "corpus": ""}
        self.assertTrue(lab.citable(row(quote=""), profile))
        self.assertTrue(lab.citable(row(file=""), profile))


class TestAcceptExtracted(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        make_project(self.tmp)

    def tearDown(self):
        lab.configure_project(LAB.parent)

    def item(self, **over):
        base = {"statement": "Higher degree centrality is associated with more citations "
                             "per paper in the fields studied.",
                "predicate": "degree centrality and citation count co-vary",
                "object": "coauthorship networks",
                "regime": "four fields", "quote": PARAGRAPH}
        base.update(over)
        return base

    def test_a_verbatim_quote_is_kept_and_the_span_comes_from_the_file(self):
        rec, why = lab.accept_extracted(self.item(quote=PARAGRAPH.replace(" ", "   ")),
                                        PAPER, "papers/paper.txt", "sha", set(), {}, {})
        self.assertEqual(why, "ok")
        self.assertEqual(rec["quote"], PARAGRAPH)
        self.assertEqual(rec["offset"], lab.find_quote(PAPER, PARAGRAPH)["offset"])
        self.assertEqual(rec["file"], "papers/paper.txt")

    def test_an_invented_quote_is_dropped(self):
        _, why = lab.accept_extracted(
            self.item(quote="Centrality is the single strongest predictor of citations, "
                            "according to every study we reviewed."),
            PAPER, "papers/paper.txt", "sha", set(), {}, {})
        self.assertEqual(why, "quote_not_in_paper")

    def test_a_short_quote_is_dropped(self):
        _, why = lab.accept_extracted(self.item(quote="The effect is small but consistent."),
                                      PAPER, "papers/paper.txt", "sha", set(), {}, {})
        self.assertEqual(why, "quote_too_short")

    def test_a_statement_that_only_restates_its_quote_is_dropped(self):
        # Every content word is already in the quote, so the row adds nothing.
        _, why = lab.accept_extracted(
            self.item(statement="Authors with higher degree centrality receive more "
                                "citations per paper."),
            PAPER, "papers/paper.txt", "sha", set(), {}, {})
        self.assertEqual(why, "statement_restates_quote")

    def test_the_same_predicate_and_object_is_not_stored_twice(self):
        taken = {lab.claim_key("degree centrality and citation count co-vary",
                               "coauthorship networks")}
        _, why = lab.accept_extracted(self.item(), PAPER, "papers/paper.txt", "sha",
                                      taken, {}, {})
        self.assertEqual(why, "duplicate_predicate_object")


class TestPriorGate(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.root = make_project(self.tmp)
        lab.gate_claim.has_web = False
        self.profile = lab.problem_profile()

    def tearDown(self):
        lab.configure_project(LAB.parent)

    def test_a_declared_corpus_with_an_empty_table_rejects_everything(self):
        problems, f = lab.gate_claim(spec_of(), facts(), self.profile, [])
        self.assertEqual(f["prior_status"], "empty_table")
        self.assertTrue(any("table is empty" in p for p in problems))

    def test_citing_the_corpus_as_evidence_is_rejected(self):
        problems, _ = lab.gate_claim(spec_of(evidence=("papers/paper.txt",)), facts(),
                                     self.profile, [row()])
        self.assertTrue(any("prior-art corpus, not data" in p for p in problems))

    def test_citing_a_row_that_was_not_shown_is_rejected(self):
        problems, f = lab.gate_claim(spec_of(nearest=("kc-0009",)), facts(),
                                     self.profile, [row()])
        self.assertEqual(f["prior_status"], "unknown")
        self.assertTrue(any("unknown prior ids" in p for p in problems))

    def test_citing_a_row_whose_quote_vanished_is_rejected(self):
        stale = row(quote="A sentence this paper never wrote, not even approximately.")
        problems, f = lab.gate_claim(spec_of(), facts(), self.profile, [stale])
        self.assertEqual(f["prior_status"], "stale")
        self.assertTrue(any("does not resolve" in p for p in problems))

    def test_a_claim_that_only_resays_the_cited_quote_is_a_restatement(self):
        problems, f = lab.gate_claim(
            spec_of(statement="Papers whose authors hold higher degree centrality receive "
                              "more citations per paper across the four fields examined."),
            facts(), self.profile, [row()])
        self.assertEqual(f["prior_status"], "restatement")
        self.assertTrue(any("restatement" in p for p in problems))

    def test_an_argument_with_a_real_gap_is_accepted_and_scored(self):
        problems, f = lab.gate_claim(
            spec_of(statement="A one-sided label permutation of degree within paper size "
                              "strata leaves the citation gap that centrality predicts.",
                    predicate="degree and citations co-vary beyond a label permutation",
                    object="the network table"),
            facts(), self.profile, [row()])
        self.assertEqual(f["prior_status"], "argued")
        self.assertEqual(problems, [])
        self.assertEqual(f["prior_cited"], ["kc-0001"])
        self.assertEqual(f["prior_rank"], 1)
        self.assertIsNotNone(f["prior_echo"])

    def test_the_nearest_row_is_reported_not_enforced(self):
        other = row()
        other = {**other, "id": "kc-0002",
                 "statement": "Small-world structure has no measurable relation to "
                              "research activity in this corpus.",
                 "predicate": "small-world structure and activity co-vary",
                 "object": "research activity"}
        _, f = lab.gate_claim(spec_of(nearest=("kc-0002",)), facts(), self.profile,
                              [row(), other])
        self.assertEqual(f["prior_top"], "kc-0001")
        self.assertEqual(f["prior_rank"], 2)


class TestCorpusIsNotData(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.root = make_project(self.tmp)
        lab.configure_project(self.root)

    def tearDown(self):
        lab.configure_project(LAB.parent)

    def test_a_prefix_twin_is_not_the_corpus(self):
        profile = {"corpus": "papers"}
        self.assertTrue(lab.is_corpus("papers/paper.txt", profile))
        self.assertTrue(lab.is_corpus("papers", profile))
        self.assertFalse(lab.is_corpus("papers2/paper.txt", profile))

    def test_the_corpus_is_never_rendered_at_any_exposure(self):
        (self.root / "l0" / "t.csv").write_text(
            "n,v\n" + "\n".join(f"{i},{i}" for i in range(60)) + "\n")
        self.root.joinpath(".lab").mkdir(exist_ok=True)
        for exposure in ("blind", "sampled", "full"):
            with self.subTest(exposure=exposure):
                (self.root / "problem.toml").write_text(
                    (self.root / "problem.toml").read_text().replace(
                        'exposure = "blind"', f'exposure = "{exposure}"'))
                profile = lab.problem_profile()
                lock = {"l0": "l0", "files": {rel: lab.sha256_file(self.root / "l0" / rel)
                                              for rel in lab.hash_tree(self.root / "l0")}}
                text, facts_out = lab.disclose(lock, exposure, 5, profile["split"], profile)
                self.assertNotIn(PARAGRAPH[:60], text)
                self.assertTrue(facts_out["papers/paper.txt"]["corpus"])
                self.assertEqual(facts_out["papers/paper.txt"]["total"], 0)

    def test_the_split_does_not_partition_the_corpus(self):
        profile = lab.problem_profile()
        lock = {"l0": "l0", "files": {rel: lab.sha256_file(self.root / "l0" / rel)
                                      for rel in lab.hash_tree(self.root / "l0")}}
        tmp = tempfile.mkdtemp()
        manifest = lab.materialize_split(lock, profile["split"], Path(tmp) / "v",
                                         Path(tmp) / "h", need_rows=True, profile=profile)
        self.assertEqual(manifest["corpus"], ["papers/paper.txt"])
        self.assertNotIn("papers/paper.txt", manifest["files"])
        self.assertFalse((Path(tmp) / "v" / "papers" / "paper.txt").exists())
        self.assertIn("t.csv", manifest["files"])


class TestProfileValidation(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.root = make_project(self.tmp)

    def tearDown(self):
        lab.configure_project(LAB.parent)

    def test_prior_corpus_without_a_corpus_folder_is_refused(self):
        text = (self.root / "problem.toml").read_text().replace('corpus = "papers"', "")
        (self.root / "problem.toml").write_text(text)
        with self.assertRaises(SystemExit):
            lab.problem_profile()

    def test_a_corpus_that_is_never_joined_is_refused(self):
        text = (self.root / "problem.toml").read_text().replace('prior = "corpus"',
                                                                'prior = "none"')
        (self.root / "problem.toml").write_text(text)
        with self.assertRaises(SystemExit):
            lab.problem_profile()


# --------------------------------------------------------------- end to end

FAKE_DSH = (Path(__file__).with_name("fake_dsh.py")).read_text()


class TestEndToEnd(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.root = make_project(self.tmp)
        self.bin = self.root / "fake_dsh.py"
        self.bin.write_text(FAKE_DSH)
        self.bin.chmod(0o755)
        self.run_lab("init", "--l0", "l0")

    def tearDown(self):
        lab.configure_project(LAB.parent)

    def run_lab(self, *args, ok=True, env=None):
        e = dict(os.environ)
        e["DSH_BIN"] = str(self.bin)
        e.update(env or {})
        proc = subprocess.run([sys.executable, str(LAB), "--project", str(self.root), *args],
                              capture_output=True, text=True, cwd=str(self.root), env=e)
        lab.configure_project(self.root)
        if ok and proc.returncode != 0:
            self.fail(f"lab {' '.join(args)} failed:\n{proc.stdout}\n{proc.stderr}")
        return proc

    def add_claim(self, quote=PARAGRAPH, **over):
        payload = [{"statement": "Degree centrality of an author is associated with higher "
                                 "citations per paper.",
                    "predicate": "degree centrality and citation count co-vary",
                    "object": "coauthorship networks",
                    "regime": "four fields",
                    "quote": quote,
                    "file": "papers/paper.txt",
                    "source": {"title": "Network effects on something", "year": "2019"}}]
        for key, value in over.items():
            payload[0][key] = value
        path = self.root / "claim.json"
        path.write_text(json.dumps(payload))
        return self.run_lab("claims", "add", "--file", str(path), ok=False)

    def test_a_quote_is_stored_with_its_span_and_verifies(self):
        proc = self.add_claim()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        rec = lab.known_claims()[0]
        self.assertEqual(rec["quote"], PARAGRAPH)
        self.assertIsInstance(rec["offset"], int)
        self.assertIn("ok", self.run_lab("claims", "verify").stdout)

    def test_a_quote_that_is_not_in_the_corpus_is_refused_at_the_door(self):
        proc = self.add_claim(quote="A sentence this paper never wrote, not even close.")
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("quote not found", proc.stderr)
        self.assertEqual(lab.known_claims(), [])

    def test_a_row_whose_quote_moved_is_reported_and_cannot_be_cited(self):
        self.add_claim()
        path = self.root / ".lab" / "known_claims.jsonl"
        rec = json.loads(path.read_text().splitlines()[0])
        rec["quote"] = "A sentence this paper never wrote, not even close to one."
        path.write_text(json.dumps(rec) + "\n")
        proc = self.run_lab("claims", "verify", ok=False)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("missing", proc.stdout)

    def test_a_proposal_that_cites_a_shown_row_is_admitted(self):
        self.add_claim()
        out = self.run_lab("propose", "--problem", "does degree predict citations",
                           "--exposure", "blind").stdout
        self.assertIn("status: valid", out)
        self.assertIn("prior: argued", out)

    def test_a_proposal_that_cites_nothing_is_rejected_at_the_gate(self):
        self.add_claim()
        out = self.run_lab("propose", "--problem", "q", "--exposure", "blind",
                           env={"FAKE_MODE": "none"}).stdout
        self.assertIn("status: rejected_at_gate", out)
        self.assertIn("nearest", out)

    def test_a_proposal_that_invents_a_row_is_rejected_at_the_gate(self):
        self.add_claim()
        out = self.run_lab("propose", "--problem", "q", "--exposure", "blind",
                           env={"FAKE_MODE": "unknown"}).stdout
        self.assertIn("unknown prior ids", out)

    def test_the_run_records_the_quote_it_was_judged_against(self):
        self.add_claim()
        self.run_lab("propose", "--problem", "q", "--exposure", "blind")
        pid = sorted(lab.proposals())[0]
        self.run_lab("adopt", pid, "--name", "e001_degree")
        self.run_lab("run", "experiments/e001_degree")
        prior = lab.index()["exp-0001"]["finished"]["claim"]["prior"]
        self.assertEqual(prior["status"], "argued")
        self.assertEqual([q["id"] for q in prior["quotes"]], ["kc-0001"])
        self.assertEqual(prior["quotes"][0]["quote"], PARAGRAPH)
        self.assertEqual(prior["quotes"][0]["state"], "ok")
        self.assertEqual(prior["unresolved"], [])
        self.run_lab("report")
        report = (self.root / "reports" / "report.md").read_text()
        self.assertIn("## Prior art", report)
        self.assertIn(PARAGRAPH[:60], report)


if __name__ == "__main__":
    unittest.main(verbosity=2)


class TestProposerView(unittest.TestCase):
    """What the proposer is given, as opposed to what the prompt prints.

    The prompt used to name the L0 folder, and an agent with a shell read it: the
    run that followed described the whole file while the record said five rows.
    These tests pin the folder down, because the folder is the boundary and the
    sentence in the prompt is not.
    """

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.root = make_project(str(self.tmp))
        subprocess.run([sys.executable, str(LAB), "--project", str(self.root),
                        "init", "--l0", "l0"], capture_output=True, text=True,
                       cwd=str(self.root), check=True)
        lab.configure_project(self.root)
        self.lock, _ = lab.verify_l0()
        self.profile = lab.problem_profile()

    def tearDown(self):
        lab.configure_project(LAB.parent)

    def view(self, exposure, sample_rows, limit):
        path = self.tmp / f"view-{exposure}-{sample_rows}"
        man = lab.materialize_split(self.lock, self.profile["split"], path,
                                    need_rows=True, profile=self.profile, limit=limit)
        text, facts = lab.disclose(self.lock, exposure, sample_rows,
                                   self.profile["split"], self.profile, path)
        return path, man, text, facts

    def test_a_sampled_view_holds_the_sample_and_no_more(self):
        path, man, _, _ = self.view("sampled", 5, 5)
        lines = (path / "t.csv").read_text().splitlines()
        self.assertEqual(lines[0], "n,v")
        self.assertEqual(len(lines) - 1, 5)
        self.assertEqual(man["files"]["t.csv"]["written"], 5)

    def test_the_held_out_rows_are_not_in_the_view(self):
        path, man, _, _ = self.view("full", 5, None)
        visible = man["files"]["t.csv"]["visible"]
        self.assertEqual(len((path / "t.csv").read_text().splitlines()) - 1, visible)
        held = {body for body in path.joinpath("t.csv").read_text().splitlines()[1:]}
        everything = set((self.root / "l0" / "t.csv").read_text().splitlines()[1:])
        self.assertLess(len(held), len(everything))

    def test_reachable_rows_not_rendered_rows_decide_coverage(self):
        _, _, _, sampled = self.view("sampled", 5, 5)
        _, _, _, full = self.view("full", 5, None)
        self.assertLess(lab.coverage_of(sampled, ["t.csv"]), 0.1)
        self.assertGreater(lab.coverage_of(full, ["t.csv"]), 0.5)

    def test_the_folder_forces_the_sighted_label_whatever_the_sentence_says(self):
        # A folder with three quarters of the file in it is not a blind run, even
        # if the prompt prints five rows.
        _, _, _, facts = self.view("full", 5, None)
        self.assertGreaterEqual(facts["t.csv"]["reachable"], 0.7 * facts["t.csv"]["total"])

    def test_blind_hands_over_nothing_to_read(self):
        text, facts = lab.disclose(self.lock, "blind", 5, self.profile["split"],
                                   self.profile, None)
        self.assertEqual(facts["t.csv"]["reachable"], 0)
        self.assertEqual(lab.coverage_of(facts, ["t.csv"]), 0.0)
        self.assertIn("No data folder is provided", text)
        self.assertNotIn(str(self.root), text)

    def test_the_corpus_is_not_in_the_view_either(self):
        path, man, text, _ = self.view("full", 5, None)
        self.assertFalse((path / "papers" / "paper.txt").exists())
        self.assertIn("papers/paper.txt", man["corpus"])
        self.assertNotIn("the effect is real", text)


class TestProposerRunsOutsideTheProject(TestEndToEnd):
    """The end-to-end check: cwd, the folder, and the absence of a project path."""

    def test_the_agent_cannot_walk_to_the_project_from_its_cwd(self):
        log = Path(tempfile.mkdtemp()) / "cwd.txt"
        self.run_lab("propose", "--problem", "does v grow with n",
                     "--exposure", "sampled", "--sample-rows", "5",
                     env={"FAKE_CWD_LOG": str(log)})
        cwd, has_view, rows = log.read_text().splitlines()[:3]
        cwd_path = Path(cwd).resolve()
        self.assertNotEqual(cwd_path, self.root.resolve())
        self.assertFalse(str(cwd_path).startswith(str(self.root.resolve())))
        self.assertEqual(has_view, "yes")
        self.assertLess(int(rows), 120)

    def test_the_prompt_names_no_directory_in_the_project(self):
        self.run_lab("propose", "--problem", "does v grow with n")
        prompt = (self.root / ".lab" / "proposals" / "p0001" / "prompt.md").read_text()
        self.assertNotIn(str(self.root), prompt)
        self.assertNotIn("view/t.csv", prompt)

    def test_the_view_manifest_is_kept_with_the_proposal(self):
        self.run_lab("propose", "--problem", "does v grow with n",
                     "--exposure", "sampled", "--sample-rows", "5")
        man = json.loads((self.root / ".lab" / "proposals" / "p0001" / "view.json").read_text())
        self.assertTrue(man["active"])
        self.assertIn("t.csv", man["files"])


class TestTheLoop(unittest.TestCase):
    """The loop is the part that has to stop, and stop for a stated reason.

    A harness that keeps proposing is trivial; a harness that can tell you why it
    stopped is the one that can be left running.
    """

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.root = make_project(self.tmp)
        self.bin = self.root / "fake_dsh.py"
        self.bin.write_text(FAKE_DSH)
        self.bin.chmod(0o755)
        self.run_lab("init", "--l0", "l0")
        # The problem declares a corpus, so a proposal with an empty table would be
        # rejected for the wrong reason. One real row, then the loop has something
        # to join against.
        payload = [{"statement": "Degree centrality of an author is associated with "
                                 "higher citations per paper.",
                    "predicate": "degree centrality and citation count co-vary",
                    "object": "coauthorship networks",
                    "regime": "four fields",
                    "quote": PARAGRAPH,
                    "file": "papers/paper.txt",
                    "source": {"title": "Network effects on something", "year": "2019"}}]
        path = self.root / "prior.json"
        path.write_text(json.dumps(payload))
        self.run_lab("claims", "add", "--file", str(path))

    def tearDown(self):
        lab.configure_project(LAB.parent)

    def run_lab(self, *args, ok=True, env=None):
        e = dict(os.environ)
        e["DSH_BIN"] = str(self.bin)
        e.update(env or {})
        proc = subprocess.run([sys.executable, str(LAB), "--project", str(self.root), *args],
                              capture_output=True, text=True, cwd=str(self.root), env=e)
        lab.configure_project(self.root)
        if ok and proc.returncode != 0:
            self.fail(f"lab {' '.join(args)} failed:\n{proc.stdout}\n{proc.stderr}")
        return proc

    def events(self, kind):
        return [ev for ev in lab.events() if ev["event"] == kind]

    def test_a_rejected_proposal_does_not_end_the_loop_on_the_first_round(self):
        proc = self.run_lab("loop", "--problem", "does v grow with n", "--rounds", "2",
                            "--max-rejects", "3", env={"FAKE_MODE": "none"})
        self.assertEqual(len(self.events("loop_finished")), 1)
        stop = self.events("loop_finished")[0]["stop"]
        self.assertIn("round limit", stop)
        self.assertEqual(self.events("loop_finished")[0]["valid"], 0)

    def test_two_rejections_in_a_row_end_the_loop_before_the_budget(self):
        self.run_lab("loop", "--problem", "does v grow with n", "--rounds", "5",
                     "--max-rejects", "2", env={"FAKE_MODE": "none"})
        ev = self.events("loop_finished")[0]
        self.assertEqual(ev["rounds"], 2)
        self.assertIn("failed the gate", ev["stop"])
        self.assertEqual(ev["rejected"], 2)

    def test_an_abstention_stops_the_loop_and_is_recorded_as_such(self):
        self.run_lab("loop", "--problem", "does v grow with n", "--rounds", "5",
                     env={"FAKE_MODE": "abstain"})
        ev = self.events("loop_finished")[0]
        self.assertEqual(ev["rounds"], 1)
        self.assertIn("abstained", ev["stop"])
        statuses = [p["status"] for p in lab.proposals().values()
                    for p in [p.get("finished", {})]]
        self.assertEqual(statuses, ["abstained"])

    def test_a_claim_that_was_already_run_is_refused_as_already_attempted(self):
        # Round one passes the gate and runs; round two offers the same predicate
        # and object, which is the same experiment with different prose.
        self.run_lab("loop", "--problem", "does v grow with n", "--rounds", "1")
        self.assertEqual(len(lab.index()), 1)
        second = self.run_lab("propose", "--problem", "does v grow with n")
        self.assertIn("rejected_at_gate", second.stdout)
        self.assertIn("already_attempted", second.stdout)

    def test_the_tried_list_reaches_the_prompt(self):
        self.run_lab("loop", "--problem", "does v grow with n", "--rounds", "1")
        self.run_lab("propose", "--problem", "does v grow with n", ok=False)
        prompt = (self.root / ".lab" / "proposals" / "p0002" / "prompt.md").read_text()
        self.assertIn("Rows above the median degree", prompt)
        self.assertIn("abstain = true", prompt)

    def test_a_valid_round_is_adopted_run_and_counted(self):
        self.run_lab("loop", "--problem", "does v grow with n", "--rounds", "1")
        ev = self.events("loop_finished")[0]
        self.assertEqual(ev["valid"], 1)
        self.assertEqual(len(list((self.root / "experiments").iterdir())), 1)
        self.assertEqual(len(lab.index()), 1)
