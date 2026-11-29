"""Observe long commands and stop their children on deadline or cancellation."""

import contextlib
import io
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time
import unittest

import discovery
from lab_jobs import process_identity


ROOT = Path(discovery.__file__).resolve().parent
CHILD = """import os, signal, time
from pathlib import Path
signal.signal(signal.SIGTERM, signal.SIG_IGN)
Path(__import__('sys').argv[1]).write_text(str(os.getpid()))
while True:
    time.sleep(0.05)
"""
PARENT = """import subprocess, sys, time
subprocess.Popen([sys.executable, '-c', sys.argv[1], sys.argv[2]])
print('partial stdout', flush=True)
print('stage running', file=sys.stderr, flush=True)
while True:
    time.sleep(0.05)
"""


def wait_for(predicate, timeout=5):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.02)
    raise AssertionError("fixture did not reach its observable state")


class ProcessProgressTests(unittest.TestCase):
    def test_stderr_reaches_observer_before_command_finishes(self):
        with tempfile.TemporaryDirectory() as directory:
            marker = Path(directory) / "observed"

            class Observer(io.StringIO):
                def write(self, value):
                    if "waiting for observer" in value:
                        marker.touch()
                    return super().write(value)

            script = """import sys, time
from pathlib import Path
print('waiting for observer', file=sys.stderr, flush=True)
while not Path(sys.argv[1]).exists():
    time.sleep(0.02)
print('finished after live observation', flush=True)
"""
            observer = Observer()
            with contextlib.redirect_stderr(observer):
                result = discovery.run_process([sys.executable, "-c", script, str(marker)], timeout=5)
            self.assertEqual(result.returncode, 0)
            self.assertIn("finished after live observation", result.stdout)
            self.assertIn("waiting for observer", result.stderr)

    def test_timeout_retains_logs_and_stops_child_after_leader_exits(self):
        with tempfile.TemporaryDirectory() as directory:
            pid_file = Path(directory) / "child.pid"
            with contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(subprocess.TimeoutExpired) as raised:
                    discovery.run_process([sys.executable, "-c", PARENT, CHILD, str(pid_file)], timeout=1)
            self.assertIn("partial stdout", raised.exception.stdout)
            self.assertIn("stage running", raised.exception.stderr)
            pid = int(pid_file.read_text())
            wait_for(lambda: process_identity(pid) is None)

    def test_normal_exit_does_not_leave_a_detached_child_in_its_group(self):
        with tempfile.TemporaryDirectory() as directory:
            pid_file = Path(directory) / "child.pid"
            script = """import subprocess, sys, time
from pathlib import Path
subprocess.Popen([sys.executable, '-c', sys.argv[1], sys.argv[2]])
while not Path(sys.argv[2]).exists():
    time.sleep(0.02)
print('leader complete', flush=True)
"""
            result = discovery.run_process([sys.executable, "-c", script, CHILD, str(pid_file)], timeout=5)
            self.assertEqual(result.returncode, 0)
            self.assertIn("leader complete", result.stdout)
            pid = int(pid_file.read_text())
            wait_for(lambda: process_identity(pid) is None)

    @unittest.skipUnless(sys.platform.startswith("linux"), "process identity uses Linux /proc")
    def test_signals_stop_separate_command_session_and_preserve_partial_logs(self):
        for signum in (signal.SIGINT, signal.SIGTERM):
            with self.subTest(signal=signum), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                pid_file, receipt = root / "child.pid", root / "interruption.json"
                supervisor = """import json, sys
from pathlib import Path
import discovery
try:
    discovery.run_process([sys.executable, '-c', sys.argv[1], sys.argv[2], sys.argv[3]], 60)
except BaseException as error:
    Path(sys.argv[4]).write_text(json.dumps({'kind': type(error).__name__,
        'stdout': getattr(error, 'stdout', ''), 'stderr': getattr(error, 'stderr', '')}))
    raise
"""
                process = subprocess.Popen([sys.executable, "-c", supervisor, PARENT, CHILD,
                                            str(pid_file), str(receipt)], cwd=ROOT,
                                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                child_pid = None
                try:
                    wait_for(pid_file.exists)
                    child_pid = int(pid_file.read_text())
                    os.kill(process.pid, signum)
                    process.wait(timeout=15)
                    result = json.loads(receipt.read_text())
                    self.assertEqual(result["kind"], "KeyboardInterrupt" if signum == signal.SIGINT else "SystemExit")
                    self.assertIn("partial stdout", result["stdout"])
                    self.assertIn("stage running", result["stderr"])
                    wait_for(lambda: process_identity(child_pid) is None)
                finally:
                    if process.poll() is None:
                        process.kill()
                        process.wait()
                    if child_pid and process_identity(child_pid):
                        os.kill(child_pid, signal.SIGKILL)

    def test_length_diagnostic_reports_counts_without_reasoning_text(self):
        response = {"choices": [{"finish_reason": "length", "message": {
            "content": "", "reasoning_content": "private model deliberation"}}],
            "usage": {"completion_tokens": 196608, "completion_tokens_details": {"reasoning_tokens": 196608}}}
        with self.assertRaises(discovery.IncompleteResponseError) as raised:
            discovery.ModelClient.completed_content(response)
        message = str(raised.exception)
        self.assertIn("completion_tokens=196608", message)
        self.assertIn("reasoning_tokens=196608", message)
        self.assertIn("content_chars=0", message)
        self.assertNotIn("private model deliberation", message)


if __name__ == "__main__":
    unittest.main()
