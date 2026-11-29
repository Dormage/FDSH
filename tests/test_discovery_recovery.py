"""Regression fixtures for the failed 31-colony discovery handoff.

Requests go through a real local HTTP endpoint. Scripted replies describe plans;
none is evidence of a biological result. Recovery must retain failed attempts,
ask the model for a complete contract, and reuse only validated checkpoints.
"""

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import contextlib
import copy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parent.parent
FIXTURE_SPEC = importlib.util.spec_from_file_location(
    "discovery_recovery_fixtures", ROOT / "tests/test_discovery.py")
fixtures = importlib.util.module_from_spec(FIXTURE_SPEC)
FIXTURE_SPEC.loader.exec_module(fixtures)
discovery = fixtures.discovery


def proposed(count=1):
    hypotheses = []
    for index in range(count):
        hyp = fixtures.hypothesis()
        hyp.update(id=f"H{index + 1}", uses_images=False, data_scope="synthetic_only")
        hypotheses.append(hyp)
    return {"hypotheses": hypotheses, "abstain_reason": ""}


def adjudicated(count=1):
    return {
        "candidates": [
            {"hypothesis_id": f"H{index + 1}",
             "decision": "advance" if index == 0 else "reject",
             "reasons": ["Test the registered comparison first." if index == 0 else
                         "This alternative does not yet resolve the measurement uncertainty."],
             "missing_controls": []}
            for index in range(count)],
        "next_experiment": "H1", "stop_reason": "",
    }


class ScriptedEndpoint:
    """One finite response script per role; the final response may repeat.

    Only first calls rendezvous. A schema repair does not wait for already
    successful roles, as the endpoint used in older happy-path tests does.
    """

    def __init__(self, scripts=None, count=1):
        self.scripts = scripts or {}
        self.defaults = {
            "proposer": proposed(count), "skeptic": fixtures.audit(),
            "measurement": fixtures.audit(), "adjudicator": adjudicated(count),
            "probe": {"acknowledged": True},
        }
        self.role_decoder = fixtures.EndpointState()
        self.requests = []
        self.counts = Counter()
        self.active = 0
        self.max_active = 0
        self.lock = threading.Lock()
        self.initial_barrier = threading.Barrier(3, timeout=5)
        self.errors = []
        self.quiescent = threading.Event()
        self.quiescent.set()

    def begin(self, body):
        role = self.role_decoder.role(body)
        if role == "probe":
            # A repair may wrap the original task in additional headings.
            prompt = body["messages"][1]["content"][0]["text"]
            for marker, candidate in (("Propose at most", "proposer"),
                                      ("Audit whether", "skeptic"),
                                      ("No image evidence", "measurement"),
                                      ("Review the hypotheses", "adjudicator")):
                if marker in prompt:
                    role = candidate
                    break
        with self.lock:
            ordinal = self.counts[role]
            self.counts[role] += 1
            self.active += 1
            self.quiescent.clear()
            self.max_active = max(self.max_active, self.active)
            self.requests.append({"role": role, "body": body, "ordinal": ordinal})
        script = self.scripts.get(role)
        reply = copy.deepcopy(script[min(ordinal, len(script) - 1)] if script else
                              {"answer": self.defaults[role]})
        return role, ordinal, reply

    def finish(self):
        with self.lock:
            self.active -= 1
            if self.active == 0:
                self.quiescent.set()


@contextlib.contextmanager
def scripted_endpoint(state):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def do_POST(self):
            try:
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                role, ordinal, reply = state.begin(body)
            except Exception as exc:
                with state.lock:
                    state.errors.append(repr(exc))
                self.send_error(500)
                return
            try:
                if ordinal == 0 and role in ("proposer", "skeptic", "measurement"):
                    state.initial_barrier.wait()
                # A short actual overlap makes the concurrency assertion useful;
                # only the timeout fixture deliberately holds a call past 1 s.
                time.sleep(reply.get("delay_s", 0.02))
                message = {"content": reply.get("content", json.dumps(reply.get("answer")))}
                if "refusal" in reply:
                    message["refusal"] = reply["refusal"]
                if "reasoning_content" in reply:
                    message["reasoning_content"] = reply["reasoning_content"]
                envelope = {"choices": [{"finish_reason": reply.get("finish_reason", "stop"),
                                          "message": message}]}
                raw = json.dumps(envelope).encode()
                self.send_response(reply.get("status", 200))
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
            except (BrokenPipeError, ConnectionResetError):
                # Expected when the timeout fixture closes its client socket.
                pass
            except Exception as exc:
                with state.lock:
                    state.errors.append(repr(exc))
                self.send_error(500)
            finally:
                state.finish()

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}/v1"
    finally:
        server.shutdown()
        thread.join(timeout=5)
        server.server_close()


