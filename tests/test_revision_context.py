"""The repair handoff is a bounded authored-artifact view, not a data escape."""

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from test_prior import FAKE_DSH, LAB, lab, make_project


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False,
                      separators=(",", ":"))


class TestRevisionContext(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = make_project(self.temporary.name, prior="none", corpus="")
        self.source = self.root / "private-authored-context"
        self.source.mkdir()
        self.receipt = self.root / "agent-context-receipt.json"
        inspect = r'''
from pathlib import Path
context = Path('revision_context')
receipt = {
    'files': {path.name: hashlib.sha256(path.read_bytes()).hexdigest()
              for path in context.iterdir()},
    'view_rows': len(Path('view/t.csv').read_text().splitlines()) - 1,
    'holdout_visible': Path('holdout').exists(),
    'prompt_bytes': len(prompt.encode('utf-8')),
}
Path(os.environ['CONTEXT_RECEIPT']).write_text(json.dumps(receipt))
if os.environ.get('CHANGE_CONTEXT'):
    (context / 'previous-code.py').write_text('# changed supplied context\n')
'''
        # The extra code runs after --dump-config exits and stdin is read.
        script = FAKE_DSH.replace('mode = os.environ.get("FAKE_MODE", "valid")',
                                  inspect + '\nmode = os.environ.get("FAKE_MODE", "valid")')
        self.agent = self.root / "agent.py"
        self.agent.write_text(script, encoding="utf-8")
        self.agent.chmod(0o755)
        self.run_lab("init", "--l0", "l0")
        self.protocol = {"id": "H1", "statement": "An exact λ fixture with an unchanged endpoint.",
                         "decision": {"metric": "gap", "operator": ">", "threshold": 0}}
        protocol_text = canonical(self.protocol)
        self.protocol_hash = hashlib.sha256(protocol_text.encode("utf-8")).hexdigest()
        self.payloads = {
            "previous-code.py": ("# 🧪🧪🧪🧪\n" * 8000).encode("utf-8"),
            "previous-verifier.py": b"# original independent verifier\n",
            "previous-spec.toml": (
                '[protocol]\nround = "rfixture"\nhypothesis_id = "H1"\n'
                f'sha256 = "{self.protocol_hash}"\nspec_json = {json.dumps(protocol_text)}\n'
            ).encode("utf-8"),
            "frozen-protocol.json": (json.dumps(self.protocol, ensure_ascii=False) + "\n").encode("utf-8"),
            "implementation-review.json": b'{"verdict":"revise","findings":["use registered rows"]}\n',
        }
        for name, raw in self.payloads.items():
            (self.source / name).write_bytes(raw)
        self.refresh_manifest()

    def tearDown(self):
        lab.configure_project(LAB.parent)
        self.temporary.cleanup()

    def run_lab(self, *args, ok=True, env=None):
        process = subprocess.run([sys.executable, str(LAB), "--project", str(self.root), *args],
                                 env={**os.environ, "DSH_BIN": str(self.agent),
                                      "CONTEXT_RECEIPT": str(self.receipt), **(env or {})},
                                 text=True, capture_output=True, timeout=15)
        lab.configure_project(self.root)
        if ok:
            self.assertEqual(process.returncode, 0, process.stdout + process.stderr)
        return process

    def refresh_manifest(self):
        self.manifest = {
            "schema_version": 1, "kind": "implementation_revision", "round": "rfixture",
            "revision": 1, "protocol_sha256": self.protocol_hash,
            "files": {name: hashlib.sha256((self.source / name).read_bytes()).hexdigest()
                      for name in lab.REVISION_CONTEXT_FILES},
        }
        (self.source / "manifest.json").write_text(json.dumps(self.manifest) + "\n", encoding="utf-8")

    def propose(self, *, ok=True, exposure="full", env=None):
        return self.run_lab("propose", "--problem", "Repair the same frozen computational protocol.",
                            "--exposure", exposure, "--revision-context", str(self.source),
                            ok=ok, env=env)

    def test_cli_supplies_exact_context_files_without_inlining_or_exposing_holdout(self):
        self.propose()
        receipt = json.loads(self.receipt.read_text())
        source_hashes = {path.name: hashlib.sha256(path.read_bytes()).hexdigest()
                         for path in self.source.iterdir()}
        self.assertEqual(receipt["files"], source_hashes)
        self.assertGreater(len(self.payloads["previous-code.py"]), 131072)
        self.assertLess(receipt["prompt_bytes"], lab.PROMPT_MAX_BYTES)
        self.assertFalse(receipt["holdout_visible"])
        self.assertGreater(receipt["view_rows"], 0)
        self.assertLess(receipt["view_rows"], 120)
        proposal = self.root / ".lab" / "proposals" / "p0001"
        prompt = (proposal / "prompt.md").read_text(encoding="utf-8")
        self.assertIn("revision_context/manifest.json", prompt)
        self.assertNotIn(str(self.source), prompt)
        self.assertNotIn("# 🧪🧪🧪🧪", prompt)
        for name in source_hashes:
            self.assertEqual((proposal / "revision_context" / name).read_bytes(),
                             (self.source / name).read_bytes())
        manifest = json.loads((proposal / "input_manifest.json").read_text())
        self.assertEqual(manifest["revision_context"]["manifest"], self.manifest)
        events = lab.events()
        started = next(event for event in events if event["event"] == "proposal_started")
        finished = next(event for event in events if event["event"] == "proposal_finished")
        self.assertEqual(started["revision_context"], manifest["revision_context"])
        self.assertTrue(finished["revision_context_intact"])
        self.assertFalse(any(event["event"] in ("attempt_started", "attempt_finished", "adopted")
                             for event in events))

    def test_context_cannot_be_used_to_label_a_sighted_revision_blind(self):
        result = self.propose(exposure="blind", ok=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("full development exposure", result.stderr)
        self.assertFalse(self.receipt.exists())
        self.assertFalse(any(event["event"] == "proposal_started" for event in lab.events()))

    def test_unexpected_entry_is_refused_before_model_or_proposal(self):
        (self.source / "raw-data.csv").write_text("private,value\n")
        result = self.propose(ok=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("exactly the five", result.stderr)
        self.assertFalse(self.receipt.exists())
        self.assertFalse(any(event["event"] == "proposal_started" for event in lab.events()))

    def test_changed_source_or_protocol_binding_is_refused(self):
        (self.source / "previous-code.py").write_text("# changed\n")
        with self.assertRaisesRegex(ValueError, "hash mismatch"):
            lab.load_revision_context(self.source)
        self.refresh_manifest()
        original = self.source / "previous-spec.toml"
        original.write_text(original.read_text().replace('round = "rfixture"', 'round = "other"'))
        self.refresh_manifest()
        with self.assertRaisesRegex(ValueError, "does not bind"):
            lab.load_revision_context(self.source)

    def test_symlink_file_and_directory_are_never_followed(self):
        linked = self.root / "linked-context"
        linked.symlink_to(self.source, target_is_directory=True)
        with self.assertRaises(OSError):
            lab.load_revision_context(linked)
        target = self.root / "outside-code.py"
        target.write_bytes(self.payloads["previous-code.py"])
        (self.source / "previous-code.py").unlink()
        (self.source / "previous-code.py").symlink_to(target)
        with self.assertRaises(OSError):
            lab.load_revision_context(self.source)

    def test_large_file_and_total_budget_are_enforced(self):
        (self.source / "previous-code.py").write_bytes(b"#" * (lab.REVISION_CONTEXT_FILE_BYTES + 1))
        with self.assertRaisesRegex(ValueError, "file exceeds"):
            lab.load_revision_context(self.source)
        for name in ("previous-code.py", "previous-verifier.py"):
            (self.source / name).write_bytes(b"#" * lab.REVISION_CONTEXT_FILE_BYTES)
        with self.assertRaisesRegex(ValueError, "total byte budget"):
            lab.load_revision_context(self.source)

    def test_manifest_paths_and_revision_types_are_exact(self):
        self.manifest["files"]["../escape.py"] = "0" * 64
        (self.source / "manifest.json").write_text(json.dumps(self.manifest))
        with self.assertRaisesRegex(ValueError, "invalid.*manifest"):
            lab.load_revision_context(self.source)
        self.refresh_manifest()
        self.manifest["revision"] = True
        (self.source / "manifest.json").write_text(json.dumps(self.manifest))
        with self.assertRaisesRegex(ValueError, "invalid.*manifest"):
            lab.load_revision_context(self.source)

    def test_author_cannot_rewrite_the_supplied_review_context(self):
        self.propose(env={"CHANGE_CONTEXT": "1"})
        finished = next(event for event in lab.events() if event["event"] == "proposal_finished")
        self.assertEqual(finished["status"], "invalid")
        self.assertFalse(finished["revision_context_intact"])
        self.assertTrue(any("context changed" in problem for problem in finished["problems"]))
        original = self.root / ".lab" / "proposals" / "p0001" / "revision_context" / "previous-code.py"
        self.assertEqual(original.read_bytes(), self.payloads["previous-code.py"])


if __name__ == "__main__":
    unittest.main()
