"""Durable local experiment jobs and observable subprocess execution.

This is a process supervisor, not a scientific decision maker. Jobs invoke the
ordinary lab runner and retain its lock, snapshots, verifier and ledger. Status
is read-only; a dead worker is never silently relaunched or called a rejection.
"""

import contextlib
import fcntl
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import tempfile
import threading
import time
import uuid


TERMINAL = {"completed", "failed", "cancelled", "interrupted"}
_STATE_LOCK = threading.RLock()
_ACTIVE_JOB = None


def now():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def atomic_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + "." + uuid.uuid4().hex + ".tmp")
    try:
        with temporary.open("x", encoding="utf-8") as handle:
            json.dump(value, handle, indent=2, ensure_ascii=False, allow_nan=False)
            handle.write("\n")
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def process_identity(pid):
    """Linux birth token prevents an old job receipt signalling a reused PID."""
    try:
        fields = Path(f"/proc/{int(pid)}/stat").read_text().rsplit(")", 1)[1].split()
        if fields[0] == "Z":
            return None
        return {"pid": int(pid), "start_ticks": fields[19]}
    except (OSError, ValueError, IndexError, TypeError):
        return None


def is_alive(identity):
    return bool(identity and process_identity(identity.get("pid")) == identity)


def group_members(group_id):
    """Living members of the session/group created for a managed subprocess."""
    members = []
    for path in Path("/proc").glob("[0-9]*/stat"):
        try:
            fields = path.read_text().rsplit(")", 1)[1].split()
            if fields[0] not in ("Z", "X") and int(fields[2]) == group_id and int(fields[3]) == group_id:
                members.append(int(path.parent.name))
        except (OSError, ValueError, IndexError):
            continue
    return members


def terminate_group(group_id, *, process=None, identity=None, grace=2):
    """Reap the leader and stop descendants even after the leader has exited."""
    # A still-present leader with another birth token means its PID was reused.
    # Do not signal that unrelated process group from a stale receipt.
    current = process_identity(group_id)
    if identity and current and current != identity:
        return []
    members = group_members(group_id)
    if members:
        try:
            os.killpg(group_id, signal.SIGTERM)
        except ProcessLookupError:
            pass
        deadline = time.monotonic() + grace
        while group_members(group_id) and time.monotonic() < deadline:
            if process is not None:
                process.poll()
            time.sleep(0.05)
        if group_members(group_id):
            try:
                os.killpg(group_id, signal.SIGKILL)
            except ProcessLookupError:
                pass
            deadline = time.monotonic() + 1
            while group_members(group_id) and time.monotonic() < deadline:
                time.sleep(0.01)
    if process is not None:
        process.wait()
    return members


def job_directory(project, job_id):
    if not isinstance(job_id, str) or not re.fullmatch(r"j[0-9]{8}T[0-9]{6}-[a-f0-9]{12}", job_id):
        raise ValueError("invalid job id")
    directory = Path(project) / ".lab" / "jobs" / job_id
    if not (directory / "request.json").is_file():
        raise ValueError(f"unknown job: {job_id}")
    return directory


def update_state(directory, **values):
    with _STATE_LOCK:
        path = Path(directory) / "state.json"
        state = read_json(path) if path.exists() else {}
        state.update(values, updated_at=now(), heartbeat_unix=time.time())
        atomic_json(path, state)
        return state


def event(directory, kind, **values):
    with (Path(directory) / "events.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(json.dumps({"event": kind, "at": now(), **values}, allow_nan=False) + "\n")


@contextlib.contextmanager
def submission_lock(project):
    directory = Path(project) / ".lab" / "jobs"
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / "submit.lock").open("a+") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        yield


def create_job(project, request):
    job_id = "j" + time.strftime("%Y%m%dT%H%M%S", time.gmtime()) + "-" + uuid.uuid4().hex[:12]
    directory = Path(project) / ".lab" / "jobs" / job_id
    directory.mkdir(parents=True)
    request = dict(request, job_id=job_id, project=str(Path(project).resolve()), created_at=now())
    atomic_json(directory / "request.json", request)
    update_state(directory, job_id=job_id, state="queued", phase="starting", created_at=now(),
                 started_unix=time.time(), worker=None, child=None, attempt=None,
                 experiment=request["experiment"])
    event(directory, "submitted", experiment=request["experiment"])
    return directory


