"""Real SSE transport plus adversarial frame/completion boundaries."""

from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
import os
from pathlib import Path
import threading
import time
import tempfile
import unittest
from unittest.mock import patch

from test_discovery_recovery import discovery
from discovery_stream import StreamError, read_chat_stream


def frame(delta=None, finish=None, *, choices=None, **extra):
    value = {"id": "stream-fixture", "model": "fixture", "choices": choices if choices is not None else [
        {"index": 0, "delta": delta or {}, "finish_reason": finish}], **extra}
    return ("data: " + json.dumps(value, ensure_ascii=False) + "\n\n").encode()


def complete(answer=None, reasoning="Scientific checking remains enabled."):
    return [frame({"role": "assistant", "reasoning_content": reasoning}),
            frame({"content": json.dumps(answer or {"acknowledged": True})}),
            frame(finish="stop"), frame(choices=[], usage={"prompt_tokens": 12, "completion_tokens": 20}),
            b"data: [DONE]\n\n"]


class Fragmented:
    def __init__(self, raw, sizes=(1, 2, 7, 3, 19)):
        self.raw, self.sizes, self.offset, self.index = raw, sizes, 0, 0

    def read1(self, _size):
        width = self.sizes[self.index % len(self.sizes)]
        result = self.raw[self.offset:self.offset + width]
        self.offset += len(result)
        self.index += 1
        return result


@contextmanager
def endpoint(parts=None, *, pause=0, media_type="text/event-stream"):
    state = {"requests": [], "errors": []}
    parts = parts if parts is not None else complete()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            state["requests"].append(body)
            self.send_response(200)
            self.send_header("Content-Type", media_type if body.get("stream") else "application/json")
            self.send_header("Connection", "close")
            self.end_headers()
            try:
                if not body.get("stream"):
                    self.wfile.write(json.dumps({"choices": [{"finish_reason": "stop", "message": {
                        "content": '{"acknowledged":true}'}}]}).encode())
                    self.wfile.flush()
                    return
                for part in parts:
                    self.wfile.write(part)
                    self.wfile.flush()
                    if pause:
                        time.sleep(pause)
            except (BrokenPipeError, ConnectionResetError):
                pass  # A tested timeout/disconnect closes the client socket.
            except Exception as exc:
                state["errors"].append(str(exc))

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}/v1", state
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


class TestSSEAssembly(unittest.TestCase):
    def test_fragmented_unicode_crlf_comments_multiline_and_usage(self):
        chunks = complete({"text": "ž菌"}, reasoning="αβ")
        obj = json.loads(chunks[1][6:])
        pretty = json.dumps(obj, ensure_ascii=False, indent=2)
        chunks[1] = ("\n".join("data: " + row for row in pretty.splitlines()) + "\n\n").encode()
        raw = b"\xef\xbb\xbf: keepalive\n\n" + b"".join(chunks)
        for newline in (b"\n", b"\r\n", b"\r"):
            with self.subTest(newline=newline):
                body, stats = read_chat_stream(Fragmented(raw.replace(b"\n", newline)))
                self.assertEqual(json.loads(body["choices"][0]["message"]["content"]), {"text": "ž菌"})
                self.assertEqual(body["choices"][0]["message"]["reasoning_content"], "αβ")
                self.assertEqual(body["usage"]["completion_tokens"], 20)
                self.assertTrue(stats["done"])
                self.assertEqual(stats["reasoning_bytes"], len("αβ".encode()))

    def test_wire_overhead_is_separate_from_answer_and_reasoning(self):
        chunks = [frame({"reasoning_content": "x"}) for _ in range(200)]
        chunks += complete(reasoning="")
        body, stats = read_chat_stream(io.BytesIO(b"".join(chunks)), content_limit=64, reasoning_limit=256)
        self.assertGreater(stats["wire_bytes"], 20000)
        self.assertLess(stats["content_bytes"], 64)
        self.assertEqual(len(body["choices"][0]["message"]["reasoning_content"]), 200)

    def test_all_byte_budgets_fail_with_partial_evidence(self):
        raw = b"".join(complete(reasoning="x" * 40))
        for limits, message in (({"wire_limit": 20}, "wire"), ({"frame_limit": 20}, "frame"),
                                ({"content_limit": 2}, "content"), ({"reasoning_limit": 4}, "reasoning")):
            with self.subTest(limits=limits), self.assertRaisesRegex(StreamError, message) as caught:
                read_chat_stream(io.BytesIO(raw), **limits)
            self.assertFalse(caught.exception.stats["done"])
            self.assertIsInstance(caught.exception.partial, dict)

    def test_missing_done_finish_and_partial_final_frame_are_incomplete(self):
        invalid = [b"".join(complete()[:-1]), frame({"content": "{}"}) + b"data: [DONE]\n\n",
                   frame(finish="stop") + b"data: [DONE]\n"]
        for raw in invalid:
            with self.subTest(raw=raw[-50:]), self.assertRaises(StreamError):
                read_chat_stream(io.BytesIO(raw))

    def test_malformed_frames_multiple_choices_tools_and_identity_changes_fail(self):
        invalid = [b"data: {\"a\":1,\"a\":2}\n\n", b"data: \xff\n\n", b"data: {\"a\":1e999}\n\n",
                   frame(choices=[{"index": 0}, {"index": 1}]),
                   frame({"tool_calls": [{"id": "bad"}]}),
                   frame({"reasoning": "a", "reasoning_content": "b"}),
                   frame({"content": "{}"}) + frame(finish="stop", id="changed"),
                   frame(finish="stop") + frame({"content": "late"})]
        for raw in invalid:
            with self.subTest(raw=raw[:60]), self.assertRaises(StreamError):
                read_chat_stream(io.BytesIO(raw + b"data: [DONE]\n\n"))


