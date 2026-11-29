"""Review leaves keep progressing after complete token-limit responses.

These are scripted code-review judgments, not claims about reviewer accuracy.
Real HTTP, source evidence, durable receipts and cache checks are exercised.
"""

import json
import threading
import unittest
from unittest.mock import patch

import discovery_review as bounded
import test_bounded_review as fixtures


class TestAtomicReviewContinuation(unittest.TestCase):
    setUp = fixtures.TestBoundedReview.setUp
    client = fixtures.TestBoundedReview.client
    review = fixtures.TestBoundedReview.review

    def inspect(self, client):
        return bounded.inspect_checkpoints(client, self.proposal, self.spec, self.record)

    def snapshots(self):
        return {path.relative_to(self.round_dir).as_posix(): path.read_bytes()
                for path in self.round_dir.rglob("*") if path.is_file()}

    def assert_preserved(self, snapshot):
        for relative, raw in snapshot.items():
            self.assertEqual((self.round_dir / relative).read_bytes(), raw, relative)

    @staticmethod
    def repeated_length(task, sources, ordinal, reply):
        if task["role"] != "implementation_reviewer":
            return
        if task["name"] == "inputs" or (task["name"] == "inputs_part_00" and ordinal < 4):
            reply.update(finish_reason="length", content="",
                         reasoning_content="Unfinished fixture reasoning; no scientific result was returned.")

    def test_four_atomic_length_responses_finish_and_replay_without_restarting_parent(self):
        state = fixtures.Endpoint(self.repeated_length)
        with fixtures.recovery.scripted_endpoint(state) as url:
            client = self.client(url)
            first = self.review(client)
            before, calls = self.snapshots(), len(state.requests)
            report = self.inspect(client)
            self.assertTrue(report["compatible"])
            self.assertEqual(len(report["accepted_tasks"]), 7)
            self.assertEqual(self.snapshots(), before)
            self.assertEqual(self.review(client), first)
            self.assertEqual(len(state.requests), calls)
            self.assert_preserved(before)
        self.assertEqual(first["verdict"], "aligned")
        self.assertTrue(first["review_complete"])
        self.assertEqual(first["tasks_split"], 1)
        self.assertEqual(state.counts["implementation_reviewer_inputs"], 1)
        self.assertEqual(state.counts["implementation_reviewer_inputs_part_00"], 5)
        self.assertEqual(state.max_active, 3)
        self.assertEqual(state.errors, [])
        self.assertEqual(calls, 12)
        call_dir = self.round_dir / "calls"
        self.assertFalse((call_dir / "implementation_reviewer_r00_inputs_part_00.accepted.json").exists())
        self.assertEqual(len(list(call_dir.glob(
            "implementation_reviewer_r00_inputs_part_00__continue_*.accepted.json"))), 1)

    def test_crash_before_split_receipt_does_not_repeat_finished_parent_request(self):
        def hook(task, sources, ordinal, reply):
            if task["name"] == "inputs":
                reply.update(finish_reason="length", content="")

        original_save = bounded.save_exact

        def interrupted_save(path, value):
            if path.name.endswith(".split.json"):
                raise OSError("Fixture interruption after response, before split receipt")
            return original_save(path, value)

        state = fixtures.Endpoint(hook)
        with fixtures.recovery.scripted_endpoint(state) as url:
            client = self.client(url)
            with patch.object(bounded, "save_exact", interrupted_save):
                with self.assertRaises(bounded.ReviewIncomplete):
                    self.review(client)
            before = self.snapshots()
            self.assertFalse(list(self.round_dir.rglob("*.split.json")))
            resumed = self.review(client)
            self.assert_preserved(before)
        self.assertEqual(resumed["verdict"], "aligned")
        self.assertEqual(state.counts["implementation_reviewer_inputs"], 1)
        self.assertEqual(len(state.requests), 8)
        self.assertEqual(state.errors, [])

    def test_tampered_or_unreachable_continuation_is_rejected_before_any_inference(self):
        state = fixtures.Endpoint(self.repeated_length)
        with fixtures.recovery.scripted_endpoint(state) as url:
            client = self.client(url)
            self.review(client)
            calls = len(state.requests)
            receipt = next((self.round_dir / "calls").glob(
                "implementation_reviewer_r00_inputs_part_00__continue_*.accepted.json"))
            original = receipt.read_bytes()
            changed = json.loads(original)
            changed["context_sha256"] = "0" * 64
            receipt.write_text(json.dumps(changed))
            before = self.snapshots()
            with self.assertRaises(ValueError):
                self.inspect(client)
            with self.assertRaisesRegex(bounded.ReviewIncomplete, "before inference"):
                self.review(client)
            self.assertEqual(self.snapshots(), before)
            self.assertEqual(len(state.requests), calls)
            receipt.write_bytes(original)

            fake = self.round_dir / "calls/implementation_reviewer_r00_inputs_part_00__continue_999999.request.json"
            fake.write_text("{}\n")
            before = self.snapshots()
            with self.assertRaisesRegex(ValueError, "unreachable task continuation"):
                self.inspect(client)
            with self.assertRaisesRegex(bounded.ReviewIncomplete, "before inference"):
                self.review(client)
            self.assertEqual(self.snapshots(), before)
            self.assertEqual(len(state.requests), calls)

    def test_length_during_citation_repair_preserves_defect_and_finding(self):
        description = "The registered selector is omitted from the implemented operation."

        def hook(task, sources, ordinal, reply):
            if task["role"] != "implementation_reviewer":
                return
            if task["name"] == "inputs":
                reply.update(finish_reason="length", content="")
            elif task["name"] == "inputs_part_00":
                reply["answer"]["checks"][0]["status"] = "defect"
                reply["answer"]["findings"] = [fixtures.blocker(task, sources, description)]
                if ordinal == 0:
                    reply["answer"]["checks"][0]["source_excerpt"] = "NOT_AN_EXCERPT_FROM_THE_SUPPLIED_SOURCE"
                elif ordinal == 1:
                    reply.update(finish_reason="length", content="")

        state = fixtures.Endpoint(hook)
        with fixtures.recovery.scripted_endpoint(state) as url:
            client = self.client(url, schema_retries=1)
            result = self.review(client)
            before, calls = self.snapshots(), len(state.requests)
            self.assertTrue(self.inspect(client)["compatible"])
            self.assertEqual(self.review(client), result)
            self.assert_preserved(before)
            self.assertEqual(len(state.requests), calls)
        self.assertEqual(result["verdict"], "revise")
        self.assertEqual([row["description"] for row in result["carried_findings"]], [description])
        output = json.loads((self.round_dir /
            "implementation_tasks_00/implementation_reviewer_r00_inputs_part_00.json").read_text())
        self.assertEqual(output["checks"][0]["status"], "defect")
        self.assertEqual(output["findings"][0]["description"], description)
        self.assertEqual(state.counts["implementation_reviewer_inputs_part_00"], 3)
        self.assertEqual(state.counts["implementation_reviewer_inputs"], 1)
        self.assertEqual(state.errors, [])

    def test_explicit_pause_resumes_one_leaf_and_preserves_every_accepted_peer(self):
        def hook(task, sources, ordinal, reply):
            if task["name"] == "inputs" or (task["name"] == "inputs_part_00" and ordinal == 0):
                reply.update(finish_reason="length", content="")

        state = fixtures.Endpoint(hook)
        with fixtures.recovery.scripted_endpoint(state) as url:
            client = self.client(url, task_continuation_limit=0)
            with self.assertRaises(bounded.ReviewIncomplete):
                self.review(client)
            before, calls = self.snapshots(), len(state.requests)
            client.config["task_continuation_limit"] = 1
            result = self.review(client)
            self.assert_preserved(before)
            self.assertEqual(len(state.requests), calls + 1)
        self.assertEqual(result["verdict"], "aligned")
        self.assertEqual(state.counts["implementation_reviewer_inputs"], 1)
        self.assertEqual(state.counts["implementation_reviewer_inputs_part_00"], 2)
        self.assertEqual(state.errors, [])

    def test_continued_parent_disclosure_keeps_its_findings_when_children_are_clean(self):
        description = "This parent finding remains a blocker after narrower checks complete."

        def hook(task, sources, ordinal, reply):
            if task["name"] != "inputs":
                return
            reply["answer"]["checks"][0]["status"] = "defect"
            reply["answer"]["findings"] = [fixtures.blocker(task, sources, description)]
            reply["answer"]["more_findings"] = True
            if ordinal == 0:
                reply["answer"]["checks"][0]["source_excerpt"] = "NOT_AN_EXCERPT_FROM_THE_SUPPLIED_SOURCE"
            elif ordinal == 1:
                reply.update(finish_reason="length", content="")

        state = fixtures.Endpoint(hook)
        with fixtures.recovery.scripted_endpoint(state) as url:
            client = self.client(url, schema_retries=1)
            result = self.review(client)
            before, calls = self.snapshots(), len(state.requests)
            self.assertTrue(self.inspect(client)["compatible"])
            self.assertEqual(self.review(client), result)
            self.assertEqual(len(state.requests), calls)
            self.assert_preserved(before)
        self.assertEqual(result["verdict"], "revise")
        self.assertEqual(result["tasks_split"], 1)
        self.assertEqual([row["description"] for row in result["carried_findings"]], [description])
        self.assertEqual(state.counts["implementation_reviewer_inputs"], 3)
        self.assertEqual(state.counts["implementation_reviewer_inputs_part_00"], 1)
        self.assertEqual(state.counts["implementation_reviewer_inputs_part_01"], 1)
        self.assertEqual(state.errors, [])

    def test_main_interrupt_preserves_peers_but_never_replays_an_ambiguous_leaf(self):
        started, released, cancelled = threading.Event(), threading.Event(), threading.Event()

        def hook(task, sources, ordinal, reply):
            if task["name"] == "inputs":
                reply.update(finish_reason="length", content="")
            elif task["name"] == "inputs_part_00" and ordinal == 0:
                started.set()
                if not released.wait(3):
                    raise AssertionError("Main interruption failed to cancel active review work")
                reply.update(finish_reason="length", content="")

        original_completed = bounded.as_completed

        def interrupted_completed(futures):
            if any(task["name"] == "inputs_part_00" for task in futures.values()):
                self.assertTrue(started.wait(3))
                # Complete the independent peer before the hard interruption.
                # The blocked leaf itself has not supplied a terminal answer.
                for future, task in futures.items():
                    if task["name"] == "inputs_part_01":
                        future.result(timeout=3)
                raise KeyboardInterrupt("Fixture operator interrupted the running review")
            yield from original_completed(futures)

        state = fixtures.Endpoint(hook)
        with fixtures.recovery.scripted_endpoint(state) as url:
            client = self.client(url)
            original_cancel = client.cancel_tasks

            def cancel():
                cancelled.set()
                original_cancel()
                released.set()

            client.cancel_tasks = cancel
            with patch.object(bounded, "as_completed", interrupted_completed):
                with self.assertRaises(KeyboardInterrupt):
                    self.review(client)
            self.assertTrue(cancelled.is_set())
            self.assertTrue(client.task_stop_event.is_set())
            self.assertTrue(client.task_abort_event.is_set())
            self.assertEqual(state.counts["implementation_reviewer_inputs_part_00"], 1)
            self.assertFalse(list((self.round_dir / "calls").glob("*__continue_*.request.json")))
            self.assertFalse((self.round_dir / "calls/implementation_reviewer_r00_inputs_part_00.response.json").exists())
            before, counts = self.snapshots(), dict(state.counts)
            fresh = self.client(url)
            report = self.inspect(fresh)
            self.assertEqual(len(report["accepted_tasks"]), 6)
            self.assertEqual(self.snapshots(), before)
            with self.assertRaisesRegex(bounded.ReviewIncomplete, "no automatic replay"):
                self.review(fresh)
            self.assert_preserved(before)
            self.assertEqual(dict(state.counts), counts)
        self.assertEqual(state.counts["implementation_reviewer_inputs"], 1)
        self.assertEqual(state.counts["implementation_reviewer_inputs_part_00"], 1)
        self.assertEqual(state.errors, [])


if __name__ == "__main__":
    unittest.main()
