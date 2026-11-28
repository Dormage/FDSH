"""Bounded transport retries are separate from answer/schema repair."""

from concurrent.futures import ThreadPoolExecutor
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from test_discovery_recovery import ScriptedEndpoint, scripted_endpoint, discovery


class TestHTTPRecovery(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)

    def config(self, url, **overrides):
        values = {"base_url": url, "name": "fixture", "max_parallel": 3,
                  "timeout_s": 10, "api_key_env": "", **overrides}
        path = self.root / "config.toml"
        path.write_text("[model]\n" + "\n".join(f"{k} = {json.dumps(v)}" for k, v in values.items()) + "\n")
        return discovery.model_config(path)

    def test_502_then_429_then_success_retains_every_transport_attempt(self):
        state = ScriptedEndpoint({"probe": [{"status": 502}, {"status": 429},
                                           {"answer": {"acknowledged": True}}]})
        with scripted_endpoint(state) as url:
            client = discovery.ModelClient(self.config(url), self.root / "calls")
            result = client.call("probe", "Test transient transport responses.")
        self.assertTrue(result["acknowledged"])
        self.assertEqual(state.counts["probe"], 3)
        receipts = [discovery.read_json(p) for p in sorted((self.root / "calls").glob("*.transport-*.finished.json"))]
        self.assertEqual([r.get("http_status") for r in receipts], [502, 429, None])
        self.assertEqual([r["will_retry"] for r in receipts], [True, True, False])
        self.assertEqual([r.get("backoff_s") for r in receipts[:2]], [1.0, 2.0])
        self.assertEqual(len(client.attempts("probe")), 1)
        self.assertTrue((self.root / "calls/probe.response.json").exists())

    def test_transient_failures_exhaust_at_three_without_a_model_answer(self):
        state = ScriptedEndpoint({"probe": [{"status": 503}]})
        with scripted_endpoint(state) as url:
            client = discovery.ModelClient(self.config(url), self.root / "calls")
            with self.assertRaises(discovery.ContractError):
                client.call("probe", "An unavailable endpoint is not a scientific answer.")
        self.assertEqual(state.counts["probe"], 3)
        self.assertFalse((self.root / "calls/probe.response.json").exists())
        self.assertTrue((self.root / "calls/probe.error.json").exists())

    def test_permanent_errors_and_gateway_timeout_are_not_retried(self):
        for code in (400, 401, 403, 404, 501, 504):
            with self.subTest(code=code):
                state = ScriptedEndpoint({"probe": [{"status": code}]})
                with scripted_endpoint(state) as url:
                    client = discovery.ModelClient(self.config(url), self.root / str(code))
                    with self.assertRaises(discovery.ContractError):
                        client.call("probe", "Preserve this explicit endpoint failure.")
                self.assertEqual(state.counts["probe"], 1)

    def test_timeout_is_not_retried_while_endpoint_may_still_be_working(self):
        state = ScriptedEndpoint({"probe": [{"delay_s": 1.2, "answer": {"acknowledged": True}}]})
        with scripted_endpoint(state) as url:
            client = discovery.ModelClient(self.config(url, timeout_s=1), self.root / "calls")
            with self.assertRaisesRegex(discovery.ContractError, "endpoint may still be computing"):
                client.call("probe", "Do not duplicate an ambiguous in-flight request.")
            self.assertEqual(state.counts["probe"], 1)
            self.assertTrue(state.quiescent.wait(3))
        receipt = discovery.read_json(self.root / "calls/probe.transport-001.finished.json")
        self.assertFalse(receipt["will_retry"])

    def test_retry_after_longer_than_budget_stops_and_error_excerpt_redacts_secret(self):
        cfg = self.config("https://example.invalid/v1", api_key_env="FDSH_TRANSPORT_TEST_KEY")
        error = HTTPError(cfg["base_url"], 429, "busy", {"Retry-After": "3600"},
                          io.BytesIO(b"credential=transport-test-secret"))
        with patch.dict(os.environ, {"FDSH_TRANSPORT_TEST_KEY": "transport-test-secret"}), \
             patch.object(discovery, "urlopen", side_effect=error) as call:
            client = discovery.ModelClient(cfg, self.root / "calls")
            with self.assertRaises(discovery.ContractError):
                client.call("probe", "Honor a long Retry-After without an unbounded wait.")
        self.assertEqual(call.call_count, 1)
        receipt = discovery.read_json(self.root / "calls/probe.transport-001.finished.json")
        self.assertFalse(receipt["will_retry"])
        self.assertEqual(receipt["retry_after"], "3600")
        for path in (self.root / "calls").iterdir():
            self.assertNotIn("transport-test-secret", path.read_text())

    def test_retry_disabled_and_budgets_are_explicit(self):
        state = ScriptedEndpoint({"probe": [{"status": 502}]})
        with scripted_endpoint(state) as url:
            client = discovery.ModelClient(self.config(url, http_retries=0), self.root / "calls")
            with self.assertRaises(discovery.ContractError):
                client.call("probe", "No automatic retries configured.")
        self.assertEqual(state.counts["probe"], 1)
        cfg = self.config("http://127.0.0.1:1/v1", max_tokens_limit=196608, max_tokens=131072)
        self.assertEqual(cfg["max_tokens"], 131072)
        for values in ({"http_retries": True}, {"http_retries": 3},
                       {"max_tokens_limit": 262144}, {"max_tokens_limit": True},
                       {"max_tokens_limit": 131072, "max_tokens": 196608}):
            with self.subTest(values=values), self.assertRaises(discovery.ContractError):
                self.config("http://127.0.0.1:1/v1", **values)

    def test_endpoint_controlled_headers_and_error_reasons_are_redacted(self):
        cfg = self.config("https://example.invalid/v1", api_key_env="FDSH_TRANSPORT_TEST_KEY", http_retries=0)
        error = HTTPError(cfg["base_url"], 429, "echo=transport-test-secret",
                          {"Retry-After": "transport-test-secret"}, io.BytesIO(b"failed"))
        with patch.dict(os.environ, {"FDSH_TRANSPORT_TEST_KEY": "transport-test-secret"}), \
             patch.object(discovery, "urlopen", side_effect=error):
            client = discovery.ModelClient(cfg, self.root / "calls")
            with self.assertRaises(discovery.ContractError) as captured:
                client.call("probe", "Redact all endpoint-controlled diagnostic strings.")
        self.assertNotIn("transport-test-secret", str(captured.exception))
        self.assertTrue(captured.exception.__suppress_context__)
        for path in (self.root / "calls").iterdir():
            self.assertNotIn("transport-test-secret", path.read_text())

    def test_retry_sequences_across_clients_still_share_three_slots(self):
        state = ScriptedEndpoint({"probe": [{"status": 502}] * 3 +
                                           [{"answer": {"acknowledged": True}}]})
        with scripted_endpoint(state) as url:
            cfg = self.config(url)
            clients = [discovery.ModelClient(cfg, self.root / f"calls-{i}") for i in range(2)]
            with ThreadPoolExecutor(max_workers=6) as executor:
                futures = [executor.submit(clients[i % 2].call, f"probe_{i}", "Bound shared transport capacity.")
                           for i in range(6)]
                self.assertTrue(all(f.result()["acknowledged"] for f in futures))
        self.assertLessEqual(state.max_active, 3)
        self.assertEqual(state.counts["probe"], 9)
        self.assertEqual(state.errors, [])


if __name__ == "__main__":
    unittest.main()
