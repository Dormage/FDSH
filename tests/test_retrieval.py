"""Tests for the retriever that orders the prior-art table.

The table used to be shown as its first forty rows, in the order someone typed
them, and the gate only knew those forty. Two things follow from that and both are
wrong: citability becomes a function of ingestion order, and a row that exists but
was never displayed is refused as if it did not exist.

The retriever is lexical, and the tests are written against that rather than in
spite of it: a row that shares the query's words ranks high, a row that says the
same thing in other words does not, and the prompt says so before it says anything
about the table. What the tests insist on is that the *gate* sees every row, because
a display decision must not change which claims the harness can read.
"""

import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_prior import FAKE_DSH, lab, make_project

LAB = Path(__file__).resolve().parent.parent / "lab"

TOPICS = [
    ("degree centrality raises the citation count of a paper", "degree centrality citation count"),
    ("betweenness centrality lowers the citation count of a paper", "betweenness citation count"),
    ("clustering coefficient predicts the citation count", "clustering coefficient citation"),
    ("protein folding requires a hydrophobic core", "protein folding hydrophobic core"),
    ("sea surface temperature predicts tropical rainfall", "sea surface temperature rainfall"),
]


def corpus_line(topic: int, i: int) -> str:
    """A sentence with a stable shape and an id in it, so rows are distinguishable."""
    claim = TOPICS[topic][0]
    return (f"Study {i} finds that {claim}, measured on cohort tok{i:03d} "
            f"with a sample of {1000 + i} units and a stated uncertainty of 0.0{i % 9 + 1}.")


class TestRetrieval(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.root = make_project(self.tmp, prior="corpus")
        self.papers = self.root / "l0" / "papers"
        # A corpus big enough that the table cannot be shown whole.
        self.n = 45
        lines = [corpus_line(i % len(TOPICS), i) for i in range(self.n)]
        (self.papers / "big.txt").write_text("# A corpus of sentences\n\n" + "\n\n".join(lines) + "\n")
        self.rows = []
        for i, line in enumerate(lines):
            topic = i % len(TOPICS)
            self.rows.append({
                "statement": TOPICS[topic][0].capitalize() + f" (study {i}).",
                "predicate": TOPICS[topic][1] + f" tok{i:03d}",
                "object": f"cohort tok{i:03d}",
                "regime": "",
                "quote": line,
                "file": "papers/big.txt",
                "source": {"title": f"Study {i}", "year": str(2000 + i)},
            })
        self.bin = self.root / "fake_dsh.py"
        self.bin.write_text(FAKE_DSH)
        self.bin.chmod(0o755)
        payload = self.root / "rows.json"
        payload.write_text(json.dumps(self.rows))
        self.run_lab("init", "--l0", "l0")
        self.run_lab("claims", "add", "--file", str(payload))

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

    # ---- ranking

    def test_rank_rows_puts_the_matching_row_first(self):
        rows = lab.known_claims()
        ranked = lab.rank_rows(rows, "does degree centrality raise citations")
        self.assertIn("degree", ranked[0]["statement"].lower())
        self.assertEqual(ranked[0]["statement"], rows[0]["statement"])

    def test_a_rare_word_outweighs_a_common_one(self):
        rows = lab.known_claims()
        # "tok007" occurs in exactly one quote; every row contains "citation" once
        # or more, so the rare word has to decide the order.
        ranked = lab.rank_rows(rows, "tok007")
        self.assertIn("tok007", ranked[0]["quote"])

    def test_the_order_is_stable_for_an_empty_query(self):
        rows = lab.known_claims()
        self.assertEqual([r["id"] for r in lab.rank_rows(rows, "")], [r["id"] for r in rows])

    # ---- the prompt

    def test_the_prompt_quotes_the_relevant_rows_and_indexes_the_rest(self):
        prompt = lab.build_prompt("does degree centrality raise citations", lab.require_lock(),
                                  lab.problem_profile(), "blind", 5, "no data folder",
                                  False, None, table_rows=5)
        self.assertIn("The table holds 45 rows", prompt)
        self.assertIn("degree centrality raises the citation count", prompt)
        self.assertIn("term overlap, not meaning", prompt)
        # The tail is present as an index, so the agent knows those rows exist.
        self.assertIn("Rows not quoted above, by id", prompt)
        self.assertIn(f"- kc-{self.n:04d}", prompt)

    def test_a_table_that_fits_is_shown_without_a_preamble(self):
        prompt = lab.build_prompt("does degree centrality raise citations", lab.require_lock(),
                                  lab.problem_profile(), "blind", 5, "no data folder",
                                  False, None, table_rows=100)
        self.assertNotIn("most related to this problem", prompt)
        self.assertNotIn("Rows not quoted above", prompt)

    # ---- the gate reads every row, not the displayed slice

    def test_a_row_outside_the_displayed_slice_can_still_be_cited(self):
        # The query is about something else entirely, so kc-0045 ranks last and is
        # not in the quoted set. The gate must still accept it: refusing it would
        # make a display order decide what the harness is allowed to know.
        proc = self.run_lab("propose", "--problem", "how warm is the sea",
                            env={"FAKE_NEAREST": f"kc-{self.n:04d}"}, ok=False)
        self.assertIn("status: valid", proc.stdout, proc.stdout + proc.stderr)
        fin = lab.proposals()[[p for p in lab.proposals()][-1]]["finished"]
        self.assertEqual(fin["gates"]["prior_status"], "argued")
        self.assertEqual(fin["gates"]["prior_cited"], [f"kc-{self.n:04d}"])

    def test_claims_search_prints_ranked_statements(self):
        out = self.run_lab("claims", "search", "protein folding hydrophobic",
                           "--limit", "3").stdout
        first = out.splitlines()[0]
        self.assertIn("protein folding", first.lower())
        self.assertIn("3 of 45 rows", out)
        self.assertIn("lexical, not semantic", out)