class TestStreamingClient(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def config(self, url, *, review=None, **settings):
        values = {"base_url": url, "name": "fixture", "max_parallel": 3, "timeout_s": 10,
                  "api_key_env": "", "stream": True, **settings}
        path = self.root / "config.toml"
        text = "[model]\n" + "\n".join(f"{key} = {json.dumps(value)}" for key, value in values.items())
        if review is not None:
            text += "\n[model.review]\n" + "\n".join(f"{key} = {json.dumps(value)}" for key, value in review.items())
        path.write_text(text + "\n")
        return discovery.model_config(path)

    def test_stream_success_retains_reasoning_usage_progress_and_original_options(self):
        with endpoint() as (url, state):
            client = discovery.ModelClient(self.config(url, reasoning_effort="high",
                                                      review={"max_tokens": 8192, "reasoning_effort": "low"}), self.root / "calls")
            result = client.call("algorithm_reviewer_task_01", "Inspect one bounded scientific operation.")
        self.assertTrue(result["acknowledged"])
        body = state["requests"][0]
        self.assertTrue(body["stream"])
        self.assertEqual(body["max_tokens"], 8192)
        self.assertEqual(body["reasoning_effort"], "low")
        self.assertNotIn("thinking", body)
        response = discovery.read_json(self.root / "calls/algorithm_reviewer_task_01.response.json")
        self.assertTrue(response["response"]["choices"][0]["message"]["reasoning_content"])
        progress = self.root / "calls/algorithm_reviewer_task_01.transport-001.progress.jsonl"
        rows = [json.loads(line) for line in progress.read_text().splitlines()]
        self.assertTrue(rows[-1]["done"])
        self.assertNotIn("Scientific checking", progress.read_text())

    def test_length_response_remains_incomplete_and_is_not_retried(self):
        with endpoint([frame({"reasoning_content": "Still reasoning"}), frame(finish="length"), b"data: [DONE]\n\n"]) as (url, state):
            client = discovery.ModelClient(self.config(url), self.root / "calls")
            with self.assertRaisesRegex(discovery.ContractError, "finish_reason=length"):
                client.call("probe", "Incomplete reasoning is not an answer.")
        self.assertEqual(len(state["requests"]), 1)
        self.assertTrue((self.root / "calls/probe.response.json").exists())

    def test_disconnect_retains_partial_evidence_without_response_or_retry(self):
        with endpoint([frame({"reasoning_content": "Not finished"})]) as (url, state):
            client = discovery.ModelClient(self.config(url), self.root / "calls")
            with self.assertRaisesRegex(discovery.ContractError, "disconnected"):
                client.call("probe", "Do not replay a stream after it started.")
        self.assertEqual(len(state["requests"]), 1)
        self.assertFalse((self.root / "calls/probe.response.json").exists())
        partial = discovery.read_json(self.root / "calls/probe.transport-001.partial-response.json")
        self.assertFalse(partial["complete"])
        self.assertEqual(partial["response"]["choices"][0]["message"]["reasoning_content"], "Not finished")
        self.assertFalse(discovery.read_json(self.root / "calls/probe.transport-001.finished.json")["will_retry"])

    def test_stream_requires_event_stream_without_a_duplicate_json_fallback(self):
        with endpoint(media_type="application/json") as (url, state):
            client = discovery.ModelClient(self.config(url), self.root / "calls")
            with self.assertRaisesRegex(discovery.ContractError, "text/event-stream"):
                client.call("probe", "Do not send this request twice.")
        self.assertEqual(len(state["requests"]), 1)

    def test_heartbeat_stream_survives_idle_budget_but_total_deadline_stops_it(self):
        parts = [frame({"reasoning_content": "Thinking."})] * 5 + complete(reasoning="")
        with endpoint(parts, pause=0.25) as (url, state):
            client = discovery.ModelClient(self.config(url, timeout_s=1, stream_total_timeout_s=5), self.root / "success")
            self.assertTrue(client.call("probe", "Complete while individual deltas arrive.")["acknowledged"])
        with endpoint(parts, pause=0.25) as (url, state):
            client = discovery.ModelClient(self.config(url, timeout_s=10, stream_total_timeout_s=1), self.root / "deadline")
            start = time.monotonic()
            with self.assertRaises(discovery.ContractError):
                client.call("probe", "Do not reason indefinitely despite ongoing deltas.")
            self.assertLess(time.monotonic() - start, 2)
            self.assertEqual(len(state["requests"]), 1)

    def test_accepted_nonstream_checkpoint_survives_stream_opt_in_without_new_call(self):
        schema = {"type": "object", "properties": {"acknowledged": {"type": "boolean"}}, "required": ["acknowledged"]}
        with endpoint() as (url, state):
            cfg = self.config(url, stream=False)
            client = discovery.ModelClient(cfg, self.root / "calls")
            first = client.structured_call("probe", "Preserve the completed answer.", lambda value: None, schema=schema)
            later = discovery.ModelClient({**cfg, "stream": True, "max_tokens": 16000}, self.root / "calls")
            second = later.structured_call("probe", "Preserve the completed answer.", lambda value: None, schema=schema)
            self.assertEqual(first, second)
            self.assertEqual(len(state["requests"]), 1)

    def test_accepted_stream_checkpoint_replays_exact_options_and_rejects_effort_change(self):
        schema = {"type": "object", "properties": {"acknowledged": {"type": "boolean"}}, "required": ["acknowledged"]}
        with endpoint() as (url, state):
            cfg = self.config(url, reasoning_effort="high", review={"max_tokens": 8192, "reasoning_effort": "low"})
            client = discovery.ModelClient(cfg, self.root / "calls")
            client.structured_call("algorithm_reviewer_task_01", "Review this operation once.", lambda value: None, schema=schema)
            same = discovery.ModelClient({**cfg, "stream": False, "review": {"max_tokens": 16000, "reasoning_effort": "low"}}, self.root / "calls")
            same.structured_call("algorithm_reviewer_task_01", "Review this operation once.", lambda value: None, schema=schema)
            changed = discovery.ModelClient({**cfg, "review": {"reasoning_effort": "high"}}, self.root / "calls")
            with self.assertRaisesRegex(discovery.ContractError, "context"):
                changed.structured_call("algorithm_reviewer_task_01", "Review this operation once.", lambda value: None, schema=schema)
            self.assertEqual(len(state["requests"]), 1)


if __name__ == "__main__":
    unittest.main()