def launch_job(project, script, directory):
    # The command is fixed by the harness. Neither request files nor models
    # supply executable shell text. The worker must acquire the normal lab lock.
    command = [sys.executable, str(Path(script).resolve()), "--project", str(Path(project).resolve()),
               "_job-run", directory.name]
    try:
        with (directory / "worker.log").open("ab", buffering=0) as output:
            process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=output,
                                       stderr=output, start_new_session=True,
                                       env={**os.environ, "PYTHONUNBUFFERED": "1"})
        # A brief acknowledgement prevents reporting an immediately rejected
        # lock acquisition as a successfully running job. Computation is detached.
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            state = read_json(directory / "state.json")
            if state["state"] != "queued" or process.poll() is not None:
                break
            time.sleep(0.02)
        if process.poll() is not None and read_json(directory / "state.json")["state"] == "queued":
            update_state(directory, state="failed", phase="launch", returncode=process.returncode,
                         error="worker exited before acknowledging the job; inspect worker.log")
        elif read_json(directory / "state.json")["state"] == "queued":
            # Preserve process identity even if a slow Python startup exceeds
            # acknowledgement time; the same worker will eventually update it.
            update_state(directory, worker=process_identity(process.pid))
        return status(project, directory.name)
    except OSError as exc:
        update_state(directory, state="failed", phase="launch", error=str(exc))
        raise


def status(project, job_id):
    directory = job_directory(project, job_id)
    state = read_json(directory / "state.json")
    state["elapsed_s"] = round(state.get("finished_unix", time.time())
                               - state.get("started_unix", time.time()), 2)
    state["worker_alive"] = is_alive(state.get("worker"))
    state["child_alive"] = is_alive(state.get("child"))
    if state["state"] not in TERMINAL and state.get("worker") and not state["worker_alive"]:
        state["state"] = "orphaned" if state["child_alive"] else "interrupted"
        state["error"] = "worker exited without a completion receipt; no scientific verdict is implied"
    state["log"] = str(directory / "worker.log")
    state["request"] = str(directory / "request.json")
    if state.get("attempt"):
        progress = Path(project) / ".lab" / "runs" / state["attempt"] / "progress.json"
        if progress.is_file():
            state["progress"] = read_json(progress)
    return state


def list_status(project):
    root = Path(project) / ".lab"
    jobs = [status(project, path.parent.name) for path in sorted((root / "jobs").glob("j*/request.json"))]
    active = []
    for path in sorted((root / "runs").glob("*/progress.json")):
        progress = read_json(path)
        if progress.get("state") == "running" and (is_alive(progress.get("worker"))
                                                    or is_alive(progress.get("child"))):
            active.append(progress)
    return {"jobs": jobs, "active_attempts": active}


def cancel(project, job_id):
    directory = job_directory(project, job_id)
    state = status(project, job_id)
    if state["state"] in TERMINAL:
        return state
    atomic_json(directory / "cancel.json", {"requested_at": now(), "job_id": job_id})
    event(directory, "cancellation_requested")
    worker, child = state.get("worker"), state.get("child")
    child_group = child["pid"] if is_alive(child) else None
    if is_alive(worker):
        os.kill(worker["pid"], signal.SIGTERM)
    # An orphaned stage runs in its own process group. The birth token must
    # still match before signalling it; status text/PID alone is not sufficient.
    elif is_alive(child):
        os.killpg(child["pid"], signal.SIGTERM)
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline and (is_alive(worker) or is_alive(child)):
        time.sleep(0.05)
    if child_group is not None:
        # The leader may already have obeyed TERM while its descendants ignore
        # it. Its authenticated process group is still ours to clean up.
        terminate_group(child_group, identity=child, grace=0)
    if is_alive(worker):
        os.killpg(worker["pid"], signal.SIGKILL)
    current = read_json(directory / "state.json")
    if current["state"] not in TERMINAL:
        update_state(directory, state="cancelled", phase="cancelled", finished_at=now(),
                     finished_unix=time.time(),
                     scientific_status=None, error="job cancelled; inspect the attempt ledger for partial execution")
    return status(project, job_id)


