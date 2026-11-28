"""Real subprocess regressions for the reported 30.9 MB prompt / E2BIG failure.

Large visible data remain available through the declared view. A compact prompt
must not silently relabel the exposure, leak held-out rows, or trim a frozen
protocol. The deterministic DSH stand-in records bytes actually received.
"""

import errno
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from test_prior import lab, make_project, PARAGRAPH


ROOT = Path(__file__).resolve().parents[1]
LAB = ROOT / "lab"
FAKE = Path(__file__).with_name("fake_dsh.py")


class TestPromptTransport(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = make_project(self.temp.name, prior="none", corpus="", holdout=0)
        self.addCleanup(lambda: lab.configure_project(ROOT))
        self.fake = self.root / "fake_dsh.py"
        self.fake.write_text(FAKE.read_text(), encoding="utf-8")
        self.fake.chmod(0o755)
        self.receipts = self.root / "transport.jsonl"
        self.dump_log = self.root / "profile-query.log"
        self.env = {**os.environ, "DSH_BIN": str(self.fake), "DSH_PROMPT_TRANSPORT": "stdin",
                    "FAKE_PROMPT_LOG": str(self.receipts), "FAKE_DUMP_LOG": str(self.dump_log)}

    def run_lab(self, *args, ok=True, env=None):
        result = subprocess.run([sys.executable, str(LAB), "--project", str(self.root), *args],
                                cwd=self.root, capture_output=True, text=True,
                                timeout=45, env={**self.env, **(env or {})})
        if ok and result.returncode:
            self.fail(f"lab {' '.join(args[:3])} failed:\n{result.stdout}\n{result.stderr}")
        return result

    def records(self):
        return [json.loads(line) for line in self.receipts.read_text().splitlines()]

    def freeze(self):
        self.run_lab("init", "--l0", "l0")
        lab.configure_project(self.root)
        self.lock, _ = lab.verify_l0()
        self.profile = lab.problem_profile()

    def test_thirty_megabytes_of_tables_have_a_bounded_prompt_and_honest_full_exposure(self):
        # 190 CSVs reproduce the scale in the user's handoff. Records are normal
        # CSV rows, not an artificially invalid oversized CSV field.
        tables = self.root / "l0" / "tables"
        tables.mkdir()
        body = "id,value\n" + "".join(f"record-{i:04d}," + "x" * 68 + "\n" for i in range(2000))
        for index in range(190):
            (tables / f"colony-table-{index:03d}.csv").write_text(body)
        self.assertGreater(sum(p.stat().st_size for p in tables.iterdir()), 30_000_000)
        for directory, count, suffix in (("raw", 31, ".tif"), ("masks", 248, ".png"),
                                          ("graphs", 58, ".json")):
            folder = self.root / "l0" / directory
            folder.mkdir()
            for index in range(count):
                (folder / f"colony-{index:03d}{suffix}").write_bytes(
                    b'{"nodes":[],"edges":[]}' if suffix == ".json" else b"opaque microscopy fixture")
        self.freeze()
        protocol = ("FROZEN_PROTOCOL_BEGIN\n" + json.dumps({
            "statement": "An exact algorithm preserves the registered graph invariant.",
            "falsifier": "A fixed exact counterexample disproves the invariant.",
            "seed": 1729, "threshold": 0.125,
            "frozen_detail": "Do not change this experimental criterion. " * 100,
        }) + "\nFROZEN_PROTOCOL_END")
        self.run_lab("propose", "--problem", protocol, "--exposure", "full", env={
            "FAKE_VIEW_PROBE": "view/tables/colony-table-000.csv"})
        proposal = self.root / ".lab" / "proposals" / "p0001"
        prompt = (proposal / "prompt.md").read_text(encoding="utf-8")
        self.assertLessEqual(len(prompt.encode("utf-8")), lab.PROMPT_MAX_BYTES)
        self.assertLessEqual(lab.PROMPT_MAX_BYTES, 96 * 1024)
        self.assertIn(protocol, prompt)
        self.assertIn("experiment.toml", prompt)
        self.assertIn("verify.py", prompt)
        self.assertTrue((proposal / "prompt_budget.json").is_file())
        started = next(e for e in lab.events() if e["event"] == "proposal_started")
        self.assertEqual(started["exposure"], "full")
        self.assertEqual(set(started["disclosure"]), set(self.lock["files"]))
        fact = started["disclosure"]["tables/colony-table-000.csv"]
        self.assertEqual(fact["reachable"], 2000)
        self.assertGreater(fact["shown"], 0)
        self.assertLess(fact["shown"], fact["reachable"])
        self.assertEqual(lab.coverage_of(started["disclosure"], ["tables/colony-table-000.csv"]), 1)
        manifest = json.loads((proposal / "view.json").read_text())
        self.assertEqual(manifest["files"]["tables/colony-table-000.csv"]["visible"], 2000)
        receipt = self.records()[0]
        self.assertTrue(receipt["stdin_marker"])
        self.assertEqual(receipt["stdin_bytes"], len(prompt.encode("utf-8")))
        self.assertEqual(receipt["prompt_sha256"], hashlib.sha256(prompt.encode("utf-8")).hexdigest())
        self.assertLess(max(receipt["argv_bytes"]), 256)
        self.assertEqual(receipt["view_probe"]["sha256"], hashlib.sha256(body.encode()).hexdigest())
        self.assertEqual(receipt["view_probe"]["bytes"], len(body.encode()))

    def test_disclosure_budget_counts_utf8_bytes_and_only_complete_rendered_records(self):
        path = self.root / "l0" / "unicode.csv"
        huge_header = "field_" + "ž" * 10000
        giant = "漢" * 20000
        path.write_text(huge_header + ",value\n" + "oversized," + giant + "\nsmall,17\n", encoding="utf-8")
        self.freeze()
        view = self.root / "view"
        lab.materialize_split(self.lock, self.profile["split"], view, profile=self.profile)
        self.assertEqual(path.read_bytes(), (view / path.name).read_bytes())
        text, facts = lab.disclose(self.lock, "full", 5, self.profile["split"], self.profile, view,
                                   max_bytes=4096)
        self.assertLessEqual(len(text.encode("utf-8")), 4096)
        self.assertNotIn(giant, text)
        self.assertNotIn(huge_header, text)
        self.assertEqual(facts[path.name]["reachable"], 2)
        # A record must be either complete or absent; a cut prefix is not a row
        # the scientific coverage calculation may count as fully displayed.
        shown = sum(record in text.splitlines() for record in ("oversized," + giant, "small,17"))
        self.assertEqual(facts[path.name]["shown"], shown)
        self.assertEqual(lab.coverage_of(facts, [path.name]), 1)

    def test_bounded_previews_keep_holdout_values_out_of_prompt_and_view(self):
        path = self.root / "l0" / "t.csv"
        path.write_text("n,v\n" + "".join(f"DATA_SENTINEL_{i:04d},{i}\n" for i in range(400)))
        self.freeze()
        split = {**self.profile["split"], "holdout": 0.25}
        view, held = self.root / "view", self.root / "held"
        lab.materialize_split(self.lock, split, view, held, profile=self.profile)
        text, facts = lab.disclose(self.lock, "full", 5, split, self.profile, view, max_bytes=2048)
        self.assertLessEqual(len(text.encode("utf-8")), 2048)
        held_rows = (held / "t.csv").read_text().splitlines()[1:]
        self.assertGreater(len(held_rows), 0)
        for row in held_rows:
            self.assertNotIn(row.split(",")[0], text)
            self.assertNotIn(row, (view / "t.csv").read_text().splitlines())
        self.assertEqual(facts["t.csv"]["reachable"], 400 - len(held_rows))
        self.assertLess(facts["t.csv"]["shown"], facts["t.csv"]["reachable"])

    def test_large_literature_and_history_sections_are_preserved_as_named_context_files(self):
        self.freeze()
        context = self.root / "scratch" / "context"
        disclosure, _ = lab.disclose(self.lock, "blind", 5, self.profile["split"], self.profile)
        literature = "CURATED_SOURCE_BEGIN\n" + "A complete attributed statement.\n" * 15000 + "CURATED_SOURCE_END\n"
        history = "RECORDED_FAILURES_BEGIN\n" + "A recorded negative result remains negative.\n" * 12000 + "RECORDED_FAILURES_END\n"
        protocol = "FROZEN_ENDPOINT: keep threshold=0.125, seed=1729 and the original falsifier."
        with patch.object(lab, "known_brief", return_value=literature), \
                patch.object(lab, "prior_brief", return_value=history):
            prompt = lab.build_prompt(protocol, self.lock, self.profile, "blind", 5,
                                      disclosure, False, context_dir=context)
        self.assertLessEqual(len(prompt.encode("utf-8")), lab.PROMPT_MAX_BYTES)
        self.assertIn(protocol, prompt)
        receipt = json.loads((context.parent / "prompt_budget.json").read_text())
        for name, content in (("known_claims", literature), ("prior_attempts", history)):
            self.assertEqual((context / f"{name}.md").read_text(), content)
            self.assertIn(f"context/{name}.md", prompt)
            self.assertTrue(receipt["sections"][name]["truncated"])
            self.assertEqual(receipt["sections"][name]["source_sha256"],
                             hashlib.sha256(content.encode()).hexdigest())
            self.assertEqual(receipt["sections"][name]["source_bytes"], len(content.encode()))
        self.assertNotIn("CURATED_SOURCE_END", prompt)
        self.assertNotIn("RECORDED_FAILURES_END", prompt)

    def test_stdin_transport_delivers_exact_utf8_without_putting_body_in_argv(self):
        prompt = "Registered input: " + "λ漢🧪\n" * 8000 + "END_OF_PROMPT\n"
        self.assertLess(len(prompt.encode("utf-8")), 96 * 1024)
        with patch.object(lab, "DSH_BIN", str(self.fake)), patch.dict(os.environ, self.env):
            result = lab.invoke_agent("headless", prompt, self.root, 10)
        self.assertEqual(result.returncode, 0)
        receipt = self.records()[0]
        self.assertTrue(receipt["stdin_marker"])
        self.assertEqual(receipt["stdin_bytes"], len(prompt.encode("utf-8")))
        self.assertEqual(receipt["prompt_sha256"], hashlib.sha256(prompt.encode("utf-8")).hexdigest())
        self.assertLess(max(receipt["argv_bytes"]), 256)

    def test_explicit_argv_compatibility_has_the_same_prompt_budget(self):
        with patch.object(lab, "DSH_BIN", str(self.fake)), patch.dict(os.environ, {
                **self.env, "DSH_PROMPT_TRANSPORT": "argv"}):
            result = lab.invoke_agent("headless", "A short legacy-wrapper prompt.", self.root, 10)
            self.assertEqual(result.returncode, 0)
            receipt = self.records()[0]
            self.assertFalse(receipt["stdin_marker"])
            self.assertEqual(receipt["stdin_bytes"], 0)
            self.assertEqual(receipt["prompt_bytes"], len("A short legacy-wrapper prompt."))
            before = self.receipts.read_bytes()
            with self.assertRaises(lab.PromptBudgetError):
                lab.invoke_agent("headless", "x" * (lab.PROMPT_MAX_BYTES + 1), self.root, 10)
            self.assertEqual(self.receipts.read_bytes(), before)

    def test_e2big_is_reported_as_transport_size_and_not_retried(self):
        with patch.object(lab, "DSH_BIN", str(self.fake)), patch.dict(os.environ, self.env), \
                patch.object(lab.subprocess, "Popen", side_effect=OSError(errno.E2BIG, "Argument list too long")) as launch:
            with self.assertRaises(lab.AgentLaunchError) as failure:
                lab.invoke_agent("headless", "A bounded research prompt.", self.root, 10)
        self.assertEqual(failure.exception.errno, errno.E2BIG)
        self.assertIn("prompt", str(failure.exception).lower())
        self.assertNotIn("not executable", str(failure.exception).lower())
        self.assertEqual(launch.call_count, 1)

    def test_agent_timeout_stops_descendants_before_they_can_write_late_files(self):
        executable = self.root / "spawning-agent"
        child = "import time; from pathlib import Path; time.sleep(1); Path('late-result').write_text('must not survive timeout')"
        executable.write_text(
            "#!/usr/bin/env python3\n"
            "import os, subprocess, sys, time\n"
            "from pathlib import Path\n"
            "Path('parent.pid').write_text(str(os.getpid()))\n"
            f"child = subprocess.Popen([sys.executable, '-c', {child!r}])\n"
            "Path('child.pid').write_text(str(child.pid))\n"
            "print('parent-started', flush=True)\n"
            "print('parent stderr marker', file=sys.stderr, flush=True)\n"
            "time.sleep(10)\n", encoding="utf-8")
        executable.chmod(0o755)
        with patch.object(lab, "DSH_BIN", str(executable)), patch.dict(os.environ, self.env):
            with self.assertRaises(subprocess.TimeoutExpired) as failure:
                lab.invoke_agent("headless", "A bounded research task.", self.root, 0.5)
        stdout = failure.exception.output
        stderr = failure.exception.stderr
        stdout = stdout.decode() if isinstance(stdout, bytes) else stdout
        stderr = stderr.decode() if isinstance(stderr, bytes) else stderr
        self.assertIn("parent-started", stdout or "")
        self.assertIn("parent stderr marker", stderr or "")
        self.assertTrue((self.root / "child.pid").is_file())
        # Wait beyond the child's original write deadline. A direct-child-only
        # timeout cleanup would leave this observable late side effect behind.
        time.sleep(1.1)
        self.assertFalse((self.root / "late-result").exists())
        for name in ("parent.pid", "child.pid"):
            pid = int((self.root / name).read_text())
            status = Path(f"/proc/{pid}/stat")
            try:
                state = status.read_text().rsplit(")", 1)[1].split()[0]
            except FileNotFoundError:
                continue
            self.assertIn(state, ("Z", "X"), f"timed-out descendant {pid} is still running")

    def test_outer_sigterm_stops_agent_child_and_grandchild_before_late_writes(self):
        executable = self.root / "nested-agent"
        grandchild = (
            "import os, time; from pathlib import Path; "
            "Path('grandchild.pid').write_text(str(os.getpid())); "
            "time.sleep(1); Path('late-grandchild').write_text('must not survive cancellation'); "
            "time.sleep(10)"
        )
        child = (
            "import os, subprocess, sys, time; from pathlib import Path; "
            "Path('child.pid').write_text(str(os.getpid())); "
            f"subprocess.Popen([sys.executable, '-c', {grandchild!r}]); "
            "time.sleep(1); Path('late-child').write_text('must not survive cancellation'); "
            "time.sleep(10)"
        )
        executable.write_text(
            "#!/usr/bin/env python3\n"
            "import os, subprocess, sys, time\n"
            "from pathlib import Path\n"
            "Path('agent.pid').write_text(str(os.getpid()))\n"
            f"subprocess.Popen([sys.executable, '-c', {child!r}])\n"
            "time.sleep(1)\n"
            "Path('late-agent').write_text('must not survive cancellation')\n"
            "time.sleep(10)\n", encoding="utf-8")
        executable.chmod(0o755)
        wrapper = (
            "import runpy, signal, sys\n"
            "from pathlib import Path\n"
            "invoke = runpy.run_path(sys.argv[1])['invoke_agent']\n"
            "previous_handler = signal.getsignal(signal.SIGTERM)\n"
            "try:\n"
            "    invoke('headless', 'A bounded research task.', Path.cwd(), 60)\n"
            "finally:\n"
            "    Path('handler-restored').write_text(str(signal.getsignal(signal.SIGTERM) == previous_handler))\n"
        )
        # Match discovery -> lab -> DSH: the outer wrapper and agent each own
        # a separate session. Signalling the outer group cannot reach DSH alone.
        outer = subprocess.Popen(
            [sys.executable, "-c", wrapper, str(LAB)], cwd=self.root,
            env={**self.env, "DSH_BIN": str(executable)}, start_new_session=True,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        try:
            deadline = time.monotonic() + 5
            while not (self.root / "grandchild.pid").exists() and outer.poll() is None:
                if time.monotonic() >= deadline:
                    self.fail("nested agent process tree did not start")
                time.sleep(0.01)
            self.assertTrue((self.root / "grandchild.pid").is_file())
            agent_pid = int((self.root / "agent.pid").read_text())
            self.assertEqual(os.getpgid(agent_pid), agent_pid)
            self.assertNotEqual(agent_pid, outer.pid)
            os.killpg(outer.pid, signal.SIGTERM)
            stdout, stderr = outer.communicate(timeout=5)
            self.assertEqual(outer.returncode, 128 + signal.SIGTERM, stdout + stderr)
            self.assertEqual((self.root / "handler-restored").read_text(), "True")
            time.sleep(1.1)
            for role in ("agent", "child", "grandchild"):
                self.assertFalse((self.root / f"late-{role}").exists())
                pid = int((self.root / f"{role}.pid").read_text())
                try:
                    state = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0]
                except FileNotFoundError:
                    continue
                self.assertIn(state, ("Z", "X"), f"cancelled descendant {pid} is still running")
        finally:
            # The regression must also clean up when run against the old bug.
            agent_record = self.root / "agent.pid"
            groups = [outer.pid]
            if agent_record.exists():
                groups.append(int(agent_record.read_text()))
            for group in groups:
                try:
                    os.killpg(group, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            outer.communicate(timeout=5)

    def test_launch_failure_closes_the_proposal_without_recording_a_scientific_verdict(self):
        self.freeze()
        failure = lab.AgentLaunchError(errno.E2BIG, "E2BIG: prompt argument/environment size refused")
        with patch.object(lab, "DSH_BIN", str(self.fake)), \
                patch.object(lab, "profile_has_web", return_value=False), \
                patch.object(lab, "invoke_agent", side_effect=failure) as invoke:
            result = lab.run_proposal("Test the prespecified graph invariant.", "full", 5,
                                      "headless", 10, quiet=True)
        self.assertEqual(invoke.call_count, 1)
        self.assertEqual(result["status"], "invalid")
        started = [e for e in lab.events() if e["event"] == "proposal_started"]
        finished = [e for e in lab.events() if e["event"] == "proposal_finished"]
        self.assertEqual(len(started), 1)
        self.assertEqual(len(finished), 1)
        self.assertEqual(started[0]["proposal"], finished[0]["proposal"])
        self.assertEqual(finished[0]["status"], "invalid")
        self.assertEqual(finished[0]["launch_error"]["errno"], errno.E2BIG)
        self.assertFalse(any(e["event"] in ("attempt_started", "attempt_finished") for e in lab.events()))
        self.assertEqual(lab.close_orphans(max_age_s=0), [])
        proposal = self.root / ".lab" / "proposals" / started[0]["proposal"]
        receipt = json.loads((proposal / "launch_error.json").read_text())
        self.assertFalse(receipt["agent_started"])
        self.assertEqual(receipt["errno"], errno.E2BIG)
        self.assertIn("E2BIG", (proposal / "agent.log").read_text())

    def test_problem_file_preserves_utf8_and_checks_size_before_starting_dsh(self):
        self.freeze()
        question = self.root / "frozen-problem.md"
        question.write_text("FROZEN_BEGIN" + "x" * 100_000 + "FROZEN_END", encoding="utf-8")
        rejected = self.run_lab("propose", "--problem-file", str(question), "--exposure", "full", ok=False)
        self.assertNotEqual(rejected.returncode, 0)
        self.assertRegex(rejected.stderr.lower(), r"prompt.*(budget|bytes)|budget.*prompt")
        self.assertFalse(self.receipts.exists())
        self.assertFalse(self.dump_log.exists())
        self.assertFalse(any(e["event"] == "proposal_started" for e in lab.events()))
        frozen = ("FROZEN_BEGIN\nPreveri invariant glivnega grafa: λ = 0.125.\n"
                  "Keep this exact falsifier and seed=1729.\nFROZEN_END\n")
        question.write_text(frozen, encoding="utf-8")
        self.run_lab("propose", "--problem-file", str(question), "--exposure", "full")
        prompt = (self.root / ".lab" / "proposals" / "p0001" / "prompt.md").read_text(encoding="utf-8")
        self.assertIn(frozen, prompt)
        receipt = self.records()[0]
        self.assertTrue(receipt["stdin_marker"])
        self.assertLess(max(receipt["argv_bytes"]), 256)
        self.assertEqual(receipt["prompt_sha256"], hashlib.sha256(prompt.encode("utf-8")).hexdigest())

    def test_oversized_frozen_problem_is_rejected_before_any_agent_process(self):
        self.freeze()
        # This argument is legal to execve (<128KiB); the assembled model
        # prompt is larger than the declared budget and must fail in lab.
        problem = "FROZEN_BEGIN" + "x" * 100_000 + "FROZEN_END"
        result = self.run_lab("propose", "--problem", problem, "--exposure", "full", ok=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("prompt", result.stderr.lower())
        self.assertRegex(result.stderr.lower(), r"budget|bytes|limit")
        self.assertFalse(self.receipts.exists())
        self.assertFalse(self.dump_log.exists())
        self.assertFalse(any(e["event"] == "proposal_started" for e in lab.events()))

    def test_proposal_nudge_uses_the_same_stdin_transport(self):
        self.freeze()
        self.run_lab("propose", "--problem", "Test the registered paired contrast.",
                     "--exposure", "sampled", env={"FAKE_EMPTY_ONCE": str(self.root / "first-call")})
        receipts = self.records()
        self.assertEqual(len(receipts), 2)
        for receipt in receipts:
            self.assertTrue(receipt["stdin_marker"])
            self.assertEqual(receipt["stdin_bytes"], receipt["prompt_bytes"])
            self.assertLess(max(receipt["argv_bytes"]), 256)
        self.assertNotEqual(receipts[0]["prompt_sha256"], receipts[1]["prompt_sha256"])
        self.assertTrue((self.root / ".lab" / "proposals" / "p0001" / "experiment.toml").exists())

    def test_claim_review_uses_stdin_and_keeps_the_full_statement(self):
        statement = "The prespecified graph algorithm obeys the invariant. " + "v" * 60000
        with patch.object(lab, "DSH_BIN", str(self.fake)), patch.dict(os.environ, {
                **self.env, "FAKE_MODE": "review"}):
            review = lab.review_claim(statement, "A fixed counterexample falsifies the invariant.", [],
                                      "headless", timeout=10)
        self.assertEqual(review["verdict"], "contribution")
        receipt = self.records()[0]
        self.assertGreater(receipt["prompt_bytes"], len(statement))
        self.assertTrue(receipt["stdin_marker"])
        self.assertEqual(receipt["prompt_bytes"], receipt["stdin_bytes"])
        self.assertLess(max(receipt["argv_bytes"]), 256)

    def test_timed_out_review_does_not_accept_partial_contribution_json(self):
        partial = json.dumps({"verdict": "contribution", "reason": "A plausible but unfinished review."})
        stderr = "The reviewer wrote this diagnostic before the timeout."
        failure = subprocess.TimeoutExpired([str(self.fake), "--profile", "headless", "-"],
                                             timeout=1, output=partial, stderr=stderr)
        self.assertEqual(lab.parse_review(partial)["verdict"], "contribution")
        with patch.object(lab, "invoke_agent", side_effect=failure) as invoke:
            review = lab.review_claim("The graph algorithm satisfies the registered invariant.",
                                      "An exact counterexample refutes the invariant.", [],
                                      "headless", timeout=1)
        self.assertEqual(invoke.call_count, 1)
        self.assertEqual(review["verdict"], "unclear")
        self.assertFalse(review["parsed"])
        self.assertEqual(review["exit"], -1)
        self.assertIn("timed out", review["infrastructure_error"])
        self.assertEqual(review["stdout"], partial)
        self.assertEqual(review["stderr"], stderr)

    def test_claim_extraction_and_its_retry_use_stdin(self):
        (self.root / "problem.toml").write_text((self.root / "problem.toml").read_text()
            .replace('prior = "none"', 'prior = "corpus"').replace('corpus = ""', 'corpus = "papers"'))
        payload = self.root / "extraction.json"
        payload.write_text(json.dumps({"claims": [{
            "statement": "Higher degree centrality is associated with more citations in the studied fields.",
            "predicate": "centrality and citation count co-vary", "object": "coauthorship networks",
            "regime": "the four studied fields", "quote": PARAGRAPH}]}))
        self.freeze()
        self.run_lab("claims", "extract", "--max", "1", "--retries", "1", env={
            "FAKE_MODE": "extract", "FAKE_EXTRACT_PAYLOAD": str(payload),
            "FAKE_EMPTY_ONCE": str(self.root / "extract-first-call")})
        receipts = self.records()
        self.assertEqual(len(receipts), 2)
        self.assertTrue(all(r["stdin_marker"] for r in receipts))
        self.assertTrue(all(r["stdin_bytes"] == r["prompt_bytes"] for r in receipts))
        self.assertTrue(all(max(r["argv_bytes"]) < 256 for r in receipts))
        self.assertNotEqual(receipts[0]["prompt_sha256"], receipts[1]["prompt_sha256"])
        self.assertEqual(len(lab.known_claims()), 1)


if __name__ == "__main__":
    unittest.main()
