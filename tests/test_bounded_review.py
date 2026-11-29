"""Narrow review requests through actual HTTP and durable ModelClient receipts.

Answers are scripted. These tests check complete coverage, checkpoint reuse and
veto behavior; they do not establish that a model can assess scientific code.
"""

from collections import Counter
import copy
import hashlib
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

import discovery_review as bounded
import test_discovery_recovery as recovery


discovery = recovery.discovery


def section(prompt, heading):
    text = prompt.split(heading, 1)[1].lstrip()
    if heading == "# Complete named sources\n" and text.startswith("## Source "):
        result = {}
        for block in text.split("## Source ")[1:]:
            key, rest = block.split("\n", 1)
            metadata, end = json.JSONDecoder().raw_decode(rest)
            lines = []
            for line in rest[end:].lstrip("\n").splitlines():
                if len(line) >= 9 and line[:6].isdigit() and line[6:9] == " | ":
                    lines.append(line[9:])
                else:
                    break
            if key != "spec":
                result[key] = {"content": "\n".join(lines) + ("\n" if metadata["final_newline"] else ""),
                               "sha256": metadata["sha256"]}
        return result
    return json.JSONDecoder().raw_decode(text)[0]


def answer(task, sources):
    source_file = task["sources"][0]
    excerpt = sources[source_file]["content"].splitlines()[0]
    evidence = {"source_file": source_file, "source_excerpt": excerpt, "source_line": 1,
                "justification": "This fixture supplies an exact current-source reference for the named obligation."}
    return {
        "checks": [{"check_id": row["id"], "status": "satisfied", **evidence} for row in task["checks"]],
        "findings": [],
        "carried_finding_checks": [{"finding_id": row["id"], "status": "resolved", **evidence}
                                   for row in task["carried"]],
        "more_findings": False,
        "reason": "The scripted response accounts for every assigned obligation and carried finding.",
    }


def blocker(task, sources, description="The registered input selector is not used by the indicated operation."):
    source_file = task["sources"][0]
    return {"category": "protocol_mismatches", "description": description,
            "source_file": source_file, "source_excerpt": sources[source_file]["content"].splitlines()[0],
            "source_line": 1}


class Endpoint:
    def __init__(self, hook=None):
        self.hook = hook
        self.lock = threading.Lock()
        self.requests, self.errors = [], []
        self.counts = Counter()
        self.active = self.max_active = 0

    def begin(self, body):
        prompt = body["messages"][1]["content"][0]["text"]
        task = section(prompt, "# Assigned work\n")
        sources = section(prompt, "# Complete named sources\n")
        name = task["role"] + "_" + task["name"]
        with self.lock:
            ordinal = self.counts[name]
            self.counts[name] += 1
            self.active += 1
            self.max_active = max(self.max_active, self.active)
            self.requests.append({"name": name, "task": task, "sources": sources,
                                  "prompt": prompt, "body": body, "ordinal": ordinal})
        reply = {"answer": answer(task, sources)}
        if self.hook:
            self.hook(task, sources, ordinal, reply)
        return name, ordinal, reply

    def finish(self):
        with self.lock:
            self.active -= 1


