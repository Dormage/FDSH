"""Compaction uses the same bounded, immutable source handoff as code repair."""

import hashlib
import json
import unittest

import test_revision_context as fixtures


class TestCompactionContext(unittest.TestCase):
    setUp = fixtures.TestRevisionContext.setUp
    tearDown = fixtures.TestRevisionContext.tearDown
    run_lab = fixtures.TestRevisionContext.run_lab
    propose = fixtures.TestRevisionContext.propose

    def refresh_manifest(self):
        fixtures.TestRevisionContext.refresh_manifest(self)
        self.manifest["kind"] = "implementation_compaction"
        (self.source / "manifest.json").write_text(json.dumps(self.manifest) + "\n",
                                                    encoding="utf-8")

    def test_large_source_compaction_handoff_and_prompt_preserve_the_contract(self):
        self.propose()
        receipt = json.loads(self.receipt.read_text())
        self.assertGreater(len(self.payloads["previous-code.py"]), 131072)
        self.assertEqual(receipt["files"], {
            path.name: hashlib.sha256(path.read_bytes()).hexdigest()
            for path in self.source.iterdir()})
        self.assertLess(receipt["prompt_bytes"], fixtures.lab.PROMPT_MAX_BYTES)
        self.assertFalse(receipt["holdout_visible"])
        proposal = self.root / ".lab" / "proposals" / "p0001"
        prompt = (proposal / "prompt.md").read_text(encoding="utf-8")
        self.assertIn("# Implementation compaction", prompt)
        self.assertIn("Compaction 1 of the same frozen protocol", prompt)
        self.assertIn("source-budget report in implementation-review.json", prompt)
        self.assertIn("previous-spec.toml fields exactly", prompt)
        self.assertIn("every carried review finding", prompt)
        self.assertIn("independent endpoint recomputation", prompt)
        self.assertIn("Do not minify", prompt)
        self.assertNotIn("# 🧪🧪🧪🧪", prompt)
        self.assertNotIn(str(self.source), prompt)
        self.assertEqual(json.loads((proposal / "input_manifest.json").read_text())[
            "revision_context"]["manifest"], self.manifest)
        self.assertFalse(any(event["event"] in ("attempt_started", "attempt_finished", "adopted")
                             for event in fixtures.lab.events()))

    def test_compaction_kind_does_not_bypass_hash_or_size_checks(self):
        code = self.source / "previous-code.py"
        code.write_text("# changed source\n")
        with self.assertRaisesRegex(ValueError, "hash mismatch"):
            fixtures.lab.load_revision_context(self.source)
        code.write_bytes(b"#" * (fixtures.lab.REVISION_CONTEXT_FILE_BYTES + 1))
        self.refresh_manifest()
        with self.assertRaisesRegex(ValueError, "file exceeds the byte budget"):
            fixtures.lab.load_revision_context(self.source)

    def test_unknown_kind_and_excess_compaction_count_fail_before_authoring(self):
        for key, value in (("kind", "implementation_override"), ("revision", 3),
                           ("revision", True)):
            with self.subTest(key=key, value=value):
                self.refresh_manifest()
                self.manifest[key] = value
                (self.source / "manifest.json").write_text(json.dumps(self.manifest))
                result = self.propose(ok=False)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("invalid implementation revision manifest", result.stderr)
                self.assertFalse(self.receipt.exists())
                self.assertFalse(any(event["event"] == "proposal_started"
                                     for event in fixtures.lab.events()))

    def test_compaction_context_is_immutable_during_authoring(self):
        self.propose(env={"CHANGE_CONTEXT": "1"})
        finished = next(event for event in fixtures.lab.events()
                        if event["event"] == "proposal_finished")
        self.assertEqual(finished["status"], "invalid")
        self.assertFalse(finished["revision_context_intact"])
        archived = (self.root / ".lab" / "proposals" / "p0001"
                    / "revision_context" / "previous-code.py")
        self.assertEqual(archived.read_bytes(), self.payloads["previous-code.py"])


if __name__ == "__main__":
    unittest.main()