class TestDiscoveryRecovery(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.project = discovery.bootstrap(self.root / "project")

    def config(self, url, **values):
        path = self.project / "endpoint.toml"
        lines = ["[model]", "base_url = " + json.dumps(url), 'name = "recovery-fixture"',
                 'api_key_env = "FDSH_TEST_KEY"', "max_parallel = 3"]
        lines += [f"{key} = {json.dumps(value)}" for key, value in values.items()]
        # These fixtures replay the earlier multi-candidate response contract.
        lines += ["[research]", 'planning_mode = "legacy"', "image_derived_graphs = false"]
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return path

    def run_round(self, cfg, **kwargs):
        with patch.dict(os.environ, {"FDSH_TEST_KEY": "recovery-fixture-secret"}):
            return discovery.run_round(
                self.project, cfg, self.project / "l0/papers/fungal_networks",
                "Which material allocation efficiency claims survive reconstruction uncertainty?",
                self.project / "development_brief.md", **kwargs)

    def only_round(self):
        rounds = list((self.project / ".discovery/rounds").iterdir())
        self.assertEqual(len(rounds), 1)
        return rounds[0]

    def responses(self, destination, role):
        return [discovery.read_json(path)["response"]
                for path in sorted((destination / "calls").glob(f"{role}*.response.json"))]

    def assert_no_secret(self, destination):
        for path in destination.rglob("*"):
            if path.is_file():
                self.assertNotIn(b"recovery-fixture-secret", path.read_bytes())

    def as_legacy_round(self, destination):
        """Recreate the 60297ac on-disk transcript contract from an HTTP fixture.

        That version had no input or acceptance receipts and no generated
        response schemas. Its three role JSON files were saved before validation.
        Preserve the exact legacy request hashes so importing them has evidence
        to check instead of trusting an unbound cached answer.
        """
        settings = discovery.read_json(destination / "settings.json")
        settings.pop("schema_retries", None)
        settings.pop("max_design_revisions", None)
        settings.pop("max_implementation_revisions", None)
        settings.pop("planning_policy", None)
        fixtures.write_json(destination / "settings.json", settings)
        for name in ("inputs.json", "preflight.json"):
            (destination / name).unlink()
        brief = (destination / "brief.md").read_text(encoding="utf-8")
        retrieval = discovery.read_json(destination / "retrieval.json")
        history = discovery.read_json(destination / "history.json")
        context = discovery.planning_context(settings["question"], brief, retrieval, history, None)
        roles = {"proposer": discovery.PROPOSER, "skeptic": discovery.SKEPTIC,
                 "measurement_auditor": discovery.MEASUREMENT, "adjudicator": discovery.ADJUDICATOR}
        outputs = {role: discovery.read_json(destination / f"{role}.json")
                   for role in ("proposer", "skeptic", "measurement_auditor")}
        for role, task in roles.items():
            path = destination / "calls" / f"{role}.request.json"
            record = discovery.read_json(path)
            body = record["request"]
            prompt = context
            if role == "adjudicator":
                prompt += "\n# Role outputs\n" + discovery.canonical(outputs)
            prompt += "\n# Your task\n" + task
            body["messages"][1]["content"][0]["text"] = prompt
            fixtures.write_json(path, {"created_at": record["created_at"], "endpoint": record["endpoint"],
                                       "request_sha256": discovery.digest(body), "request": body})
            response_path = destination / "calls" / f"{role}.response.json"
            response = discovery.read_json(response_path)
            response.pop("response_sha256", None)
            fixtures.write_json(response_path, response)
        for pattern in ("*.accepted.json", "*.validation.json"):
            for path in (destination / "calls").glob(pattern):
                path.unlink()

    def test_default_budget_supports_reasoning_but_keeps_runaway_bounds(self):
        cfg = discovery.model_config(self.config("http://127.0.0.1:1/v1"))
        self.assertEqual(cfg["max_tokens"], 32768)
        self.assertEqual(cfg["timeout_s"], 900)
        self.assertEqual(cfg["max_parallel"], 3)
        for setting, value in (("max_tokens", 40000), ("max_tokens", 131072),
                               ("timeout_s", 3601), ("max_parallel", 4)):
            with self.subTest(setting=setting, value=value):
                with self.assertRaises(discovery.ContractError):
                    discovery.model_config(self.config("http://127.0.0.1:1/v1", **{setting: value}))

    def test_known_image_aliases_cannot_silently_disappear_from_a_packet(self):
        for key in ("mask_file", "skeleton_file", "raw_file", "overlay_file"):
            with self.subTest(key=key):
                path = self.root / "images.json"
                fixtures.write_json(path, {"samples": [{"sample_id": "colony-1", "unit_id": "colony-1",
                    "split": "development", "raw_image": "raw.tif", key: "unrecognized.tif"}]})
                with self.assertRaisesRegex(discovery.ContractError, "unsupported image manifest keys"):
                    discovery.load_samples(path)

    def test_interrupted_repair_preserves_its_context_and_does_not_reset_its_budget(self):
        for budget in (1, 2):
            with self.subTest(budget=budget):
                self.project = discovery.bootstrap(self.root / f"repair-budget-{budget}")
                invalid = proposed()
                invalid["hypotheses"][0]["unit_of_analysis"] = "colony"
                state = ScriptedEndpoint({"proposer": [{"answer": invalid},
                    {"answer": proposed(), "finish_reason": "length"}, {"answer": proposed()}]})
                with scripted_endpoint(state) as url:
                    cfg = self.config(url, schema_retries=budget)
                    with self.assertRaisesRegex(discovery.ContractError, "finish_reason=length"):
                        self.run_round(cfg)
                    destination = self.only_round()
                    self.assertEqual(state.counts["proposer"], 2)
                    if budget == 1:
                        with self.assertRaisesRegex(discovery.ContractError, "repair budget exhausted"):
                            self.run_round(cfg, resume=destination.name)
                        self.assertEqual(state.counts["proposer"], 2)
                    else:
                        self.run_round(cfg, resume=destination.name)
                        self.assertEqual(state.counts["proposer"], 3)
                        attempts = [discovery.read_json(p) for p in (destination / "calls").glob("proposer*.request.json")]
                        self.assertEqual(sum(p["kind"] == "schema_repair" for p in attempts), 2)

    def test_raw_http_failures_are_retained_and_never_treated_as_answers(self):
        cases = {
            "length": {"answer": {"acknowledged": True}, "finish_reason": "length",
                       "reasoning_content": "Reasoning consumed the output budget. " * 1200},
            "invalid_json": {"content": '{"acknowledged": true'},
            "refusal": {"answer": {"acknowledged": True},
                        "refusal": "The endpoint declined to answer this request."},
            "filtered": {"answer": {"acknowledged": True}, "finish_reason": "content_filter"},
        }
        for name, reply in cases.items():
            with self.subTest(name=name):
                state = ScriptedEndpoint({"probe": [reply]})
                calls = self.root / name
                with scripted_endpoint(state) as url:
                    cfg = discovery.model_config(self.config(url, timeout_s=10))
                    cfg["api_key_env"] = ""
                    client = discovery.ModelClient(cfg, calls)
                    with self.assertRaises(discovery.ContractError):
                        client.call("probe", "Probe the strict transport boundary.")
                self.assertEqual(state.counts["probe"], 1)
                self.assertTrue((calls / "probe.response.json").is_file())
                self.assertTrue((calls / "probe.error.json").is_file())
                saved = discovery.read_json(calls / "probe.response.json")["response"]
                self.assertEqual(saved["choices"][0]["finish_reason"], reply.get("finish_reason", "stop"))
                self.assertEqual(state.errors, [])

    def test_missing_or_short_unit_is_repaired_by_the_model_with_original_science_preserved(self):
        for name, value in (("missing", None), ("short", "colony")):
            with self.subTest(name=name):
                self.project = discovery.bootstrap(self.root / name)
                invalid = proposed()
                if value is None:
                    del invalid["hypotheses"][0]["unit_of_analysis"]
                else:
                    invalid["hypotheses"][0]["unit_of_analysis"] = value
                repaired = proposed()
                repaired["hypotheses"][0]["unit_of_analysis"] = (
                    "One independently cultured colony, with branch measurements nested within it.")
                state = ScriptedEndpoint({"proposer": [{"answer": invalid}, {"answer": repaired}]})
                with scripted_endpoint(state) as url:
                    destination = self.run_round(self.config(url, schema_retries=2))
                result = discovery.read_json(destination / "round.json")
                self.assertEqual(result["hypotheses"], repaired["hypotheses"])
                self.assertEqual(result["status"], "candidate_not_tested")
                self.assertFalse(result["confirmatory"])
                self.assertEqual(state.counts, {"proposer": 2, "skeptic": 1,
                                                "measurement": 1, "adjudicator": 1})
                replies = self.responses(destination, "proposer")
                self.assertEqual(len(replies), 2)
                self.assertIn(invalid, [json.loads(r["choices"][0]["message"]["content"])
                                        for r in replies])
                self.assertIn(repaired, [json.loads(r["choices"][0]["message"]["content"])
                                         for r in replies])
                repair_request = [r for r in state.requests if r["role"] == "proposer"][1]
                prompt = json.dumps(repair_request["body"]["messages"])
                self.assertIn("unit_of_analysis", prompt)
                self.assertIn("10", prompt)
                self.assertEqual(state.max_active, 3)
                self.assertEqual(state.errors, [])
                self.assert_no_secret(destination)

    def test_repair_reports_all_schema_errors_and_keeps_the_runtime_limit(self):
        invalid = proposed()
        invalid["hypotheses"][0]["unit_of_analysis"] = "colony"
        invalid["hypotheses"][0]["execution_parameters"]["runtime_seconds"] = 86400
        repaired = proposed()
        repaired["hypotheses"][0]["execution_parameters"]["runtime_seconds"] = 7200
        state = ScriptedEndpoint({"proposer": [{"answer": invalid}, {"answer": repaired}]})
        with scripted_endpoint(state) as url:
            destination = self.run_round(self.config(url, schema_retries=1))
        accepted = discovery.read_json(destination / "proposer.json")
        self.assertEqual(accepted, repaired)
        self.assertEqual(state.counts["proposer"], 2)
        request = [r for r in state.requests if r["role"] == "proposer"][1]
        repair_text = json.dumps(request["body"]["messages"])
        self.assertIn("unit_of_analysis", repair_text)
        self.assertIn("runtime_seconds", repair_text)
        self.assertIn("7200", repair_text)
        validation = discovery.read_json(destination / "calls/proposer.validation.json")
        paths = {issue["path"] for issue in validation["errors"]}
        self.assertIn("/hypotheses/0/unit_of_analysis", paths)
        self.assertIn("/hypotheses/0/execution_parameters/runtime_seconds", paths)
        with self.assertRaisesRegex(discovery.ContractError, "7200"):
            bad = copy.deepcopy(repaired)
            bad["hypotheses"][0]["execution_parameters"]["runtime_seconds"] = 7201
            discovery.validate_hypotheses(bad, {"FNG-001"})

    def test_omitted_candidates_require_new_explicit_model_decisions(self):
        incomplete = adjudicated()
        incomplete["stop_reason"] = "H2 and H3 are not ready; run H1 first."
        complete = adjudicated(3)
        complete["stop_reason"] = incomplete["stop_reason"]
        state = ScriptedEndpoint({"adjudicator": [{"answer": incomplete}, {"answer": complete}]}, count=3)
        with scripted_endpoint(state) as url:
            destination = self.run_round(self.config(url, schema_retries=1))
        self.assertEqual(discovery.read_json(destination / "adjudication.json"), complete)
        self.assertEqual(state.counts, {"proposer": 1, "skeptic": 1,
                                       "measurement": 1, "adjudicator": 2})
        self.assertEqual(discovery.read_json(destination / "proposer.json"), proposed(3))
        replies = self.responses(destination, "adjudicator")
        self.assertEqual(len(replies), 2)
        self.assertIn(incomplete, [json.loads(r["choices"][0]["message"]["content"])
                                  for r in replies])
        self.assertEqual(discovery.read_json(destination / "round.json")["selected_hypothesis"],
                         proposed(3)["hypotheses"][0])

    def test_missing_falsifier_exhausts_budget_without_fabricating_a_protocol(self):
        invalid = proposed()
        del invalid["hypotheses"][0]["falsifier"]
        state = ScriptedEndpoint({"proposer": [{"answer": invalid}]})
        with scripted_endpoint(state) as url:
            with self.assertRaises(discovery.ContractError):
                self.run_round(self.config(url, schema_retries=2))
        destination = self.only_round()
        self.assertEqual(state.counts["proposer"], 3)
        self.assertEqual(state.counts["adjudicator"], 0)
        self.assertFalse((destination / "proposer.json").exists())
        self.assertFalse((destination / "round.json").exists())
        self.assertTrue((destination / "error.json").exists())
        self.assertTrue((destination / "skeptic.json").exists())
        self.assertTrue((destination / "measurement_auditor.json").exists())
        self.assertEqual(len(self.responses(destination, "proposer")), 3)

    def test_schema_repair_cannot_change_valid_science_or_add_hypotheses(self):
        for change in ("falsifier", "decision", "added_hypothesis"):
            with self.subTest(change=change):
                self.project = discovery.bootstrap(self.root / change)
                invalid = proposed()
                invalid["hypotheses"][0]["unit_of_analysis"] = "colony"
                replacement = proposed()
                if change == "falsifier":
                    replacement["hypotheses"][0]["falsifier"] = (
                        "Only a strongly negative outcome would disprove the newly weakened claim.")
                elif change == "decision":
                    replacement["hypotheses"][0]["decision"]["threshold"] = -1000
                else:
                    replacement["hypotheses"].append(proposed(2)["hypotheses"][1])
                state = ScriptedEndpoint({"proposer": [{"answer": invalid}, {"answer": replacement}]})
                with scripted_endpoint(state) as url:
                    with self.assertRaises(discovery.ContractError):
                        self.run_round(self.config(url, schema_retries=1))
                destination = self.only_round()
                self.assertEqual(state.counts["proposer"], 2)
                self.assertEqual(state.counts["adjudicator"], 0)
                self.assertFalse((destination / "proposer.json").exists())
                self.assertFalse((destination / "round.json").exists())

    def test_malformed_json_can_be_retried_but_truncation_and_refusal_cannot(self):
        cases = {
            "json": ({"content": '{"hypotheses": ['}, True),
            "length": ({"answer": proposed(), "finish_reason": "length"}, False),
            "refusal": ({"answer": proposed(), "refusal": "Unable to provide this answer."}, False),
        }
        for name, (reply, repairable) in cases.items():
            with self.subTest(name=name):
                self.project = discovery.bootstrap(self.root / name)
                state = ScriptedEndpoint({"proposer": [reply, {"answer": proposed()}]})
                with scripted_endpoint(state) as url:
                    cfg = self.config(url, schema_retries=2)
                    if repairable:
                        destination = self.run_round(cfg)
                    else:
                        with self.assertRaises(discovery.ContractError):
                            self.run_round(cfg)
                        destination = self.only_round()
                self.assertEqual(state.counts["proposer"], 2 if repairable else 1)
                self.assertEqual(state.counts["adjudicator"], 1 if repairable else 0)
                self.assertEqual((destination / "round.json").exists(), repairable)
                self.assertTrue((destination / "skeptic.json").exists())
                self.assertTrue((destination / "measurement_auditor.json").exists())

    def test_schema_repair_cannot_insert_optional_fields_that_bypass_scientific_gates(self):
        for field, value in (("purpose", "measurement_audit"), ("data_scope", "synthetic_only")):
            with self.subTest(field=field):
                self.project = discovery.bootstrap(self.root / field)
                invalid = proposed()
                del invalid["hypotheses"][0][field]
                invalid["hypotheses"][0]["unit_of_analysis"] = "colony"
                replacement = copy.deepcopy(invalid)
                replacement["hypotheses"][0]["unit_of_analysis"] = fixtures.hypothesis()["unit_of_analysis"]
                replacement["hypotheses"][0][field] = value
                state = ScriptedEndpoint({"proposer": [{"answer": invalid}, {"answer": replacement}]})
                with scripted_endpoint(state) as url:
                    with self.assertRaises(discovery.ContractError):
                        self.run_round(self.config(url, schema_retries=1))
                destination = self.only_round()
                self.assertEqual(state.counts["proposer"], 2)
                self.assertEqual(state.counts["adjudicator"], 0)
                self.assertFalse((destination / "proposer.json").exists())
                self.assertFalse((destination / "round.json").exists())

    def test_repair_cannot_hide_added_hypotheses_behind_an_invalid_array_member(self):
        invalid = proposed()
        invalid["hypotheses"].append(None)
        schema = discovery.role_schema("proposer", source_ids={"FNG-001"})
        # Replacing the one malformed slot is a repair; appending a third
        # scientific alternative is not justified by that slot's type error.
        self.assertEqual(discovery.changed_valid_fields(invalid, proposed(2), schema), [])
        self.assertTrue(discovery.changed_valid_fields(invalid, proposed(3), schema))

    def test_timeout_is_recorded_and_explicit_resume_reuses_successful_roles(self):
        state = ScriptedEndpoint({"proposer": [{"answer": proposed(), "delay_s": 1.2},
                                                {"answer": proposed()}]})
        with scripted_endpoint(state) as url:
            cfg = self.config(url, timeout_s=1, schema_retries=2)
            with self.assertRaisesRegex(discovery.ContractError, "[Tt]ime[od]? ?out|[Tt]imed out"):
                self.run_round(cfg)
            destination = self.only_round()
            self.assertEqual(state.counts["proposer"], 1)
            self.assertFalse((destination / "round.json").exists())
            saved = {name: (destination / name).read_bytes()
                     for name in ("skeptic.json", "measurement_auditor.json",
                                  "calls/skeptic.response.json", "calls/measurement_auditor.response.json")}
            self.assertTrue(state.quiescent.wait(3), "Timed-out request is still active at fixture endpoint")
            resumed = self.run_round(cfg, resume=destination.name)
        self.assertEqual(resumed, destination)
        self.assertEqual(state.counts, {"proposer": 2, "skeptic": 1,
                                       "measurement": 1, "adjudicator": 1})
        for name, data in saved.items():
            self.assertEqual((destination / name).read_bytes(), data)
        self.assertTrue((destination / "calls/proposer.error.json").exists())
        self.assertTrue((destination / "round.json").exists())
        self.assertEqual(state.max_active, 3)
        self.assertEqual(state.errors, [])

    def test_adjudicator_only_resume_does_not_repeat_completed_independent_roles(self):
        incomplete = adjudicated()
        state = ScriptedEndpoint({"adjudicator": [{"answer": incomplete},
                                                  {"answer": adjudicated(3)}]}, count=3)
        with scripted_endpoint(state) as url:
            cfg = self.config(url, schema_retries=0)
            with self.assertRaises(discovery.ContractError):
                self.run_round(cfg)
            destination = self.only_round()
            self.assertEqual(state.counts["adjudicator"], 1)
            self.assertFalse((destination / "adjudication.json").exists())
            saved = {name: (destination / name).read_bytes()
                     for name in ("proposer.json", "skeptic.json", "measurement_auditor.json")}
            # The original request disabled automatic repairs. An explicit
            # resume may spend one newly authorized repair, never reset a used
            # budget invisibly.
            cfg = self.config(url, schema_retries=1)
            resumed = self.run_round(cfg, resume=destination.name)
        self.assertEqual(resumed, destination)
        self.assertEqual(state.counts, {"proposer": 1, "skeptic": 1,
                                       "measurement": 1, "adjudicator": 2})
        for name, data in saved.items():
            self.assertEqual((destination / name).read_bytes(), data)
        self.assertEqual(discovery.read_json(destination / "adjudication.json"), adjudicated(3))

    def test_modified_checkpoint_is_not_reused_as_if_it_came_from_the_model(self):
        state = ScriptedEndpoint({"adjudicator": [{"answer": adjudicated()}]}, count=3)
        with scripted_endpoint(state) as url:
            cfg = self.config(url, schema_retries=0)
            with self.assertRaises(discovery.ContractError):
                self.run_round(cfg)
            destination = self.only_round()
            proposal = discovery.read_json(destination / "proposer.json")
            proposal["hypotheses"][0]["decision"]["threshold"] = -1000
            fixtures.write_json(destination / "proposer.json", proposal)
            requests_before = len(state.requests)
            cfg = self.config(url, schema_retries=1)
            with self.assertRaises(discovery.ContractError):
                self.run_round(cfg, resume=destination.name)
            self.assertEqual(len(state.requests), requests_before)
        self.assertFalse((destination / "round.json").exists())

    def test_exhausted_repair_budget_survives_resume(self):
        invalid = proposed()
        invalid["hypotheses"][0]["unit_of_analysis"] = "colony"
        state = ScriptedEndpoint({"proposer": [{"answer": invalid}]})
        with scripted_endpoint(state) as url:
            cfg = self.config(url, schema_retries=2)
            with self.assertRaises(discovery.ContractError):
                self.run_round(cfg)
            destination = self.only_round()
            self.assertEqual(state.counts["proposer"], 3)
            requests_before = len(state.requests)
            with self.assertRaises(discovery.ContractError):
                self.run_round(cfg, resume=destination.name)
            self.assertEqual(len(state.requests), requests_before)
        self.assertFalse((destination / "round.json").exists())

    def test_legacy_partial_adjudication_resumes_without_repeating_successful_roles(self):
        state = ScriptedEndpoint({"adjudicator": [{"answer": adjudicated()},
                                                  {"answer": adjudicated(3)}]}, count=3)
        with scripted_endpoint(state) as url:
            with self.assertRaises(discovery.ContractError):
                self.run_round(self.config(url, schema_retries=0))
            destination = self.only_round()
            self.as_legacy_round(destination)
            preserved = {name: (destination / name).read_bytes() for name in (
                "proposer.json", "skeptic.json", "measurement_auditor.json",
                "calls/proposer.request.json", "calls/proposer.response.json",
                "calls/skeptic.request.json", "calls/skeptic.response.json",
                "calls/measurement_auditor.request.json", "calls/measurement_auditor.response.json")}
            resumed = self.run_round(self.config(url, schema_retries=1), resume=destination.name)
        self.assertEqual(resumed, destination)
        self.assertTrue((destination / "legacy_import.json").is_file())
        self.assertEqual(state.counts, {"proposer": 1, "skeptic": 1,
                                       "measurement": 1, "adjudicator": 2})
        self.assertEqual(discovery.read_json(destination / "adjudication.json"), adjudicated(3))
        for name, original in preserved.items():
            self.assertEqual((destination / name).read_bytes(), original)
        self.assertEqual(state.errors, [])

    def test_tampered_legacy_request_cannot_be_imported(self):
        state = ScriptedEndpoint({"adjudicator": [{"answer": adjudicated()}]}, count=3)
        with scripted_endpoint(state) as url:
            with self.assertRaises(discovery.ContractError):
                self.run_round(self.config(url, schema_retries=0))
            destination = self.only_round()
            self.as_legacy_round(destination)
            path = destination / "calls/proposer.request.json"
            request = discovery.read_json(path)
            request["request"]["max_tokens"] += 1
            fixtures.write_json(path, request)
            requests_before = len(state.requests)
            with self.assertRaisesRegex(discovery.ContractError, "hash"):
                self.run_round(self.config(url, schema_retries=1), resume=destination.name)
            self.assertEqual(len(state.requests), requests_before)
        self.assertFalse((destination / "legacy_import.json").exists())
        self.assertFalse((destination / "round.json").exists())

    def test_completed_round_cannot_be_resumed_into_a_duplicate_trial(self):
        state = ScriptedEndpoint()
        with scripted_endpoint(state) as url:
            cfg = self.config(url)
            destination = self.run_round(cfg)
            original = (destination / "round.json").read_bytes()
            requests_before = len(state.requests)
            with self.assertRaises(discovery.ContractError):
                self.run_round(cfg, resume=destination.name)
            self.assertEqual(len(state.requests), requests_before)
        self.assertEqual((destination / "round.json").read_bytes(), original)

    def test_resume_checks_completed_intervening_rounds_before_recycling_a_trial(self):
        state = ScriptedEndpoint({"adjudicator": [{"answer": adjudicated(), "finish_reason": "length"},
                                                  {"answer": adjudicated()}]})
        with scripted_endpoint(state) as url:
            cfg = self.config(url, schema_retries=1)
            with self.assertRaises(discovery.ContractError):
                self.run_round(cfg)
            interrupted = self.only_round()
            original_history = (interrupted / "history.json").read_bytes()
            intervening = self.run_round(cfg)
            self.assertNotEqual(intervening, interrupted)
            self.assertEqual(discovery.read_json(intervening / "round.json")["status"], "candidate_not_tested")
            resumed = self.run_round(cfg, resume=interrupted.name)
        result = discovery.read_json(resumed / "round.json")
        self.assertEqual(result["status"], "needs_revision_or_data")
        self.assertTrue(any("identical hypothesis" in reason for reason in result["blocking_reasons"]))
        self.assertEqual(result["protocol_sha256"],
                         discovery.read_json(intervening / "round.json")["protocol_sha256"])
        self.assertEqual((interrupted / "history.json").read_bytes(), original_history)
        self.assertFalse((resumed / "lab_question.txt").exists())
        self.assertFalse((resumed / "execution.json").exists())
        self.assertEqual(state.counts, {"proposer": 2, "skeptic": 2,
                                       "measurement": 2, "adjudicator": 3})

    def test_unaccepted_saved_answers_require_bound_unchanged_requests_and_responses(self):
        cases = ("unbound", "role", "request_hash", "response_hash", "missing_response_receipt")
        for case in cases:
            with self.subTest(case=case):
                self.project = discovery.bootstrap(self.root / case)
                state = ScriptedEndpoint({"adjudicator": [{"answer": adjudicated()}]}, count=3)
                with scripted_endpoint(state) as url:
                    with self.assertRaises(discovery.ContractError):
                        self.run_round(self.config(url, schema_retries=0))
                    destination = self.only_round()
                    self.assertFalse((destination / "calls/adjudicator.accepted.json").exists())
                    if case in ("response_hash", "missing_response_receipt"):
                        path = destination / "calls/adjudicator.response.json"
                        record = discovery.read_json(path)
                        record["response"]["choices"][0]["message"]["content"] = json.dumps(adjudicated(3))
                        if case == "missing_response_receipt":
                            del record["response_sha256"]
                    else:
                        path = destination / "calls/adjudicator.request.json"
                        record = discovery.read_json(path)
                        if case == "unbound":
                            record["context_sha256"] = None
                        elif case == "role":
                            record["role"] = "proposer"
                        else:
                            record["request"]["max_tokens"] += 1
                    fixtures.write_json(path, record)
                    requests_before = len(state.requests)
                    with self.assertRaises(discovery.ContractError):
                        self.run_round(self.config(url, schema_retries=1), resume=destination.name)
                    self.assertEqual(len(state.requests), requests_before)
                self.assertFalse((destination / "adjudication.json").exists())
                self.assertFalse((destination / "round.json").exists())

    def test_uninitialized_execution_is_rejected_before_any_inference(self):
        state = ScriptedEndpoint()
        with scripted_endpoint(state) as url:
            with self.assertRaisesRegex(discovery.ContractError, "[Ii]nit|l0.lock|[Ff]rozen|[Ff]reeze"):
                self.run_round(self.config(url), execute=True)
        self.assertEqual(len(state.requests), 0)

    def test_repair_requests_across_clients_share_the_three_endpoint_slots(self):
        state = ScriptedEndpoint({"probe": [{"answer": {"ok": False}, "delay_s": 0.1}] * 3 +
                                          [{"answer": {"ok": True}}] * 6})
        first_wave = threading.Barrier(3, timeout=5)
        original_begin = state.begin

        def begin(body):
            result = original_begin(body)
            if result[1] < 3:
                first_wave.wait()
            return result

        state.begin = begin

        def validate(doc):
            if doc.get("ok") is not True:
                raise discovery.ContractError("ok must be true")

        schema = {"type": "object", "properties": {"ok": {"type": "boolean", "enum": [True]}},
                  "required": ["ok"]}

        with scripted_endpoint(state) as url:
            cfg = discovery.model_config(self.config(url, timeout_s=10, schema_retries=2))
            cfg["api_key_env"] = ""
            clients = [discovery.ModelClient(cfg, self.root / f"client-{i}") for i in range(2)]
            with ThreadPoolExecutor(max_workers=6) as executor:
                futures = [executor.submit(clients[index % 2].structured_call,
                                           f"probe-{index}", "Check a bounded contract.", validate, schema=schema)
                           for index in range(6)]
                self.assertTrue(all(future.result(timeout=10) == {"ok": True} for future in futures))
        self.assertEqual(state.counts["probe"], 9)
        self.assertEqual(state.max_active, 3)
        self.assertEqual(state.errors, [])


if __name__ == "__main__":
    unittest.main()
