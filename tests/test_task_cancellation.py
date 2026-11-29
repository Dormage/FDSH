"""Real HTTP interruptions retain partial work and ordinary pauses drain peers."""

from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from test_discovery_recovery import discovery
from discovery_tasks import TaskPaused, inspect_structured_task, structured_task, task_pool


SCHEMA = {"type": "object", "required": ["ready"], "additionalProperties": False,
          "properties": {"ready": {"type": "boolean"}}}
PROMPT = "Inspect one frozen slow obligation."


def frame(delta=None, finish=None):
    return ("data: " + json.dumps({"id": "cancellation-fixture", "choices": [
        {"index": 0, "delta": delta or {}, "finish_reason": finish}]}) + "\n\n").encode()


@contextmanager
def held_endpoint(*, delay_headers=False):
    state = {"requests": [], "waiting": threading.Event(), "release": threading.Event(), "errors": []}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            state["requests"].append(body)
            slow = "slow obligation" in body["messages"][1]["content"][0]["text"]
            try:
                if slow and delay_headers:
                    state["waiting"].set()
                    if not state["release"].wait(5):
                        raise AssertionError("test did not release the held response headers")
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Connection", "close")
                self.end_headers()
                self.wfile.write(frame({"reasoning_content": "Unfinished scientific reasoning."}))
                self.wfile.flush()
                if slow:
                    state["waiting"].set()
                    if not state["release"].wait(5):
                        raise AssertionError("test did not release the held response body")
                    self.wfile.write(frame({"content": '{"ready":false}'}))
                self.wfile.write(frame(finish="stop" if slow else "length"))
                self.wfile.write(b"data: [DONE]\n\n")
                self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError):
                pass  # A hard local interruption intentionally closes its socket.
            except Exception as error:
                state["errors"].append(str(error))

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}/v1", state
    finally:
        state["release"].set()
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)


class TaskCancellationTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def client(self, url):
        path = self.root / "model.toml"
        path.write_text('[model]\nbase_url = ' + json.dumps(url) + '\nname = "fixture"\n'
                        'max_parallel = 3\ntimeout_s = 10\nstream_total_timeout_s = 20\n'
                        'max_tokens = 1024\nreasoning_effort = "high"\napi_key_env = ""\nstream = true\n')
        return discovery.ModelClient(discovery.model_config(path), self.root / "calls")

    def run_task(self, client, role="slow", prompt=PROMPT):
        return structured_task(client, role, prompt, lambda value: None, SCHEMA)

    def inspect(self, client):
        return inspect_structured_task(client, "slow", PROMPT, lambda value: None, SCHEMA)

    def wait_for_reasoning(self):
        path = self.root / "calls/slow.transport-001.progress.jsonl"
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            if path.exists():
                try:
                    if any(json.loads(line).get("reasoning_bytes", 0) for line in path.read_text().splitlines()):
                        return True
                except json.JSONDecodeError:
                    pass  # The writer may be completing the first progress row.
            time.sleep(0.01)
        return False

    def test_operator_interrupt_unblocks_stream_and_retains_incomplete_receipt(self):
        with held_endpoint() as (url, state):
            client = self.client(url)
            with self.assertRaises(KeyboardInterrupt):
                with task_pool(client) as pool:
                    future = pool.submit(self.run_task, client)
                    self.assertTrue(state["waiting"].wait(3))
                    self.assertTrue(self.wait_for_reasoning())
                    interrupted = time.monotonic()
                    raise KeyboardInterrupt("operator ended this work session")
            self.assertLess(time.monotonic() - interrupted, 3)
            with self.assertRaises(discovery.ContractError):
                future.result()
            self.assertFalse(state["release"].is_set())  # Local cancellation says nothing about remote idleness.
            self.assertEqual(len(state["requests"]), 1)
            self.assertFalse((self.root / "calls/slow.response.json").exists())
            self.assertFalse((self.root / "calls/slow.accepted.json").exists())
            self.assertFalse(list((self.root / "calls").glob("slow__*.request.json")))
            partial = discovery.read_json(self.root / "calls/slow.transport-001.partial-response.json")
            self.assertFalse(partial["complete"])
            self.assertFalse(partial["stream"]["done"])
            self.assertEqual(partial["response"]["choices"][0]["message"]["reasoning_content"],
                             "Unfinished scientific reasoning.")
            terminal = discovery.read_json(self.root / "calls/slow.transport-001.finished.json")
            self.assertEqual(terminal["outcome"], "incomplete_stream")
            self.assertFalse(terminal["will_retry"])
            self.assertEqual(self.inspect(client)["state"], "ambiguous_transport")

    def check_pause_preserves_peer(self, *, delay_headers):
        with held_endpoint(delay_headers=delay_headers) as (url, state):
            client = self.client(url)
            client.config["task_continuation_limit"] = 0
            def release_when_stopped():
                if client.task_stop_event.wait(3):
                    state["release"].set()
            release = threading.Thread(target=release_when_stopped, daemon=True)
            release.start()
            with patch.object(client, "cancel_tasks", wraps=client.cancel_tasks) as abort:
                with self.assertRaises(TaskPaused):
                    with task_pool(client) as pool:
                        peer = pool.submit(self.run_task, client)
                        self.assertTrue(state["waiting"].wait(3))
                        fast = pool.submit(self.run_task, client, "fast", "One short obligation.")
                        fast.result()
                abort.assert_not_called()
            release.join(timeout=3)
            self.assertEqual(len(state["requests"]), 2)
            self.assertFalse(state["errors"])
            self.assertTrue((self.root / "calls/slow.response.json").is_file())
            self.assertTrue((self.root / "calls/slow.accepted.json").is_file())
            self.assertFalse(list((self.root / "calls").glob("slow*.partial-response.json")))
            with self.assertRaises(TaskPaused):
                peer.result()
            self.assertEqual(self.inspect(client)["output"], {"ready": False})
            client.task_stop_event.clear()
            self.assertEqual(self.run_task(client), {"ready": False})
            self.assertEqual(len(state["requests"]), 2)

    def test_explicit_pause_drains_peer_already_streaming(self):
        self.check_pause_preserves_peer(delay_headers=False)

    def test_explicit_pause_drains_peer_awaiting_headers(self):
        self.check_pause_preserves_peer(delay_headers=True)


if __name__ == "__main__":
    unittest.main()
