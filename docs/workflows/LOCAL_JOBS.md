# Observable numerical jobs

Numerical execution and model inference have separate clocks. An experiment's
`timeout_s` is a finite positive deadline **for each numerical stage** (derivation
and verification), in seconds. It may be minutes or hours; the lab runner has no
two-hour ceiling. Model HTTP timeouts and DSH authoring timeouts do not describe
how long the numerical algorithm is allowed to run.

The existing foreground command still works:

```bash
python3 lab --project /path/to/study run experiments/my-experiment
```

It now creates live `derive.stdout.log`, `derive.stderr.log`,
`verify.stdout.log`, and `verify.stderr.log` beneath the attempt directory as the
stages run. `progress.json` reports the current phase, child process identity,
elapsed time, deadline, and log paths. A heartbeat is printed to stderr every
30 seconds; normal stdout remains available for the command result.

## Submit and poll

For an already registered experiment, submit a managed background job:

```bash
python3 lab --project /path/to/study submit experiments/my-experiment
```

The JSON response contains a `job_id`. Save it and inspect it without starting
another attempt:

```bash
python3 lab --project /path/to/study status JOB_ID
python3 lab --project /path/to/study status
```

The first command returns the job's state, phase, elapsed time, worker and child
liveness, attempt ID, and log paths. The second lists all submitted jobs and any
active numerical attempts, including foreground runs. Polling only reads files;
it does not call the model, consume inference budget, or re-execute a task.

`completed` means the job finished its ordinary lab workflow. Its separate
`scientific_status` can be `passed`, `rejected`, or `inconclusive`. A rejected
hypothesis is a successfully completed computation. A launch problem, crashed
program, failed verifier, or cancellation is an operational failure and cannot
produce a scientific pass or rejection.

## Inspect a discovery round

The discovery status command observes planning and numerical work together:

```bash
python3 discovery.py status --project /path/to/study
python3 discovery.py status --project /path/to/study --round ROUND_ID
```

It lists accepted calls, calls waiting for a response, transport and stream
progress, elapsed time, and the latest numerical stage. Linux process birth
tokens distinguish a living local worker from a reused PID. An old receipt
containing only a PID is identified as unverified. Status also distinguishes a
terminal `finish_reason=length` response with zero answer text from an interrupted
connection; token usage and stream byte counts are available when recorded.

A timeout, absent response or partial stream does **not** prove that the remote
model stopped computing. These calls remain explicitly ambiguous. Inspect the
backend before starting another expensive request when its completion is
uncertain. Local status is read-only, does not wait for the project lock, and
returns receipt metadata without request prompts, model reasoning, raw scientific
data or configuration secrets. Planning approval remains `candidate_not_tested`
until a separately recorded numerical execution establishes a result.

## Cancel and recover the machine

```bash
python3 lab --project /path/to/study cancel JOB_ID
```

Cancellation targets the recorded worker and numerical process group. Linux
process birth tokens are checked before sending signals, so an old receipt
cannot cancel an unrelated process that has reused the PID. The numerical stage
and its subprocesses are terminated on cancellation or deadline expiry. Partial
logs and the original request remain available.
The runner also stops subprocesses left behind after their stage leader exits,
including children that ignore termination, before it begins verification.

The project uses the same `.lab/busy.lock` for foreground and background work.
Only one mutating lab operation can run in a project at a time. The numerical
child inherits the lock: if its supervisor is killed abruptly, a second attempt
is still refused while that child uses the CPU. `status` identifies this as an
`orphaned` job and `cancel` can stop it. Never delete a live lock file.

## Evidence retained

Each job has `.lab/jobs/JOB_ID/request.json`, `state.json`, `events.jsonl`, and
`worker.log`. Submission pins the experiment, implementation, verifier, project
profile, L0 lock, provenance when present, and selected Python executable. A
changed input is reported before numerical execution. The ordinary runner still
validates L0, snapshots the protocol, executes the independent verifier, and
appends its normal attempt records.

The selected interpreter's installed distributions are inspected before
authoring and execution. `[execution].packages` lists requirements; it is not a
complete inventory or an allowlist. An empty list does not mean that numpy,
scipy, Pillow, or other installed libraries are unavailable. The observed
environment is retained in the numerical attempt's runtime receipt.

Jobs execute on the local machine and survive the submitting terminal closing.
They are not a cluster scheduler or automatic retry service. After a machine
restart or unexplained worker death, inspect the preserved attempt and repair
the operational problem before submitting another numerical attempt.