class TestBoundedReview(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.proposal = self.root / "proposal"
        self.proposal.mkdir()
        (self.proposal / "derive.py").write_text("def derive(values):\n    return sum(values)\n")
        (self.proposal / "verify.py").write_text("import math\ndef verify(values):\n    return math.fsum(values)\n")
        self.spec = {"code": "derive.py", "verifier": "verify.py",
                     "params": {"seed": 1729}, "decision": {"metric": "gap", "operator": "gt", "threshold": 0}}
        hypothesis = {"id": "H1", "statement": "The registered arithmetic comparison uses its fixed baseline."}
        self.record = {"round": "r-fixture", "selected_hypothesis": hypothesis,
                       "protocol_sha256": bounded.digest(hypothesis),
                       "implementation_review_policy": copy.deepcopy(bounded.DEFAULT_POLICY)}
        self.round_dir = self.root / "round"

    def client(self, url, **overrides):
        config = {"base_url": url, "name": "bounded-review-fixture", "api_key_env": "",
                  "max_parallel": 3, "timeout_s": 2, "max_tokens": 4096, "temperature": 0.2,
                  "schema_retries": 0, "http_retries": 0, "stream": False,
                  "image_derived_graphs": False, **overrides}
        return discovery.ModelClient(config, self.round_dir / "calls")

    def review(self, client, previous=None):
        return bounded.review(client, self.proposal, self.spec, self.record, previous_reviews=previous)

    def previous(self, count):
        return [{"reason": "DO_NOT_COPY_THE_FULL_REVIEW_HISTORY", "carried_findings": [
            {"id": f"F{index + 1}", "role": bounded.ROLES[index % 3],
             "category": "correctness_risks",
             "description": f"Original concrete finding {index + 1} must receive an explicit disposition."}
            for index in range(count)]}]

    def test_six_core_tasks_use_complete_sources_and_three_concurrent_slots(self):
        state = Endpoint()
        with recovery.scripted_endpoint(state) as url:
            result = self.review(self.client(url))
        self.assertEqual(result["verdict"], "aligned")
        self.assertEqual(result["tasks_completed"], 6)
        self.assertEqual(state.max_active, 3)
        self.assertEqual(state.errors, [])
        self.assertEqual(len(state.requests), 6)
        for request in state.requests:
            self.assertEqual(len(request["task"]["checks"]), 2)
            for key, source in request["sources"].items():
                raw = (self.proposal / self.spec[key]).read_bytes()
                self.assertEqual(source, {"content": raw.decode(), "sha256": hashlib.sha256(raw).hexdigest()})
            evidence = section(request["prompt"], "# Frozen evidence\n")
            self.assertEqual(evidence["hypothesis"], self.record["selected_hypothesis"])
            self.assertEqual(evidence["spec"], self.spec)

    def test_all_sixty_four_carried_findings_are_reviewed_without_history_dump(self):
        state = Endpoint()
        previous = self.previous(64)
        with recovery.scripted_endpoint(state) as url:
            result = self.review(self.client(url), previous)
        self.assertEqual(result["verdict"], "aligned")
        self.assertEqual(result["carried_findings"], previous[0]["carried_findings"])
        dispositions = [item for role in result["reviews"].values() for item in role["carried_finding_checks"]]
        self.assertEqual(Counter(row["finding_id"] for row in dispositions),
                         Counter(row["id"] for row in previous[0]["carried_findings"]))
        self.assertEqual(len(state.requests), 28)
        for request in state.requests:
            task = request["task"]
            self.assertLessEqual(len(task["carried"]), 3)
            self.assertTrue(all(row["role"] == task["role"] for row in task["carried"]))
            self.assertNotIn("DO_NOT_COPY_THE_FULL_REVIEW_HISTORY", request["prompt"])

    def test_numbered_spec_can_be_cited_when_its_canonical_form_exceeds_excerpt_limit(self):
        self.spec["notes"] = "The complete registered context is retained. " * 80
        rendered = json.dumps(self.spec, ensure_ascii=False, sort_keys=True, allow_nan=False, indent=2)
        line_number, quoted = next((index, line) for index, line in enumerate(rendered.splitlines(), 1)
                                   if '"operator": "gt"' in line)
        self.assertGreater(len(bounded.canonical(self.spec)), 1500)

        def hook(task, sources, ordinal, reply):
            if task["role"] == "implementation_reviewer" and task["name"] == "decision":
                reply["answer"]["checks"][0].update(source_file="spec", source_excerpt=quoted,
                                                    source_line=line_number)
        state = Endpoint(hook)
        with recovery.scripted_endpoint(state) as url:
            result = self.review(self.client(url))
        self.assertEqual(result["verdict"], "aligned")
        request = next(row for row in state.requests if row["name"] == "implementation_reviewer_decision")
        self.assertIn(f"{line_number:06d} | {quoted}", request["prompt"])
        evidence = discovery.read_json(self.round_dir / "calls/implementation_reviewer_r00_decision.evidence.json")
        citation = next(row for row in evidence["matches"] if row["source_file"] == "spec")
        self.assertEqual(citation["source_line_start"], line_number)
        self.assertEqual(citation["raw_excerpt"], quoted)
        self.assertEqual(citation["source_sha256"], hashlib.sha256(rendered.encode()).hexdigest())

    def test_one_task_blocker_cannot_be_outvoted(self):
        def hook(task, sources, ordinal, reply):
            if task["role"] == "algorithm_reviewer" and task["name"] == "derivation":
                reply["answer"]["checks"][0]["status"] = "defect"
                reply["answer"]["findings"] = [blocker(task, sources)]
        state = Endpoint(hook)
        with recovery.scripted_endpoint(state) as url:
            result = self.review(self.client(url))
        self.assertEqual(result["verdict"], "revise")
        self.assertEqual(len(result["carried_findings"]), 1)
        self.assertEqual(result["carried_findings"][0]["role"], "algorithm_reviewer")
        self.assertTrue(result["protocol_mismatches"])

    def test_foreign_excerpt_or_omitted_carried_id_cannot_complete_review(self):
        for fault in ("excerpt", "omitted_id"):
            with self.subTest(fault=fault):
                self.round_dir = self.root / fault
                def hook(task, sources, ordinal, reply):
                    if fault == "excerpt" and task["name"] == "inputs":
                        reply["answer"]["checks"][0]["source_excerpt"] = "THIS_OPERATION_IS_NOT_IN_THE_SOURCE"
                    elif fault == "omitted_id" and task["carried"]:
                        reply["answer"]["carried_finding_checks"] = []
                state = Endpoint(hook)
                with recovery.scripted_endpoint(state) as url:
                    with self.assertRaises(bounded.ReviewIncomplete) as caught:
                        self.review(self.client(url, task_continuation_limit=0), self.previous(1))
                self.assertFalse(caught.exception.progress["complete"])
                self.assertTrue(caught.exception.progress["failed_tasks"])

    def test_completed_length_splits_only_that_scope_and_reuses_checkpoints(self):
        def hook(task, sources, ordinal, reply):
            if task["name"] == "inputs":
                reply["finish_reason"] = "length"
        state = Endpoint(hook)
        with recovery.scripted_endpoint(state) as url:
            client = self.client(url)
            first = self.review(client)
            before = dict(state.counts)
            second = self.review(client)
            self.assertEqual(state.counts, before)
        self.assertEqual(first, second)
        self.assertEqual(first["verdict"], "aligned")
        self.assertEqual(first["tasks_split"], 1)
        self.assertEqual(first["tasks_completed"], 7)
        self.assertEqual(len(state.requests), 8)
        children = [row for row in state.requests if "_part_" in row["task"]["name"]]
        self.assertEqual(len(children), 2)
        self.assertTrue(all(len(row["task"]["checks"]) == 1 for row in children))
        self.assertTrue(all(count == 1 for count in state.counts.values()))

    def test_parent_blocker_survives_split_and_changed_parent_checkpoint_is_refused(self):
        description = "A parent task found a real blocker that must survive narrower follow-up tasks."
        def hook(task, sources, ordinal, reply):
            if task["name"] == "inputs":
                reply["answer"]["findings"] = [blocker(task, sources, description)]
                reply["answer"]["more_findings"] = True
        state = Endpoint(hook)
        with recovery.scripted_endpoint(state) as url:
            client = self.client(url)
            result = self.review(client)
            self.assertEqual(result["verdict"], "revise")
            self.assertIn(description, result["reviews"]["implementation_reviewer"]["protocol_mismatches"])
            path = self.round_dir / "implementation_tasks_00/implementation_reviewer_r00_inputs.json"
            original = path.read_bytes()
            output = json.loads(original)
            output["findings"] = []
            path.write_text(json.dumps(output))
            calls = len(state.requests)
            with self.assertRaises(bounded.ReviewIncomplete):
                self.review(client)
            self.assertEqual(len(state.requests), calls)
            path.write_bytes(original)
            path.unlink()
            restored = self.review(client)
            self.assertEqual(restored, result)
            self.assertEqual(path.read_bytes(), original)
            self.assertEqual(len(state.requests), calls)

    def test_ambiguous_timeout_does_not_split_or_start_another_wave(self):
        def hook(task, sources, ordinal, reply):
            if task["name"] == "inputs":
                reply["delay_s"] = 0.3
        state = Endpoint(hook)
        with recovery.scripted_endpoint(state) as url:
            with self.assertRaises(bounded.ReviewIncomplete) as caught:
                self.review(self.client(url, timeout_s=0.08))
        self.assertEqual(len(state.requests), 3)
        self.assertEqual(caught.exception.progress["split_tasks"], [])
        self.assertEqual(len(caught.exception.progress["accepted_tasks"]), 2)
        self.assertEqual(len(caught.exception.progress["queued_tasks"]), 3)
        self.assertEqual(list(self.round_dir.glob("implementation_tasks_00/*.split.json")), [])

    def test_explicit_zero_continuation_allowance_pauses_after_atomic_length(self):
        def hook(task, sources, ordinal, reply):
            if task["name"].startswith("inputs"):
                reply["finish_reason"] = "length"
        state = Endpoint(hook)
        with recovery.scripted_endpoint(state) as url:
            with self.assertRaises(bounded.ReviewIncomplete) as caught:
                self.review(self.client(url, task_continuation_limit=0))
        self.assertEqual(len(state.requests), 8)
        self.assertEqual(len(caught.exception.progress["split_tasks"]), 1)
        self.assertEqual(len(caught.exception.progress["failed_tasks"]), 2)
        self.assertTrue(all(count == 1 for count in state.counts.values()))

    def test_old_length_response_does_not_reclassify_a_current_checkpoint_failure(self):
        def hook(task, sources, ordinal, reply):
            if task["name"] == "inputs":
                reply["finish_reason"] = "length"
        state = Endpoint(hook)
        save = bounded.save_exact
        def interrupted_save(path, value):
            if Path(path).name == "implementation_reviewer_r00_inputs.split.json":
                raise OSError("simulated interruption before the split receipt was written")
            return save(path, value)
        with recovery.scripted_endpoint(state) as url:
            client = self.client(url)
            with patch.object(bounded, "save_exact", interrupted_save):
                with self.assertRaises(bounded.ReviewIncomplete):
                    self.review(client)
            calls = len(state.requests)
            request = self.round_dir / "calls/implementation_reviewer_r00_inputs.request.json"
            changed = json.loads(request.read_text())
            changed["endpoint"] = "https://changed.invalid/v1/chat/completions"
            request.write_text(json.dumps(changed))
            with self.assertRaises(bounded.ReviewIncomplete):
                self.review(client)
            self.assertEqual(len(state.requests), calls)
            self.assertEqual(list(self.round_dir.glob("implementation_tasks_00/*.split.json")), [])

    def test_task_and_registry_limits_do_not_drop_unreviewed_obligations(self):
        state = Endpoint()
        with recovery.scripted_endpoint(state) as url:
            client = self.client(url)
            self.record["implementation_review_policy"]["max_findings"] = 12
            with self.assertRaises(bounded.ReviewIncomplete):
                self.review(client, self.previous(13))
            self.assertEqual(len(state.requests), 0)
            self.record["implementation_review_policy"].update(max_findings=128, max_tasks=6)
            with self.assertRaises(bounded.ReviewIncomplete) as caught:
                self.review(client, self.previous(64))
            self.assertEqual(len(state.requests), 6)
            self.assertIn("task_budget", caught.exception.progress["failed_tasks"])
            self.assertEqual(len(caught.exception.progress["queued_tasks"]), 22)

    def test_bounded_reason_schema_repairs_preserve_all_valid_check_decisions(self):
        def hook(task, sources, ordinal, reply):
            if task["name"] == "inputs":
                if ordinal == 0:
                    reply["answer"]["reason"] = "Repeated reasoning. " * 100
                else:
                    reply["answer"]["checks"].reverse()
        state = Endpoint(hook)
        with recovery.scripted_endpoint(state) as url:
            result = self.review(self.client(url, schema_retries=1))
        self.assertEqual(result["verdict"], "aligned")
        self.assertEqual(state.counts["implementation_reviewer_inputs"], 2)
        self.assertEqual(len(state.requests), 7)

    def test_changed_source_cannot_reuse_an_existing_review_plan(self):
        state = Endpoint()
        with recovery.scripted_endpoint(state) as url:
            client = self.client(url)
            self.review(client)
            calls = len(state.requests)
            with (self.proposal / "derive.py").open("a") as handle:
                handle.write("# later source mutation\n")
            with self.assertRaisesRegex(ValueError, "checkpoint changed"):
                self.review(client)
            self.assertEqual(len(state.requests), calls)


if __name__ == "__main__":
    unittest.main()
