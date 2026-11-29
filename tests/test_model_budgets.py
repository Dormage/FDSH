"""Provider declarations and explicit reasoning policy are not inferred capacity."""

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import test_discovery_recovery as recovery


discovery = recovery.discovery


class TestModelBudgets(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def config(self, *, review=None, **values):
        base = {"base_url": "https://example.invalid/v1", "name": "private-deployment", **values}
        body = "[model]\n" + "\n".join(f"{key} = {json.dumps(value)}" for key, value in base.items())
        if review is not None:
            body += "\n[model.review]\n" + "\n".join(f"{key} = {json.dumps(value)}" for key, value in review.items())
        path = self.root / "discovery.toml"
        path.write_text(body + "\n")
        return discovery.model_config(path)

    def test_defaults_preserve_nonstreaming_and_do_not_disable_reasoning(self):
        config = self.config()
        self.assertFalse(config["stream"])
        self.assertEqual(config["stream_total_timeout_s"], 3600)
        self.assertEqual(config["max_tokens"], 32768)
        self.assertNotIn("reasoning_effort", config)
        client = discovery.ModelClient(config, self.root / "calls")
        self.assertEqual(client.request_policy("proposer"), {"max_tokens": 32768, "stream": False})

    def test_large_ceiling_requires_explicit_shared_context_reserve(self):
        with self.assertRaisesRegex(discovery.ContractError, "declarations"):
            self.config(max_tokens_limit=262144, max_tokens=262144)
        config = self.config(max_tokens_limit=262144, max_tokens=262144,
                             context_window_tokens=326000, input_token_reserve=60000)
        self.assertEqual(config["max_tokens"], 262144)
        with self.assertRaisesRegex(discovery.ContractError, "exceeds"):
            self.config(max_tokens_limit=327680, max_tokens=327680,
                        context_window_tokens=326000, input_token_reserve=35000)
        with self.assertRaises(discovery.ContractError):
            self.config(max_tokens_limit=discovery.MAX_CONFIGURED_OUTPUT_TOKENS + 1)

    def test_context_declarations_are_integral_positive_and_joint(self):
        for values in ({"context_window_tokens": 326000}, {"input_token_reserve": 60000},
                       {"context_window_tokens": True, "input_token_reserve": 10},
                       {"context_window_tokens": 326000, "input_token_reserve": 0},
                       {"context_window_tokens": 326000, "input_token_reserve": 10.5}):
            with self.subTest(values=values), self.assertRaises(discovery.ContractError):
                self.config(**values)

    def test_idle_and_total_deadline_budgets_are_separate_and_bounded(self):
        config = self.config(stream=True, timeout_s=30, stream_total_timeout_s=7200)
        self.assertEqual(config["timeout_s"], 30)
        self.assertEqual(config["stream_total_timeout_s"], 7200)
        for values in ({"timeout_s": 86400}, {"stream_total_timeout_s": 86401},
                       {"stream_total_timeout_s": False}, {"stream": "true"}, {"http_retries": 6}):
            with self.subTest(values=values), self.assertRaises(discovery.ContractError):
                self.config(**values)

    def test_explicit_effort_never_accepts_disabling_settings(self):
        for effort in ("low", "medium", "high", "max"):
            self.assertEqual(self.config(reasoning_effort=effort)["reasoning_effort"], effort)
        for values in ({"reasoning_effort": "none"}, {"reasoning_effort": False},
                       {"thinking": False}, {"thinking": True}):
            with self.subTest(values=values), self.assertRaises(discovery.ContractError):
                self.config(**values)

    def test_review_override_is_explicit_and_does_not_change_other_roles(self):
        config = self.config(max_tokens=32768, reasoning_effort="high",
                             review={"max_tokens": 8192, "reasoning_effort": "low"})
        client = discovery.ModelClient(config, self.root / "calls")
        for role in ("algorithm_reviewer_contract_001", "implementation_reviewer_revision_01_task_02",
                     "verification_reviewer_findings_003"):
            self.assertEqual(client.request_policy(role)["max_tokens"], 8192)
            self.assertEqual(client.request_policy(role)["reasoning_effort"], "low")
        self.assertEqual(client.request_policy("proposer")["max_tokens"], 32768)
        self.assertEqual(client.request_policy("measurement_auditor")["reasoning_effort"], "high")
        for review in ({"max_tokens": True}, {"max_tokens": 40000},
                       {"reasoning_effort": "none"}, {"stream": False}):
            with self.subTest(review=review), self.assertRaises(discovery.ContractError):
                self.config(review=review)


class TestPlanningResumeBudgetIdentity(unittest.TestCase):
    setUp = recovery.TestDiscoveryRecovery.setUp
    run_round = recovery.TestDiscoveryRecovery.run_round
    only_round = recovery.TestDiscoveryRecovery.only_round

    def config(self, url, *, effort="high", review_effort="low", stream=False,
               tokens=4096, review_tokens=8192):
        path = recovery.TestDiscoveryRecovery.config(
            self, url, stream=stream, max_tokens=tokens,
            **({"reasoning_effort": effort} if effort is not None else {}))
        text = path.read_text() + f"\n[model.review]\nmax_tokens = {review_tokens}\n"
        if review_effort is not None:
            text += "reasoning_effort = " + json.dumps(review_effort) + "\n"
        path.write_text(text, encoding="utf-8")
        return path

    def interrupt_after_planning(self, config):
        original = discovery.write_new

        def interrupted(path, value):
            if Path(path).name == "round.json":
                raise OSError("simulated interruption after accepted planning calls")
            return original(path, value)

        with patch.object(discovery, "write_new", interrupted):
            with self.assertRaisesRegex(discovery.ContractError, "simulated interruption"):
                self.run_round(config)
        destination = self.only_round()
        self.assertFalse((destination / "round.json").exists())
        self.assertEqual(len(list((destination / "calls").glob("*.accepted.json"))), 4)
        return destination

    def test_changed_or_removed_global_and_reviewer_effort_stops_before_calls(self):
        state = recovery.ScriptedEndpoint()
        with recovery.scripted_endpoint(state) as url:
            destination = self.interrupt_after_planning(self.config(url))
            before = len(state.requests)
            for changes, message in (({"effort": "medium"}, "setting reasoning_effort"),
                                     ({"effort": None}, "setting reasoning_effort"),
                                     ({"review_effort": "medium"}, "reviewer reasoning effort"),
                                     ({"review_effort": None}, "reviewer reasoning effort")):
                with self.subTest(changes=changes):
                    config = self.config(url, **changes)
                    with patch.object(discovery, "ModelClient", side_effect=AssertionError("must fail before model client")):
                        with self.assertRaisesRegex(discovery.ContractError, message):
                            self.run_round(config, resume=destination.name)
                    self.assertEqual(len(state.requests), before)
            self.assertEqual(list(destination.glob("resume-*.json")), [])
            self.assertFalse((destination / "round.json").exists())
        self.assertEqual(state.errors, [])

    def test_unchanged_effort_allows_stream_and_token_changes_without_replaying_accepted_calls(self):
        state = recovery.ScriptedEndpoint()
        with recovery.scripted_endpoint(state) as url:
            destination = self.interrupt_after_planning(self.config(url))
            before = len(state.requests)
            original = {path: path.read_bytes() for path in (destination / "calls").iterdir() if path.is_file()}
            config = self.config(url, stream=True, tokens=16000, review_tokens=16384)
            result = self.run_round(config, resume=destination.name)
            self.assertEqual(result, destination)
            self.assertEqual(len(state.requests), before)
            for path, raw in original.items():
                self.assertEqual(path.read_bytes(), raw)
            receipt = discovery.read_json(next(destination.glob("resume-*.json")))
            self.assertTrue(receipt["model_config"]["stream"])
            self.assertEqual(receipt["model_config"]["max_tokens"], 16000)
            self.assertEqual(receipt["model_config"]["review"]["max_tokens"], 16384)
            self.assertTrue((destination / "round.json").exists())
        self.assertEqual(state.errors, [])


if __name__ == "__main__":
    unittest.main()
