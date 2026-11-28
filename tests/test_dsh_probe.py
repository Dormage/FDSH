"""The real DSH launch check does not need an admissible research hypothesis."""

import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tools" / "check_dsh.py"
SPEC = importlib.util.spec_from_file_location("dsh_probe_test_subject", SCRIPT)
probe = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(probe)


AGENT = '''#!/usr/bin/env python3
import hashlib
import json
import os
from pathlib import Path
import sys
import time

assert sys.argv[1:] == ["--profile", "headless", "-"]
prompt = sys.stdin.read()
payload = json.loads(prompt.rsplit("\\n\\n", 1)[-1])
with Path(os.environ["PROBE_CALL_LOG"]).open("a") as handle:
    handle.write(json.dumps({"args": sys.argv[1:], "prompt": prompt,
                             "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest(),
                             "cwd": str(Path.cwd()), "initial_files": sorted(p.name for p in Path.cwd().iterdir())}) + "\\n")
mode = os.environ.get("PROBE_MODE", "success")
if mode == "stdout_only":
    print(payload["utf8_text"], end="")
elif mode == "wrong_content":
    Path(payload["file"]).write_bytes(b"wrong output\\xff")
elif mode == "symlink":
    Path(payload["file"]).symlink_to(os.environ["PROBE_PRIVATE_FILE"])
elif mode == "oversized":
    Path(payload["file"]).write_bytes(b"x" * 10000)
elif mode == "timeout":
    print("diagnostic started", flush=True)
    print("partial stderr", file=sys.stderr, flush=True)
    time.sleep(10)
else:
    Path(payload["file"]).write_text(payload["utf8_text"], encoding="utf-8")
    print("wrote diagnostic file")
    print(os.environ["FDSH_PROBE_TEST_SECRET"], file=sys.stderr)
    if mode == "nonzero_exit":
        raise SystemExit(12)
'''


