"""Status observes local evidence without dispatch, private inputs or locks."""

import fcntl
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import discovery_status
import lab_jobs


class TestDiscoveryStatus(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.project = Path(self.temp.name)
        self.round = self.project / ".discovery/rounds/r20261129T123811-55378519"
        self.calls = self.round / "calls"
        self.calls.mkdir(parents=True)

    def tearDown(self):
        self.temp.cleanup()

    def write(self, path, value):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value))
        return path

    def request(self, name="proposer"):
        return self.write(self.calls / (name + ".request.json"),
                          {"messages": [{"content": "PRIVATE REQUEST AND DATA"}]})

    def call_progress(self, name="proposer", **values):
        path = self.calls / (name + ".progress.jsonl")
        value = {"pid": os.getpid(), "process_identity": lab_jobs.process_identity(os.getpid()),
                 "state": "waiting_for_endpoint", "elapsed_s": 30, **values}
        path.write_text(json.dumps(value) + '\n{"torn":')
        return path

    def result(self):
        return discovery_status.status(self.project, self.round.name)["rounds"][0]

    def test_live_wait_is_observable_without_reading_requests_or_acquiring_lock(self):
        self.request()
        self.call_progress()
        lock = self.project / ".discovery/lock"
        with lock.open("w") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            before = {str(path): path.read_bytes() for path in self.project.rglob("*") if path.is_file()}
            original = Path.read_text

            def safe_read(path, *args, **kwargs):
                self.assertFalse(path.name.endswith(".request.json"), "status read a prompt")
                self.assertNotIn("l0", path.parts, "status read private scientific data")
                return original(path, *args, **kwargs)

            with patch.object(Path, "read_text", safe_read):
                result = self.result()
            after = {str(path): path.read_bytes() for path in self.project.rglob("*") if path.is_file()}
        self.assertEqual(before, after)
        self.assertEqual(result["state"], "waiting_for_endpoint")
        call = result["calls"][0]
        self.assertTrue(call["pid_identity_verified"])
        self.assertTrue(call["local_process_alive"])
        self.assertTrue(call["backend_may_still_be_running"])
        self.assertGreaterEqual(call["elapsed_s"], 30)
        self.assertNotIn("PRIVATE", json.dumps(result))

    def test_reused_or_dead_local_pid_does_not_prove_remote_backend_idle(self):
        self.request()
        identity = lab_jobs.process_identity(os.getpid())
        identity["start_ticks"] = str(int(identity["start_ticks"]) + 1)
        self.call_progress(process_identity=identity)
        call = self.result()["calls"][0]
        self.assertEqual(call["state"], "interrupted_wait")
        self.assertTrue(call["reported_pid_exists"])
        self.assertFalse(call["local_process_alive"])
        self.assertTrue(call["backend_may_still_be_running"])

    def test_one_finished_parallel_call_does_not_hide_another_waiting_call(self):
        self.request("review_waiting")
        self.call_progress("review_waiting")
        self.request("review_done")
        self.write(self.calls / "review_done.accepted.json", {"request": "review_done.request.json"})
        result = self.result()
        self.assertEqual(result["state"], "waiting_for_endpoint")
        self.assertEqual(result["waiting_calls"], ["review_waiting"])
        self.assertEqual(result["phase"], "review_waiting")

    def test_length_exhaustion_records_zero_answer_and_reasoning_usage_without_content(self):
        self.request()
        self.write(self.calls / "proposer.response.json", {"response": {
            "choices": [{"finish_reason": "length", "message": {
                "content": "", "reasoning_content": "PRIVATE REASONING"}}],
            "usage": {"completion_tokens": 65536,
                      "completion_tokens_details": {"reasoning_tokens": 65536}}}})
        result = self.result()
        call = result["calls"][0]
        self.assertEqual(result["state"], "completed_length")
        self.assertEqual(call["usage"]["reasoning_tokens"], 65536)
        self.assertEqual(call["content_chars"], 0)
        self.assertFalse(call["backend_may_still_be_running"])
        self.assertNotIn("PRIVATE", json.dumps(result))
        self.assertFalse(result["tested"])

    def test_timeout_and_partial_response_remain_ambiguous_without_error_or_reasoning_leak(self):
        self.request()
        self.write(self.calls / "proposer.transport-001.finished.json", {
            "outcome": "transport_error", "will_retry": False, "message": "SECRET URL AND TOKEN"})
        self.write(self.calls / "proposer.transport-001.partial-response.json", {"content": "PRIVATE"})
        self.write(self.calls / "proposer.error.json", {"message": "PRIVATE ERROR"})
        result = self.result()
        self.assertEqual(result["state"], "ambiguous_transport")
        self.assertTrue(result["backend_activity_uncertain"])
        self.assertTrue(result["calls"][0]["partial_response_recorded"])
        self.assertNotIn("PRIVATE", json.dumps(result))
        self.assertNotIn("SECRET", json.dumps(result))

    def test_latest_inflight_transport_is_not_reported_as_earlier_failed_retry(self):
        self.request()
        self.call_progress()
        self.write(self.calls / "proposer.transport-001.finished.json", {
            "outcome": "transport_error", "will_retry": True})
        self.write(self.calls / "proposer.transport-001.partial-response.json", {"content": "partial"})
        self.write(self.calls / "proposer.transport-002.started.json", {"attempt": 2})
        (self.calls / "proposer.transport-002.progress.jsonl").write_text(json.dumps({
            "events": 12, "content_bytes": 0, "reasoning_bytes": 900, "wire_bytes": 1200}) + "\n")
        call = self.result()["calls"][0]
        self.assertEqual(call["state"], "waiting_for_endpoint")
        self.assertNotIn("transport_outcome", call)
        self.assertEqual(call["stream"]["reasoning_bytes"], 900)

    def test_planning_and_scientific_negative_result_are_distinct(self):
        self.write(self.round / "round.json", {"status": "candidate_not_tested", "hypotheses": "PRIVATE"})
        result = self.result()
        self.assertEqual(result["state"], "candidate_not_tested")
        self.assertFalse(result["tested"])
        self.write(self.round / "execution.json", {"status": "rejected", "tested": True,
                                                   "attempt": "exp-0001", "verdict": "PRIVATE"})
        self.request()
        result = self.result()
        self.assertEqual(result["state"], "execution_finished")
        self.assertEqual(result["scientific_status"], "rejected")
        self.assertTrue(result["tested"])
        # An older missing response remains explicitly uncertain, even though
        # an independently recorded numerical result is already available.
        self.assertTrue(result["backend_activity_uncertain"])
        self.assertNotIn("PRIVATE", json.dumps(result))

    def test_numeric_attempt_and_managed_job_are_visible_and_sanitized(self):
        identity = lab_jobs.process_identity(os.getpid())
        self.write(self.project / ".lab/runs/exp-0001/progress.json", {
            "attempt": "exp-0001", "experiment": "experiments/discovery-" + self.round.name,
            "state": "running", "phase": "derive", "worker": identity, "child": identity,
            "elapsed_s": 300, "timeout_s": 18000, "command": ["SECRET COMMAND"]})
        job = lab_jobs.create_job(self.project, {"experiment": "experiments/discovery-" + self.round.name})
        lab_jobs.update_state(job, state="running", worker=identity, child=identity,
                              attempt="exp-0001", error="PRIVATE ERROR")
        result = discovery_status.status(self.project)
        self.assertEqual(result["rounds"][0]["state"], "executing")
        self.assertEqual(result["rounds"][0]["phase"], "derive")
        self.assertEqual(len(result["lab"]["active_attempts"]), 1)
        self.assertEqual(result["lab"]["jobs"][0]["job_id"], job.name)
        self.assertNotIn("SECRET", json.dumps(result))
        self.assertNotIn("PRIVATE", json.dumps(result))

    def test_partial_and_malformed_receipts_are_not_terminal_or_fatal_to_status(self):
        self.request()
        self.write(self.calls / "proposer.accepted.json", {"request": {"wrong": "type"}})
        for response in ([], {"response": []}, {"response": {"choices": {}, "usage": []}},
                         {"response": {"choices": [{"finish_reason": {}, "message": []}],
                                       "usage": {"completion_tokens_details": []}}}):
            with self.subTest(response=response):
                self.write(self.calls / "proposer.response.json", response)
                self.assertTrue(self.result()["calls"][0]["backend_may_still_be_running"])
        (self.calls / "proposer.response.json").write_text('{"response":')
        self.assertEqual(self.result()["calls"][0]["state"], "awaiting_dispatch_or_interrupted")

    def test_round_lookup_rejects_traversal_and_empty_project_is_valid(self):
        with self.assertRaises(ValueError):
            discovery_status.status(self.project, "../outside")
        with self.assertRaises(ValueError):
            discovery_status.status(self.project, "rdoesnotexist")
        self.assertEqual(discovery_status.status(self.project / "empty")["rounds"], [])


if __name__ == "__main__":
    unittest.main()
