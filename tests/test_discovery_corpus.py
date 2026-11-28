"""Exercise the shipped offline corpus through the real onboarding and lab CLI.

These tests guard the handoff between source cards, bibliographic metadata,
imported claims and lexical retrieval; they never call a model or the internet.
"""

import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent.parent
_SPEC = importlib.util.spec_from_file_location("discovery_corpus_subject", ROOT / "discovery.py")
discovery = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(discovery)


class TestShippedFungalCorpus(unittest.TestCase):
    def lab(self, project, *args):
        result = subprocess.run(
            [sys.executable, str(ROOT / "lab"), "--project", str(project), *args],
            capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result.stdout

    def test_bootstrap_import_verify_and_search_without_model(self):
        with tempfile.TemporaryDirectory() as directory:
            project = discovery.bootstrap(Path(directory) / "project")
            corpus = project / "l0" / "papers" / "fungal_networks"
            (project / "l0" / "measurements.csv").write_text(
                "sample_id,value\nc1,1\nc2,2\nc3,3\nc4,4\n", encoding="utf-8"
            )
            sources = discovery.corpus_records(corpus)
            self.assertGreaterEqual(len(sources), 20)
            self.assertEqual(len({r["doi"].lower() for r in sources}), len(sources))
            claims = discovery.read_json(corpus / "curated_claims.json")
            by_id = {source["id"]: source for source in sources}
            for claim in claims:
                source = by_id[claim["source"]["id"]]
                self.assertEqual(source["doi"], claim["source"]["doi"])
                self.assertEqual(claim["source"]["quote_kind"], "curator_summary")
                self.assertIn(claim["quote"], (corpus / source["card"]).read_text().splitlines())
            self.lab(project, "init", "--l0", "l0")
            self.lab(project, "claims", "add", "--file", str(corpus / "curated_claims.json"))
            self.lab(project, "claims", "verify")
            rows = [json.loads(line) for line in
                    (project / ".lab" / "known_claims.jsonl").read_text().splitlines()]
            self.assertEqual(len(rows), len(claims))
            self.assertTrue(all(row["source"]["quote_kind"] == "curator_summary" for row in rows))
            self.assertEqual({row["source"]["id"] for row in rows}, set(by_id))
            for row in rows:
                source = by_id[row["source"]["id"]]
                self.assertEqual(row["source"]["source_kind"], "curated_evidence_note")
                self.assertEqual(row["source"]["claim_status"], source["claim_status"])
                self.assertEqual(row["source"]["evidence_type"], source["evidence_type"])
            result = discovery.search_corpus(corpus, "radial material allocation efficiency")
            self.assertEqual(result["hits"][0]["source"]["id"], "FNG-001")
            self.assertEqual(result["scope"], "frozen_local_corpus_only")
            out = self.lab(project, "claims", "search", "material allocation efficiency", "--limit", "3")
            self.assertIn("Phanerochaete", out)
            self.assertIn("curated", out.lower())

    def test_retrieval_records_corpus_changes_and_does_not_certify_novelty(self):
        with tempfile.TemporaryDirectory() as directory:
            corpus = Path(directory) / "corpus"
            shutil.copytree(discovery.DEFAULT_CORPUS, corpus)
            before = discovery.search_corpus(corpus, "material allocation")
            source = before["hits"][0]["source"]
            card = corpus / source["card"]
            card.write_text(card.read_text() + "\nCurator note revision for integrity test.\n")
            after = discovery.search_corpus(corpus, "material allocation")
            self.assertNotEqual(before["corpus_sha256"], after["corpus_sha256"])
            miss = discovery.search_corpus(corpus, "qzxvpl unobtainium")
            self.assertEqual(miss["hits"], [])
            self.assertTrue(miss["no_match_is_not_novelty"])


if __name__ == "__main__":
    unittest.main()
