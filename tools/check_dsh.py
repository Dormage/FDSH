#!/usr/bin/env python3
"""Explicit, one-session DSH transport/tool diagnostic; never a research trial."""

import argparse
from datetime import datetime, timezone
import hashlib
import importlib.machinery
import importlib.util
import json
import os
from pathlib import Path
import secrets
import stat
import subprocess
import sys
import tempfile
import time


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
import discovery  # noqa: E402

# Use the production handoff, including its stdin transport, prompt budget and
# process-group cleanup. Loading the module does not run lab's CLI or read L0.
LOADER = importlib.machinery.SourceFileLoader("fdsh_probe_lab", str(ROOT / "lab"))
SPEC = importlib.util.spec_from_loader(LOADER.name, LOADER)
lab = importlib.util.module_from_spec(SPEC)
LOADER.exec_module(lab)

REPLY_FILE = "transport_reply.txt"
MAX_SAVED_REPLY_BYTES = 4096


def write_json(path, value):
    Path(path).write_text(json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + "\n",
                          encoding="utf-8")


def output_text(value):
    return value.decode("utf-8", errors="replace") if isinstance(value, bytes) else (value or "")


def run_probe(project, config_path=None, profile="headless", timeout=900):
    """Call DSH once in an empty temporary workspace and verify its file output.

    The study configuration is read only to share its endpoint's inference-slot
    limit. DSH itself uses the named installed profile, as in discovery execution.
    No L0, proposal, adoption or numerical-attempt operation is performed here.
    """
    project = Path(project).resolve()
    if not project.is_dir():
        raise ValueError("--project must name an existing study directory")
    if not isinstance(profile, str) or not profile.strip():
        raise ValueError("--profile must be nonempty")
    if type(timeout) is not int or not 1 <= timeout <= 3600:
        raise ValueError("--timeout must be an integer from 1 through 3600 seconds")
    config = discovery.model_config(config_path or project / "discovery.toml")
    secret = os.environ.get(config.get("api_key_env", ""), "")

    def redact(value):
        value = output_text(value)
        return value.replace(secret, "[REDACTED]") if secret else value

    nonce = secrets.token_hex(16)
    expected = f"FDSH transport check {nonce} — λ 🧪\n"
    prompt = (
        "This is an infrastructure diagnostic, not a research experiment.\n"
        "Use your file-writing tools in the current working directory to create exactly "
        "one UTF-8 text file described by the JSON object below. Decode utf8_text as a "
        "JSON string and write those exact bytes, including its final newline.\n"
        "Do not merely print or describe the file. Do not inspect any study, dataset, "
        "project directory or environment variables. No web access, package installation, "
        "subagents or scientific analysis is needed. After writing the file, stop.\n\n"
        + json.dumps({"file": REPLY_FILE, "utf8_text": expected}, ensure_ascii=False) + "\n"
    )
    receipt = lab.require_prompt_budget(prompt, "DSH diagnostic prompt")
    probe_id = "dsh-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S") + "-" + nonce[:12]
    destination = project / ".discovery" / "probes" / probe_id
    destination.mkdir(parents=True, exist_ok=False)
    (destination / "prompt.md").write_text(prompt, encoding="utf-8")
    write_json(destination / "input.json", receipt)
    result = {
        "schema_version": 1, "probe": probe_id, "status": "diagnostic_not_science",
        "kind": "dsh_launch_and_file_write", "passed": False,
        "profile": profile, "timeout_s": timeout, "input": receipt,
        "expected_reply_sha256": hashlib.sha256(expected.encode("utf-8")).hexdigest(),
        "dsh_launch_attempts": 0, "agent_started": False, "agent_exit": None, "reply_matches": False,
        "limitation": "Checks launch, prompt transport and tool file writing only; no scientific result.",
    }
    print("DSH diagnostic: one session, which may use several model/tool turns; no automatic retry.",
          flush=True)
    started = time.monotonic()
    stdout = stderr = ""
    try:
        with tempfile.TemporaryDirectory(prefix="fdsh-dsh-probe-") as temporary:
            workspace = Path(temporary)
            try:
                with discovery.endpoint_slot(config):
                    result["dsh_launch_attempts"] = 1
                    process = lab.invoke_agent(profile, prompt, workspace, timeout)
                stdout, stderr = process.stdout, process.stderr
                result["agent_exit"] = process.returncode
                result["agent_started"] = True
                result["outcome"] = "completed"
            except subprocess.TimeoutExpired as exc:
                stdout, stderr = output_text(exc.stdout), output_text(exc.stderr)
                result.update(outcome="timeout", agent_started=True,
                              error=f"DSH exceeded {timeout}s; its process group was stopped")
            except (OSError, lab.PromptBudgetError, discovery.ContractError) as exc:
                result.update(outcome="infrastructure_error", error=redact(str(exc)), error_type=type(exc).__name__)
                if isinstance(exc, lab.AgentLaunchError):
                    result["agent_started"] = False
                    result["errno"] = exc.errno

            reply = workspace / REPLY_FILE
            try:
                info = reply.lstat()
            except FileNotFoundError:
                result["reply_status"] = "missing"
            else:
                # A symlink, directory or FIFO is not evidence of writing the
                # requested standalone text file. Never follow it into L0.
                if not stat.S_ISREG(info.st_mode):
                    result["reply_status"] = "not_a_regular_file"
                else:
                    with reply.open("rb") as handle:
                        received = handle.read(MAX_SAVED_REPLY_BYTES + 1)
                    truncated = len(received) > MAX_SAVED_REPLY_BYTES
                    saved = received[:MAX_SAVED_REPLY_BYTES]
                    result["reply"] = {"bytes": info.st_size, "inspected_bytes": len(saved),
                                       "truncated": truncated, "inspected_sha256": hashlib.sha256(saved).hexdigest()}
                    result["reply_matches"] = not truncated and received == expected.encode("utf-8")
                    result["reply_status"] = "matched" if result["reply_matches"] else "wrong_content"
                    # Keep the expected diagnostic proof verbatim. For a wrong
                    # output, retain bounded size/hash facts, not arbitrary data
                    # a misconfigured wrapper might have written instead.
                    if result["reply_matches"]:
                        (destination / "reply.txt").write_bytes(received)
            result["passed"] = (result.get("outcome") == "completed"
                                and result["agent_exit"] == 0 and result["reply_matches"])
    except BaseException as exc:
        # invoke_agent already stops its process group on cancellation. Retain
        # the interrupted diagnostic without turning it into a scientific event.
        result.update(outcome="interrupted", error_type=type(exc).__name__, passed=False)
        raise
    finally:
        result["duration_s"] = round(time.monotonic() - started, 3)
        (destination / "agent.log").write_text(
            f"profile={profile}\ntransport={receipt['transport']}\n"
            f"prompt_bytes={receipt['utf8_bytes']}\nagent_exit={result['agent_exit']}\n"
            f"outcome={result.get('outcome', 'interrupted')}\n"
            f"error={result.get('error', '')}\n"
            f"\n--- stdout ---\n{redact(stdout)}\n--- stderr ---\n{redact(stderr)}\n",
            encoding="utf-8")
        write_json(destination / "result.json", result)
    return destination, result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True, type=Path)
    parser.add_argument("--config", type=Path, help="study model configuration for shared inference slots")
    parser.add_argument("--profile", default="headless", help="installed DSH profile, as used for authoring")
    parser.add_argument("--timeout", type=int, default=900, help="DSH session timeout in seconds (1–3600)")
    args = parser.parse_args()
    try:
        destination, result = run_probe(args.project, args.config, args.profile, args.timeout)
    except (OSError, ValueError) as exc:
        print(f"DSH diagnostic: {exc}", file=sys.stderr)
        return 2
    print(f"{'PASS' if result['passed'] else 'FAIL'}: {destination / 'result.json'}")
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
