"""Bounded SSE assembly for an offline chat-completion request.

SSE framing follows WHATWG (UTF-8, CR/LF/CRLF, comments, multiline data).
A chat completion additionally needs a finish reason and an explicit [DONE].
Partial bytes and reasoning are evidence of an incomplete call, never an answer.
"""

import hashlib
import json
import math
import time


WIRE_LIMIT = 64 * 1024 * 1024
CONTENT_LIMIT = 4 * 1024 * 1024
REASONING_LIMIT = 4 * 1024 * 1024
FRAME_LIMIT = 256 * 1024


class StreamError(ValueError):
    def __init__(self, message, *, partial=None, stats=None):
        super().__init__(message)
        self.partial = partial
        self.stats = stats or {}


def _json(value):
    def pairs(items):
        result = {}
        for key, item in items:
            if key in result:
                raise ValueError("duplicate JSON field in model stream")
            result[key] = item
        return result

    def invalid(_value):
        raise ValueError("nonfinite JSON value in model stream")

    def number(raw):
        parsed = float(raw)
        if not math.isfinite(parsed):
            raise ValueError("nonfinite JSON number in model stream")
        return parsed

    return json.loads(value, object_pairs_hook=pairs, parse_constant=invalid, parse_float=number)


def read_chat_stream(response, *, deadline=None, idle_timeout=None, on_progress=None,
                     wire_limit=WIRE_LIMIT, content_limit=CONTENT_LIMIT,
                     reasoning_limit=REASONING_LIMIT, frame_limit=FRAME_LIMIT,
                     clock=time.monotonic):
    """Return a full completion and byte telemetry, without reconnecting.

    HTTPResponse.read1 returns available bytes without waiting for a large block
    to fill. For CPython HTTP responses, narrow the socket timeout to the total
    deadline before each read; callers also bound connect/header waiting.
    """
    content, reasoning = [], []
    metadata, usage, finish, refusal = {}, None, None, []
    stats = {"wire_bytes": 0, "events": 0, "chunks": 0,
             "content_bytes": 0, "reasoning_bytes": 0, "done": False,
             "finish_reason": None}
    wire_hash = hashlib.sha256()
    line_buffer, data = bytearray(), []
    frame_bytes, first_line = 0, True
    started = clock()

    def assembled():
        message = {"role": "assistant", "content": "".join(content)}
        if reasoning:
            message["reasoning_content"] = "".join(reasoning)
        if refusal:
            message["refusal"] = "".join(refusal)
        result = {**metadata, "object": "chat.completion",
                  "choices": [{"index": 0, "finish_reason": finish, "message": message}]}
        if usage is not None:
            result["usage"] = usage
        return result

    def telemetry():
        return {**stats, "wire_sha256": wire_hash.hexdigest(), "duration_s": clock() - started}

    def add_text(delta, key, target, counter, maximum):
        value = delta.get(key)
        if value is None:
            return
        if not isinstance(value, str):
            raise ValueError("non-text " + key + " in model stream")
        stats[counter] += len(value.encode("utf-8"))
        if stats[counter] > maximum:
            raise ValueError("model stream exceeded " + counter.replace("_bytes", "") + " byte budget")
        target.append(value)

    def event(payload):
        nonlocal usage, finish
        stats["events"] += 1
        if payload == "[DONE]":
            if finish is None:
                raise ValueError("model stream ended without a finish reason")
            stats["done"] = True
            return
        chunk = _json(payload)
        if not isinstance(chunk, dict) or "error" in chunk:
            raise ValueError("endpoint returned an error or non-object stream chunk")
        stats["chunks"] += 1
        for key in ("id", "model", "created", "system_fingerprint"):
            if chunk.get(key) is not None:
                if key in metadata and metadata[key] != chunk[key]:
                    raise ValueError("model stream changed completion identity")
                metadata[key] = chunk[key]
        if chunk.get("usage") is not None:
            if not isinstance(chunk["usage"], dict):
                raise ValueError("model stream usage must be an object")
            usage = chunk["usage"]
        choices = chunk.get("choices")
        if not isinstance(choices, list) or len(choices) > 1:
            raise ValueError("model stream must contain one choice")
        if not choices:  # OpenAI-compatible final usage-only chunk.
            if chunk.get("usage") is None:
                raise ValueError("empty model stream choice has no usage record")
            return
        choice = choices[0]
        if (not isinstance(choice, dict) or type(choice.get("index")) is not int
                or choice["index"] != 0):
            raise ValueError("model stream returned an unexpected choice index")
        delta = choice.get("delta")
        if not isinstance(delta, dict):
            raise ValueError("model stream delta must be an object")
        if any(delta.get(key) for key in ("tool_calls", "function_call", "server_tool_calls")):
            raise ValueError("offline model stream attempted a tool call")
        if delta.get("role") not in (None, "assistant"):
            raise ValueError("model stream returned a non-assistant role")
        if finish is not None and any(delta.get(key) for key in ("content", "reasoning_content", "reasoning", "refusal")):
            raise ValueError("model stream appended content after its finish reason")
        if delta.get("reasoning") is not None and delta.get("reasoning_content") is not None:
            raise ValueError("model stream supplied ambiguous reasoning channels")
        add_text(delta, "content", content, "content_bytes", content_limit)
        add_text(delta, "reasoning_content", reasoning, "reasoning_bytes", reasoning_limit)
        add_text(delta, "reasoning", reasoning, "reasoning_bytes", reasoning_limit)
        add_text(delta, "refusal", refusal, "content_bytes", content_limit)
        reason = choice.get("finish_reason")
        if reason is not None:
            if not isinstance(reason, str) or not reason or finish is not None:
                raise ValueError("model stream returned an invalid or repeated finish reason")
            finish = reason
            stats["finish_reason"] = reason

    def line(raw):
        nonlocal frame_bytes, first_line
        frame_bytes += len(raw) + 1
        if frame_bytes > frame_limit:
            raise ValueError("model stream exceeded frame byte budget")
        decoded = raw.decode("utf-8")
        if first_line:
            decoded = decoded.removeprefix("\ufeff")
            first_line = False
        if not decoded:
            if data:
                event("\n".join(data))
                data.clear()
            frame_bytes = 0
        elif not decoded.startswith(":"):
            field, separator, value = decoded.partition(":")
            if field == "data":
                data.append(value.removeprefix(" ") if separator else "")

    try:
        read = getattr(response, "read1", None) or response.read
        while not stats["done"]:
            remaining = deadline - clock() if deadline is not None else None
            if remaining is not None and remaining <= 0:
                raise TimeoutError("model stream exceeded total request deadline")
            socket = getattr(getattr(getattr(response, "fp", None), "raw", None), "_sock", None)
            if socket is not None and idle_timeout is not None:
                socket.settimeout(min(idle_timeout, remaining) if remaining is not None else idle_timeout)
            chunk = read(8192)
            if not chunk:
                if line_buffer.endswith(b"\r"):
                    line(bytes(line_buffer[:-1]))
                    line_buffer.clear()
                    if stats["done"]:
                        break
                raise ValueError("model stream disconnected before [DONE]")
            if not isinstance(chunk, bytes):
                raise ValueError("model stream transport must provide bytes")
            stats["wire_bytes"] += len(chunk)
            wire_hash.update(chunk)
            if deadline is not None and clock() > deadline:
                raise TimeoutError("model stream exceeded total request deadline")
            if stats["wire_bytes"] > wire_limit:
                raise ValueError("model stream exceeded wire byte budget")
            line_buffer.extend(chunk)
            while line_buffer and not stats["done"]:
                indices = [at for at in (line_buffer.find(b"\r"), line_buffer.find(b"\n")) if at >= 0]
                if not indices:
                    break
                at = min(indices)
                if line_buffer[at] == 13 and at + 1 == len(line_buffer):
                    break  # Preserve a possible CRLF split across network reads.
                length = 2 if line_buffer[at:at + 2] == b"\r\n" else 1
                raw = bytes(line_buffer[:at])
                del line_buffer[:at + length]
                line(raw)
            if frame_bytes + len(line_buffer) > frame_limit:
                raise ValueError("model stream exceeded frame byte budget")
            if on_progress:
                on_progress(telemetry())
        return assembled(), telemetry()
    except Exception as exc:
        raise StreamError(str(exc), partial=assembled(), stats=telemetry()) from exc
