# Check DSH launch and tool writing separately

A scientifically blocked round does not test the DSH authoring handoff. Do not
weaken its controls or advance a hypothesis just to exercise that infrastructure.
This explicit check launches DSH with a small diagnostic task and verifies that
it wrote the requested exact UTF-8 file in an empty temporary working directory.

The check uses **one DSH session**, which may make several model/tool turns. It
does not run the four research-planning calls or three implementation reviews,
and it makes no automatic retry. It shares the inference slots declared by the
study's `discovery.toml`; keep that configuration and the installed DSH profile
pointing to the same endpoint, as for normal discovery execution.

```bash
harness_dir=/home/dormage/Documents/Research/FDSH-work
study_dir=/home/dormage/Documents/Research/FungiDSH/study

python3 "$harness_dir/tools/check_dsh.py" \
  --project "$study_dir" --profile headless --timeout 900
```

Use `--config /path/to/discovery.toml` if the study configuration is elsewhere.
`DSH_BIN` and `DSH_PROMPT_TRANSPORT` have the same meaning as in `lab`; the default
transport is stdin. A compatibility `argv` setting is recorded as argv and does
not demonstrate stdin support. The check calls the production `lab.invoke_agent`
helper, including its prompt budget, launch diagnostics and timeout cleanup.

The command prints `PASS` only when DSH exits successfully and the file contains
the exact requested nonce and Unicode text. An answer in stdout alone, a missing
or incorrect file, a symlink, a timeout or a launch failure produces `FAIL` and a
nonzero exit. Each invocation creates a new directory under:

```text
study/.discovery/probes/dsh-<timestamp>-<unique-id>/
```

It retains `prompt.md`, the transport receipt in `input.json`, `agent.log`, and
`result.json`. A matching diagnostic reply is retained as `reply.txt`; unexpected
content is represented by bounded size/hash facts instead of being copied. The
result is explicitly labelled `diagnostic_not_science`. Logs redact the API-key
value named in the study configuration if a wrapper prints it.

The check supplies no L0 data and performs no proposal, adoption, numerical run or
scientific-ledger operation. It uses a separate temporary working directory; this
is the same DSH permission model as normal authoring, not an additional operating
system sandbox. A pass establishes launch, prompt delivery and file-writing tool
use. It does not establish vision support, implementation correctness, full
experiment execution, model quality or a biological finding. The existing
scientific gates still apply to the next discovery round.
