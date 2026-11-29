"""Real subprocess lifecycle: background execution never replaces scientific review."""

import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time
import unittest

import lab_jobs
from test_prior import lab, make_project


LAB = Path(__file__).resolve().parents[1] / "lab"


class TestLabJobs(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = make_project(self.temp.name, prior="none", corpus="", holdout=0)
        self.exp = self.root / "experiments" / "one"
        self.exp.mkdir(parents=True)
        self.spec = self.exp / "experiment.toml"
        self.spec.write_text('''id = "one"
title = "Synthetic numerical lifecycle fixture"
plan = "Compute one registered arithmetic value and independently check it."
code = "derive.py"
verifier = "verify.py"
produces = "result.json"
timeout_s = 18000
p_confirm = 0.6
[claim]
statement = "The registered fixture value exceeds zero."
falsifier = "The registered fixture value is at or below zero."
check = "metric"
against = "null"
scope = "whole"
evidence = ["t.csv"]
[decision]
metric = "gap"
operator = "gt"
threshold = 0
''')
        self.derive = self.exp / "derive.py"
        self.derive.write_text('''import json, os
from pathlib import Path
print("derivation output is visible", flush=True)
Path(os.environ["OUT"], "result.json").write_text(json.dumps({"gap": -1}))
''')
        (self.exp / "verify.py").write_text('''import json, sys
payload = json.load(sys.stdin)
print(json.dumps({"passed": False, "falsifier_triggered": True,
    "metrics": {"gap": -1}, "diagnostics": {}, "evaluated_on": "full",
    "conclusion": "Synthetic registered negative result."}))
''')
        self.command("init", "--l0", "l0")

    def tearDown(self):
        for request in (self.root / ".lab/jobs").glob("j*/request.json"):
            try:
                state = lab_jobs.status(self.root, request.parent.name)
                if state["state"] not in lab_jobs.TERMINAL:
                    lab_jobs.cancel(self.root, request.parent.name)
            except (OSError, ValueError):
                pass
        lab.configure_project(LAB.parent)
        self.temp.cleanup()

    def command(self, *args, ok=True):
        result = subprocess.run([sys.executable, str(LAB), "--project", str(self.root), *args],
                                capture_output=True, text=True, timeout=20)
        if ok:
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result

    def submit(self):
        return json.loads(self.command("submit", "experiments/one").stdout)

    def wait(self, job, predicate=lambda value: value["state"] in lab_jobs.TERMINAL):
        deadline = time.monotonic() + 12
        while time.monotonic() < deadline:
            state = lab_jobs.status(self.root, job)
            if predicate(state):
                return state
            time.sleep(0.03)
        self.fail(f"job did not reach expected state: {state}")

    def started(self, job):
        return self.wait(job, lambda state: state.get("phase") == "derive" and state["child_alive"]
                         and Path(state["progress"]["stdout"]).stat().st_size > 0)

    def events(self):
        path = self.root / ".lab/ledger.jsonl"
        return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []

    def long_derivation(self, spawn=False):
        self.derive.write_text('''import os, subprocess, sys, time
from pathlib import Path
print("live derivation output", flush=True)
''' + ('''child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
Path(os.environ["OUT"], "descendant.pid").write_text(str(child.pid))
''' if spawn else "") + '''deadline = time.monotonic() + 60
while time.monotonic() < deadline:
    sum(range(1000))
''')

    def stubborn_descendant(self, parent_exits=False):
        child_code = '''import os, signal, time
from pathlib import Path
signal.signal(signal.SIGTERM, signal.SIG_IGN)
Path(os.environ["OUT"], "descendant.ready").write_text("ready")
time.sleep(60)
'''
        self.derive.write_text('''import json, os, subprocess, sys, time
from pathlib import Path
''' + "child = subprocess.Popen([sys.executable, '-c', " + repr(child_code) + "])\n" + '''
Path(os.environ["OUT"], "descendant.pid").write_text(str(child.pid))
while not Path(os.environ["OUT"], "descendant.ready").exists():
    time.sleep(0.01)
print("descendant is ready", flush=True)
Path(os.environ["OUT"], "result.json").write_text(json.dumps({"gap": -1}))
''' + ("" if parent_exits else "time.sleep(60)\n"))

    def test_submit_completes_real_verifier_negative_result_and_status_is_read_only(self):
        job = self.submit()["job_id"]
        result = self.wait(job)
        self.assertEqual(result["state"], "completed")
        self.assertEqual(result["scientific_status"], "rejected")
        self.assertEqual(result["progress"]["scientific_status"], "rejected")
        finished = [row for row in self.events() if row["event"] == "attempt_finished"]
        self.assertEqual(len(finished), 1)
        self.assertEqual(finished[0]["status"], "rejected")
        directory = self.root / ".lab/jobs" / job
        before = (directory / "state.json").read_bytes()
        inspected = json.loads(self.command("status", job).stdout)
        self.assertEqual(inspected["state"], "completed")
        self.assertEqual((directory / "state.json").read_bytes(), before)
        self.assertIn("derivation output is visible", (self.root / ".lab/runs/exp-0001/derive.stdout.log").read_text())
        self.assertTrue((directory / "request.json").exists())
        self.assertTrue((directory / "events.jsonl").exists())
        replay = self.command("_job-run", job, ok=False)
        self.assertNotEqual(replay.returncode, 0)
        self.assertIn("instead of replaying", replay.stderr)
        self.assertEqual(len([row for row in self.events() if row["event"] == "attempt_started"]), 1)
        self.assertEqual((directory / "state.json").read_bytes(), before)

    def test_code_failure_is_an_operational_failure_not_a_negative_result(self):
        self.derive.write_text("raise RuntimeError('fixture failure')\n")
        result = self.wait(self.submit()["job_id"])
        self.assertEqual(result["state"], "failed")
        self.assertEqual(result["scientific_status"], "crashed")
        self.assertIn("fixture failure", Path(result["progress"]["stderr"]).read_text())
        finished = [row for row in self.events() if row["event"] == "attempt_finished"]
        self.assertEqual(finished[0]["status"], "crashed")

    def test_live_progress_and_lock_prevent_overlapping_jobs_and_manual_runs(self):
        self.long_derivation()
        job = self.submit()["job_id"]
        running = self.started(job)
        self.assertEqual(running["progress"]["timeout_s"], 18000)
        self.assertIn("live derivation output", Path(running["progress"]["stdout"]).read_text())
        for operation in ("submit", "run"):
            result = self.command(operation, "experiments/one", ok=False)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("another lab process", result.stderr)
        listing = json.loads(self.command("status").stdout)
        self.assertEqual(len(listing["active_attempts"]), 1)
        self.assertEqual(len([row for row in self.events() if row["event"] == "attempt_started"]), 1)
        cancelled = json.loads(self.command("cancel", job).stdout)
        self.assertEqual(cancelled["state"], "cancelled")
        self.assertFalse(cancelled["worker_alive"])
        self.assertFalse(cancelled["child_alive"])

    def test_cancellation_stops_descendant_processes_and_records_no_verdict(self):
        self.long_derivation(spawn=True)
        job = self.submit()["job_id"]
        self.started(job)
        pid_file = self.root / ".lab/runs/exp-0001/out/descendant.pid"
        deadline = time.monotonic() + 3
        while not pid_file.exists() and time.monotonic() < deadline:
            time.sleep(0.02)
        descendant = lab_jobs.process_identity(int(pid_file.read_text()))
        self.assertTrue(lab_jobs.is_alive(descendant))
        self.command("cancel", job)
        self.assertFalse(lab_jobs.is_alive(descendant))
        finished = [row for row in self.events() if row["event"] == "attempt_finished"]
        self.assertEqual(finished[0]["status"], "crashed")
        self.assertEqual(finished[0]["result"]["error"], "execution cancelled")

    def test_orphaned_stage_retains_project_lock_and_can_be_cancelled(self):
        self.long_derivation()
        job = self.submit()["job_id"]
        running = self.started(job)
        os.kill(running["worker"]["pid"], signal.SIGKILL)
        orphan = self.wait(job, lambda state: state["state"] == "orphaned")
        self.assertTrue(orphan["child_alive"])
        denied = self.command("run", "experiments/one", ok=False)
        self.assertIn("another lab process", denied.stderr)
        self.command("cancel", job)
        self.assertFalse(lab_jobs.is_alive(running["child"]))
        lab.configure_project(self.root)
        with lab.project_lock():
            pass

    def test_normal_stage_exit_stops_term_ignoring_descendants_before_verification(self):
        self.stubborn_descendant(parent_exits=True)
        result = self.wait(self.submit()["job_id"])
        self.assertEqual(result["state"], "completed")
        self.assertEqual(result["scientific_status"], "rejected")
        pid = int((self.root / ".lab/runs/exp-0001/out/descendant.pid").read_text())
        self.assertIsNone(lab_jobs.process_identity(pid))
        self.assertIn(pid, result["progress"]["terminated_processes"])

    def test_orphan_cancel_kills_term_ignoring_descendant_after_stage_leader_exits(self):
        self.stubborn_descendant()
        job = self.submit()["job_id"]
        running = self.started(job)
        descendant_pid = int((self.root / ".lab/runs/exp-0001/out/descendant.pid").read_text())
        descendant = lab_jobs.process_identity(descendant_pid)
        self.assertTrue(lab_jobs.is_alive(descendant))
        os.kill(running["worker"]["pid"], signal.SIGKILL)
        self.wait(job, lambda state: state["state"] == "orphaned")
        self.command("cancel", job)
        self.assertFalse(lab_jobs.is_alive(running["child"]))
        self.assertFalse(lab_jobs.is_alive(descendant))
        lab.configure_project(self.root)
        with lab.project_lock():
            pass

    def test_foreground_timeout_terminates_stage_and_preserves_live_logs(self):
        self.long_derivation(spawn=True)
        self.spec.write_text(self.spec.read_text().replace("timeout_s = 18000", "timeout_s = 0.2"))
        result = self.command("run", "experiments/one", ok=False)
        self.assertNotEqual(result.returncode, 0)
        progress = json.loads((self.root / ".lab/runs/exp-0001/progress.json").read_text())
        self.assertEqual(progress["scientific_status"], "crashed")
        self.assertIn("live derivation output", (self.root / ".lab/runs/exp-0001/derive.stdout.log").read_text())
        pid = int((self.root / ".lab/runs/exp-0001/out/descendant.pid").read_text())
        self.assertIsNone(lab_jobs.process_identity(pid))

    def test_changed_submitted_implementation_stops_before_numerical_execution(self):
        request = {"experiment": "experiments/one", "inputs": {
            str(self.derive): lab.sha256_file(self.derive)}}
        directory = lab_jobs.create_job(self.root, request)
        self.derive.write_text("raise RuntimeError('edited after submit')\n")
        result = self.command("_job-run", directory.name, ok=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("inputs changed after submission", result.stderr)
        self.assertEqual(lab_jobs.status(self.root, directory.name)["state"], "failed")
        self.assertEqual([row for row in self.events() if row["event"] == "attempt_started"], [])


if __name__ == "__main__":
    unittest.main()
