"""Interpretation recovery preserves a genuinely computed negative fixture.

Only the local HTTP model responses and DSH author are scripted. The registered
derive/verifier arithmetic actually executes once. Recovery must not execute it
again, even when interpretation was interrupted after its terminal length reply.
"""

import json
import os
import unittest
from unittest.mock import patch

import discovery
from discovery_interpretation import resume_interpretation
import test_discovery as fixtures
import test_discovery_recovery as recovery
import test_implementation_revision as implementation


class TestInterpretationRecovery(unittest.TestCase):
    setUp = implementation.TestImplementationRevision.setUp
    round_dir = implementation.TestImplementationRevision.round_dir

    def prepare(self, *, length=True):
        self.state = implementation.ReviewEndpoint()
        if length:
            self.state.scripts["postmortem"] = [
                {"finish_reason": "length", "content": "", "reasoning_content": "Unfinished interpretation."},
                {"answer": self.state.defaults["postmortem"]}]
        url = self.enterContext(recovery.scripted_endpoint(self.state))
        self.enterContext(patch.dict(os.environ, self.env))
        self.config = fixtures.config(self.project, url, require_graphs=False)
        text = self.config.read_text().replace("[research]", "schema_retries = 0\n[research]")
        self.config.write_text(text + "max_implementation_revisions = 1\ntask_continuation_limit = 0\n")
        kwargs = dict(project=self.project, config_path=self.config,
            corpus=self.project / "l0/papers/fungal_networks",
            question="Which material allocation efficiency comparisons survive numerical reconstruction?",
            brief_path=self.project / "development_brief.md", execute=True, timeout=20)
        if length:
            with self.assertRaisesRegex(ValueError, "continuation allowance"):
                discovery.run_round(**kwargs)
        else:
            discovery.run_round(**kwargs)
        self.directory = self.round_dir()
        self.execution = discovery.read_json(self.directory / "execution.json")
        self.assertEqual(self.execution["status"], "rejected")
        self.assertEqual(self.execution["verdict"]["result"]["metrics"]["gap"], -0.5)
        self.assertEqual(self.state.errors, [])

    def resume(self, execute=False):
        return resume_interpretation(self.project, self.directory.name, self.config, execute)

    def allow_continuation(self):
        self.config.write_text(self.config.read_text().replace("task_continuation_limit = 0\n", ""))

    def numerical_snapshot(self):
        paths = list((self.project / ".lab/runs").rglob("*"))
        paths += [self.project / ".lab/ledger.jsonl", self.author_log,
                  self.directory / "round.json", self.directory / "execution.json",
                  self.directory / "execution_started.json"]
        return {str(path): path.read_bytes() for path in paths if path.is_file()}

    def test_length_resume_runs_only_interpretation_and_reuses_accepted_result(self):
        self.prepare()
        numerical = self.numerical_snapshot()
        original_response = (self.directory / "calls/postmortem.response.json").read_bytes()
        before_inspection = {str(path): path.read_bytes() for path in self.project.rglob("*") if path.is_file()}
        inspected = self.resume()
        self.assertEqual(inspected["status"], "interpretation_pending")
        self.assertTrue(inspected["eligible"])
        self.assertEqual(self.state.counts["postmortem"], 1)
        self.assertEqual(before_inspection,
            {str(path): path.read_bytes() for path in self.project.rglob("*") if path.is_file()})
        self.allow_continuation()
        with patch.object(discovery, "execute_in_lab", side_effect=AssertionError("numerical rerun")), \
             patch.object(discovery, "run_process", side_effect=AssertionError("new subprocess")), \
             patch.object(discovery, "setup_check", side_effect=AssertionError("unneeded execution preflight")):
            completed = self.resume(execute=True)
        self.assertEqual(completed["status"], "postmortem_complete")
        self.assertEqual(completed["numerical_status"], "rejected")
        self.assertFalse(completed["numerical_execution_repeated"])
        self.assertEqual(self.state.counts["postmortem"], 2)
        self.assertEqual(numerical, self.numerical_snapshot())
        self.assertEqual(original_response, (self.directory / "calls/postmortem.response.json").read_bytes())
        postmortem = discovery.read_json(self.directory / "postmortem.json")
        self.assertEqual(postmortem["interpretation"], self.state.defaults["postmortem"])
        self.assertIn("execution", postmortem["evidence"])
        self.assertEqual(self.resume()["status"], "postmortem_complete")
        self.assertEqual(self.resume(execute=True)["status"], "postmortem_complete")
        self.assertEqual(self.state.counts["postmortem"], 2)
        self.assertEqual(numerical, self.numerical_snapshot())
        postmortem["interpretation"]["assessment"] = "This saved file now misreports the recorded result."
        (self.directory / "postmortem.json").write_text(json.dumps(postmortem))
        with self.assertRaisesRegex(ValueError, "saved postmortem differs"):
            self.resume()
        self.assertEqual(self.state.counts["postmortem"], 2)

    def test_execution_protocol_artifact_and_input_changes_fail_before_inference(self):
        self.prepare()
        artifact = self.execution["verdict"]["artifacts"][0]["name"]
        targets = [
            (self.directory / "execution.json", lambda value: {**value, "status": "confirmed"}),
            (self.directory / "round.json", lambda value: {**value, "protocol_sha256": "f" * 64}),
            (self.directory / "postmortem-pending.json", lambda value: {**value, "execution_sha256": "0" * 64}),
        ]
        for path, mutate in targets:
            with self.subTest(path=path.name):
                original = path.read_bytes()
                path.write_text(json.dumps(mutate(discovery.read_json(path))))
                try:
                    with self.assertRaises(ValueError):
                        self.resume()
                finally:
                    path.write_bytes(original)
        paths = [self.directory / "brief.md",
                 self.project / ".lab/runs" / self.execution["attempt"] / "out" / artifact,
                 self.project / ".lab/runs" / self.execution["attempt"] / "source/derive.py"]
        for path in paths:
            with self.subTest(path=path.name):
                original = path.read_bytes()
                path.write_bytes(original + b"\nchanged\n")
                try:
                    with self.assertRaises(ValueError):
                        self.resume()
                finally:
                    path.write_bytes(original)
        ledger = self.project / ".lab/ledger.jsonl"
        original = ledger.read_bytes()
        rows = [json.loads(line) for line in ledger.read_text().splitlines()]
        for row in rows:
            if row.get("event") == "attempt_finished":
                row["status"] = "confirmed"
        ledger.write_text("\n".join(json.dumps(row) for row in rows) + "\n")
        try:
            with self.assertRaisesRegex(ValueError, "original terminal lab verdict"):
                self.resume()
        finally:
            ledger.write_bytes(original)
        self.assertEqual(self.state.counts["postmortem"], 1)

    def test_changed_model_identity_or_reasoning_requires_new_interpretation_context(self):
        self.prepare()
        original = self.config.read_text()
        mutations = [original.replace('name = "fixture-vision"', 'name = "different-model"'),
                     original.replace("[research]", 'reasoning_effort = "high"\n[research]'),
                     original.replace("temperature = 0.2", "temperature = 0.9")]
        for text in mutations:
            with self.subTest(config=text):
                self.assertNotEqual(text, original)
                self.config.write_text(text)
                try:
                    with self.assertRaises(ValueError):
                        self.resume()
                finally:
                    self.config.write_text(original)
        self.assertEqual(self.state.counts["postmortem"], 1)

    def test_older_failed_postmortem_without_pending_receipt_is_recoverable(self):
        self.prepare()
        pending = self.directory / "postmortem-pending.json"
        pending.unlink()  # Legacy rounds did not write this additional receipt.
        before = self.numerical_snapshot()
        self.assertTrue(self.resume()["eligible"])
        self.assertFalse(pending.exists())
        self.allow_continuation()
        self.assertEqual(self.resume(execute=True)["status"], "postmortem_complete")
        self.assertTrue(pending.is_file())
        self.assertEqual(before, self.numerical_snapshot())

    def test_missing_terminal_model_response_does_not_duplicate_endpoint_work(self):
        self.prepare()
        # Reconstruct the earlier crash point after request but before response.
        (self.directory / "calls/postmortem.response.json").unlink()
        continuation = self.directory / "planning_tasks/continuations/postmortem"
        if continuation.exists():
            import shutil
            shutil.rmtree(continuation)
        snapshot = self.numerical_snapshot()
        inspected = self.resume()
        self.assertEqual(inspected["task_state"], "ambiguous_transport")
        self.assertFalse(inspected["eligible"])
        with self.assertRaisesRegex(ValueError, "no automatic replay"):
            self.resume(execute=True)
        self.assertEqual(self.state.counts["postmortem"], 1)
        self.assertEqual(snapshot, self.numerical_snapshot())

    def test_complete_response_without_accepted_checkpoint_finishes_without_inference(self):
        self.prepare(length=False)
        (self.directory / "postmortem.json").unlink()
        (self.directory / "calls/postmortem.accepted.json").unlink()
        snapshot = self.numerical_snapshot()
        inspection = self.resume()
        self.assertEqual(inspection["task_state"], "complete")
        self.assertEqual(inspection["status"], "interpretation_pending")
        self.assertFalse((self.directory / "calls/postmortem.accepted.json").exists())
        self.assertEqual(self.resume(execute=True)["status"], "postmortem_complete")
        self.assertEqual(self.state.counts["postmortem"], 1)
        self.assertTrue((self.directory / "calls/postmortem.accepted.json").exists())
        self.assertEqual(snapshot, self.numerical_snapshot())

    @unittest.skipIf(fixtures.Image is None, "Pillow unavailable")
    def test_diagnostic_inspection_is_read_only_and_existing_snapshot_is_reused(self):
        run_dir, snapshots = self.root / "visual-run", self.root / "diagnostics"
        output = run_dir / "out"
        output.mkdir(parents=True)
        image = output / "plot.png"
        fixtures.Image.new("RGB", (8, 8), "blue").save(image)
        artifact = output / "result.json"
        artifact.write_text(json.dumps({"visual_evidence": [{"path": image.name,
            "sha256": discovery.file_hash(image), "description": "Synthetic algorithm diagnostic."}]}))
        verdict = {"artifacts": [{"name": artifact.name, "sha256": discovery.file_hash(artifact)}]}
        inspected = discovery.diagnostic_images(run_dir, verdict, snapshots, read_only=True)
        self.assertFalse(snapshots.exists())
        first = discovery.diagnostic_images(run_dir, verdict, snapshots)
        self.assertEqual(inspected, first)
        before = (snapshots / "diagnostic-1.png").read_bytes()
        self.assertEqual(first, discovery.diagnostic_images(run_dir, verdict, snapshots))
        self.assertEqual(before, (snapshots / "diagnostic-1.png").read_bytes())
        (snapshots / "diagnostic-1.png").write_bytes(b"different image")
        with self.assertRaisesRegex(ValueError, "diagnostic snapshot changed"):
            discovery.diagnostic_images(run_dir, verdict, snapshots, read_only=True)


if __name__ == "__main__":
    unittest.main()