class TestDSHProbe(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.project = self.root / "study"
        (self.project / "l0").mkdir(parents=True)
        (self.project / ".lab").mkdir()
        self.private = self.project / "l0/private.bin"
        self.private.write_bytes(b"unsupplied study data; never read for this diagnostic")
        self.ledger = self.project / ".lab/ledger.jsonl"
        self.ledger.write_text('{"event":"unchanged_existing_study_event"}\n')
        self.config = self.project / "discovery.toml"
        self.config.write_text(
            '[model]\nbase_url = "http://probe.invalid/' + self.root.name + '"\n'
            'name = "probe-test-model"\napi_key_env = "FDSH_PROBE_TEST_SECRET"\n'
            'max_parallel = 1\ntimeout_s = 1\n', encoding="utf-8")
        self.agent = self.root / "dsh"
        self.agent.write_text(AGENT, encoding="utf-8")
        self.agent.chmod(0o755)
        self.calls = self.root / "calls.jsonl"
        self.secret = "diagnostic-secret-must-not-be-logged"
        self.env = {**os.environ, "DSH_BIN": str(self.agent), "DSH_PROMPT_TRANSPORT": "stdin",
                    "PROBE_CALL_LOG": str(self.calls), "PROBE_PRIVATE_FILE": str(self.private),
                    "FDSH_PROBE_TEST_SECRET": self.secret}
        self.original_ledger = self.ledger.read_bytes()
        self.original_data = self.private.read_bytes()

    def run_probe(self, mode="success", timeout=3, binary=None):
        env = {**self.env, "PROBE_MODE": mode}
        if binary is not None:
            env["DSH_BIN"] = str(binary)
        process = subprocess.run([sys.executable, str(SCRIPT), "--project", str(self.project),
                                  "--timeout", str(timeout)], env=env,
                                 capture_output=True, text=True, timeout=10)
        directories = sorted((self.project / ".discovery/probes").glob("*"))
        self.assertEqual(len(directories), 1, process.stdout + process.stderr)
        directory = directories[0]
        result = json.loads((directory / "result.json").read_text())
        self.assertEqual(self.ledger.read_bytes(), self.original_ledger)
        self.assertEqual(self.private.read_bytes(), self.original_data)
        self.assertFalse((self.project / ".discovery/rounds").exists())
        self.assertFalse((self.project / ".lab/proposals").exists())
        self.assertFalse((self.project / "experiments").exists())
        self.assertEqual(result["status"], "diagnostic_not_science")
        return process, directory, result

    def test_exact_utf8_file_proves_one_real_stdin_launch_without_a_scientific_trial(self):
        process, directory, result = self.run_probe()
        self.assertEqual(process.returncode, 0, process.stdout + process.stderr)
        self.assertTrue(result["passed"])
        self.assertTrue(result["agent_started"])
        self.assertEqual(result["dsh_launch_attempts"], 1)
        calls = [json.loads(line) for line in self.calls.read_text().splitlines()]
        self.assertEqual(len(calls), 1)
        call = calls[0]
        self.assertEqual(call["args"], ["--profile", "headless", "-"])
        self.assertEqual(call["initial_files"], [])
        self.assertFalse(Path(call["cwd"]).is_relative_to(self.project))
        self.assertFalse(Path(call["cwd"]).exists())
        self.assertNotIn(str(self.project), call["prompt"])
        expected = json.loads(call["prompt"].rsplit("\n\n", 1)[-1])["utf8_text"].encode("utf-8")
        self.assertEqual((directory / "reply.txt").read_bytes(), expected)
        self.assertEqual(result["expected_reply_sha256"], hashlib.sha256(expected).hexdigest())
        receipt = json.loads((directory / "input.json").read_text())
        self.assertEqual(receipt["transport"], "stdin")
        self.assertEqual(receipt["sha256"], call["prompt_sha256"])
        self.assertEqual(receipt["utf8_bytes"], len(call["prompt"].encode()))
        self.assertIn("[REDACTED]", (directory / "agent.log").read_text())
        for path in directory.iterdir():
            self.assertNotIn(self.secret.encode(), path.read_bytes())

    def test_a_stdout_answer_is_not_a_successful_tool_write(self):
        process, directory, result = self.run_probe("stdout_only")
        self.assertEqual(process.returncode, 1)
        self.assertFalse(result["passed"])
        self.assertEqual(result["reply_status"], "missing")
        self.assertFalse((directory / "reply.txt").exists())
        self.assertEqual(len(self.calls.read_text().splitlines()), 1)

    def test_wrong_bytes_are_a_failed_diagnostic(self):
        process, directory, result = self.run_probe("wrong_content")
        self.assertEqual(process.returncode, 1)
        self.assertFalse(result["passed"])
        self.assertEqual(result["reply_status"], "wrong_content")
        self.assertFalse((directory / "reply.txt").exists())

    def test_symlink_is_not_followed_into_unsupplied_study_data(self):
        process, directory, result = self.run_probe("symlink")
        self.assertEqual(process.returncode, 1)
        self.assertFalse(result["passed"])
        self.assertEqual(result["reply_status"], "not_a_regular_file")
        self.assertFalse((directory / "reply.txt").exists())
        self.assertNotIn(self.original_data, (directory / "agent.log").read_bytes())

    def test_unexpected_large_output_has_bounded_inspection(self):
        process, directory, result = self.run_probe("oversized")
        self.assertEqual(process.returncode, 1)
        self.assertFalse(result["passed"])
        self.assertTrue(result["reply"]["truncated"])
        self.assertEqual(result["reply"]["inspected_bytes"], 4096)
        self.assertFalse((directory / "reply.txt").exists())

    def test_nonzero_agent_exit_is_not_hidden_by_a_correct_file(self):
        process, _, result = self.run_probe("nonzero_exit")
        self.assertEqual(process.returncode, 1)
        self.assertFalse(result["passed"])
        self.assertTrue(result["reply_matches"])
        self.assertEqual(result["agent_exit"], 12)

    def test_missing_executable_records_prelaunch_failure_without_retry(self):
        process, directory, result = self.run_probe(binary=self.root / "missing-dsh")
        self.assertEqual(process.returncode, 1)
        self.assertFalse(result["agent_started"])
        self.assertEqual(result["dsh_launch_attempts"], 1)
        self.assertEqual(result["outcome"], "infrastructure_error")
        self.assertEqual(result["error_type"], "AgentLaunchError")
        self.assertFalse(self.calls.exists())
        self.assertIn("missing", (directory / "agent.log").read_text())

    def test_timeout_preserves_partial_output_and_does_not_retry(self):
        process, directory, result = self.run_probe("timeout", timeout=1)
        self.assertEqual(process.returncode, 1)
        self.assertFalse(result["passed"])
        self.assertTrue(result["agent_started"])
        self.assertEqual(result["outcome"], "timeout")
        log = (directory / "agent.log").read_text()
        self.assertIn("diagnostic started", log)
        self.assertIn("partial stderr", log)
        self.assertEqual(len(self.calls.read_text().splitlines()), 1)

    def test_probe_uses_the_shared_endpoint_slot_before_launching(self):
        config = probe.discovery.model_config(self.config)
        with probe.discovery.endpoint_slot(config):
            process, _, result = self.run_probe()
        self.assertEqual(process.returncode, 1)
        self.assertFalse(result["passed"])
        self.assertEqual(result["dsh_launch_attempts"], 0)
        self.assertIn("inference slot", result["error"])
        self.assertFalse(self.calls.exists())


if __name__ == "__main__":
    unittest.main()