def run_worker(directory, run):
    """Run callback under a heartbeat; caller owns the normal project lock."""
    global _ACTIVE_JOB
    _ACTIVE_JOB = directory
    stopped = threading.Event()
    update_state(directory, state="running", phase="validating", worker=process_identity(os.getpid()))
    event(directory, "worker_started", pid=os.getpid())

    def heartbeat():
        while not stopped.wait(5):
            update_state(directory)

    thread = threading.Thread(target=heartbeat, daemon=True)
    thread.start()
    original = signal.getsignal(signal.SIGTERM)

    def interrupt(signum, frame):
        raise KeyboardInterrupt("job cancellation requested")

    signal.signal(signal.SIGTERM, interrupt)
    try:
        if (directory / "cancel.json").exists():
            raise KeyboardInterrupt("job cancelled before execution")
        attempt = run()
        update_state(directory, state="completed", phase="finished", attempt=attempt,
                     returncode=0, finished_at=now(), finished_unix=time.time())
        event(directory, "completed", attempt=attempt)
    except BaseException as exc:
        cancelled = isinstance(exc, KeyboardInterrupt) or (directory / "cancel.json").exists()
        update_state(directory, state="cancelled" if cancelled else "failed", phase="finished",
                     error=str(exc), returncode=130 if cancelled else 1, finished_at=now(),
                     finished_unix=time.time())
        event(directory, "cancelled" if cancelled else "failed", error=str(exc))
        raise
    finally:
        stopped.set()
        thread.join(timeout=1)
        signal.signal(signal.SIGTERM, original)
        _ACTIVE_JOB = None


def stage_progress(run_dir, **values):
    path = Path(run_dir) / "progress.json"
    current = read_json(path) if path.exists() else {}
    current.update(values, attempt=Path(run_dir).name, updated_at=now(),
                   worker=process_identity(os.getpid()))
    atomic_json(path, current)
    if _ACTIVE_JOB:
        update_state(_ACTIVE_JOB, attempt=Path(run_dir).name, phase=current.get("phase"),
                     child=current.get("child"), scientific_status=current.get("scientific_status"))


def run_stage(command, *, run_dir, phase, cwd, env, timeout, input_text=None, lock_fd=None):
    """Keep logs visible while running and terminate the entire stage on failure."""
    stdout_path = Path(run_dir) / (phase + ".stdout.log")
    stderr_path = Path(run_dir) / (phase + ".stderr.log")
    started = time.monotonic()
    process = None
    identity = None
    previous_handler = signal.getsignal(signal.SIGTERM)

    def interrupt(signum, frame):
        raise KeyboardInterrupt("execution interrupted")

    # All normal invocations run on the main thread. In an embedded threaded
    # caller, retain its signal handler and still enforce the subprocess deadline.
    signals = threading.current_thread() is threading.main_thread()
    if signals:
        signal.signal(signal.SIGTERM, interrupt)
    try:
        with stdout_path.open("wb", buffering=0) as stdout, stderr_path.open("wb", buffering=0) as stderr, \
                tempfile.TemporaryFile() as stdin:
            if input_text is not None:
                stdin.write(input_text.encode("utf-8"))
                stdin.seek(0)
            process = subprocess.Popen(command, cwd=cwd, env={**env, "PYTHONUNBUFFERED": "1"},
                                       stdin=stdin if input_text is not None else subprocess.DEVNULL,
                                       stdout=stdout, stderr=stderr, start_new_session=True,
                                       pass_fds=(() if lock_fd is None else (lock_fd,)))
            identity = process_identity(process.pid)
            next_notice = 0
            while True:
                elapsed = time.monotonic() - started
                stage_progress(run_dir, state="running", phase=phase, child=process_identity(process.pid),
                               elapsed_s=round(elapsed, 2), timeout_s=timeout,
                               stdout=str(stdout_path), stderr=str(stderr_path), command=list(command))
                if elapsed >= next_notice:
                    print(f"lab: {Path(run_dir).name} {phase}: running {elapsed:.0f}s / {timeout:g}s; "
                          f"pid {process.pid}; output {stdout_path}", file=sys.stderr, flush=True)
                    next_notice = elapsed + 30
                remaining = timeout - elapsed
                if remaining <= 0:
                    raise subprocess.TimeoutExpired(command, timeout)
                try:
                    process.wait(timeout=min(1, remaining))
                    break
                except subprocess.TimeoutExpired:
                    pass
        stage_progress(run_dir, state="stage_finished", phase=phase, child=None,
                       elapsed_s=round(time.monotonic() - started, 2), returncode=process.returncode)
        return subprocess.CompletedProcess(command, process.returncode,
                                           stdout_path.read_text(errors="replace"),
                                           stderr_path.read_text(errors="replace"))
    except BaseException as exc:
        stage_progress(run_dir, state="interrupted", phase=phase, child=None,
                       elapsed_s=round(time.monotonic() - started, 2), error=str(exc))
        raise
    finally:
        if process is not None:
            residual = terminate_group(process.pid, process=process, identity=identity)
            if residual:
                stage_progress(run_dir, terminated_processes=residual)
                print(f"lab: {Path(run_dir).name} {phase}: stopped subprocess group {process.pid}",
                      file=sys.stderr, flush=True)
        if signals:
            signal.signal(signal.SIGTERM, previous_handler)
