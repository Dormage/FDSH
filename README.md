# lab — an experiment spine for agents

`lab` is a small, dependency-free Python tool that lets an LLM agent run
**falsifiable** experiments on a frozen dataset: the agent writes the code, the
spine decides whether the result counts.

It exists because agents are good at producing plausible analyses and bad at
knowing when they have fooled themselves.

## Research discovery campaigns

The companion [`discovery.py`](discovery.py) runs an offline research loop with a
vision-capable local model and at most three concurrent inference slots:

1. Retrieve relevant evidence from a versioned local corpus.
2. Generate hypotheses or algorithms while separate contexts audit scientific
   assumptions and inspect actual raw images, masks and overlays.
3. Select one experiment, freeze its parameters, decision rule and compute budget,
   and ask DSH to implement it.
4. Review the generated implementation against that protocol, execute it through
   `lab`, and record its numerical verdict and artifacts.
5. Inspect the result, including declared diagnostic images, and use failures,
   negative results and open questions to choose the next experiment.

```bash
python3 discovery.py bootstrap --project /path/to/new-study
# Add your development data, configure the existing model and DSH endpoint,
# prepare an image packet, initialize lab and import the supplied corpus.
# Complete setup is in docs/workflows/DISCOVERY.md.
python3 discovery.py check --project /path/to/new-study \
  --packet /path/to/qc-packet/packet.json --execute
python3 discovery.py campaign --project /path/to/new-study \
  --question "Which allocation mechanisms make distinguishable predictions?" \
  --packet /path/to/qc-packet/packet.json --cycles 6 --execute
```

The workflow can invent and test algorithms, run measurement diagnostics,
compare mechanistic models, or request new observations. It retains unsuccessful
attempts and stops on its budget, unresolved inputs or a justified need for new
data. A model's proposed interpretation never replaces the executor's evidence.

DSH tasks are sent through stdin with bounded prompt excerpts; complete permitted
inputs remain available to its tools. Large datasets do not need to fit in a
command-line argument. See the recovery guide for the `E2BIG` migration.

New rounds plan one complete next experiment. Scientific sufficiency is assessed
one obligation at a time, with up to three calls in parallel; code combines the
assessments without a final all-purpose model vote. Correctable protocol defects
route to amendment, while a missing-data block must identify an actual absent
observation required by the declared claim. Optional improvements stay visible
without becoming new execution requirements.

Completed output-length failures split or continue through durable requests
without disabling reasoning. Atomic tasks and interrupted schema repairs can
continue too. The default imposes no continuation-request count ceiling; an
operator may set `research.task_continuation_limit` to pause and resume work.
Saved valid fields remain fixed, and unfinished reasoning is labelled as
unverified scratch. Ambiguous transport failures are never automatically replayed.
The actual selected Python environment is inventoried; an empty requirements
list no longer implies that numerical or image-processing libraries are absent.

Candidate-specific missing controls can enter two design amendments by default,
with a fresh control review before the protocol is frozen. A mistaken null,
baseline or parameter can be corrected at this draft stage, with the changes
recorded. Original proposals and critiques remain available. A
separate DSH diagnostic can check launch and file writing without approving a
research hypothesis.

An explicit data contract can profile actual edge fields, selected colony
membership and width joins before planning. When code fails implementation
review, one bounded repair can create a fresh proposal and a complete new review
without changing the frozen scientific specification. Contradictory input
semantics and unmet eligibility requirements remain recorded stops.

Implementation review now starts with six focused tasks, run in waves of up to
three. Each task sees its complete named source files and explicit obligations;
every carried finding keeps its identity and an accountable reviewer. Accepted
tasks are checkpointed. `resume-review` checks all saved task contracts before
inference and can continue without repeating planning or code authoring. Its
operational allowance can be explicitly extended without changing the protocol.
An atomic reviewer reporting additional defects now requests implementation
revision; it does not abort for honestly disclosing an incomplete review.
Streaming supports long reasoning responses with separate idle and total
deadlines. Neither truncation nor a transport failure counts as an accepted
review, and the harness never falls back to disabling reasoning.

Long numerical jobs have `lab submit`, `lab status` and `lab cancel`, live logs,
process-group cleanup and a shared lock preventing overlapping project runs.
`discovery.py status` reports planning and numerical progress without acquiring
the running round's lock or making model calls. Numerical deadlines are separate
from HTTP timeouts; fresh protocols have no built-in two-hour ceiling.

Source citations now have precise mismatch diagnostics and a bounded repair
path that preserves the review's decisions and findings. New stages receive
numbered source lines; existing review checkpoints retain their original
prompts and can recover safely identifiable quotation-formatting drift.

`resume-interpretation` inspects a saved execution and postmortem task without
writes or inference. Adding `--execute` continues only interpretation, retaining
the numerical verdict, artifacts and attempt history. A model failure after a
calculation therefore does not require another numerical trial.

Generated code and verifier files have an explicit **60,000 UTF-8 byte limit
each**, checked before model review. Oversized output can receive one bounded
compaction pass with its full previous source and unresolved findings; it cannot
drop controls or weaken verification. This budget is separate from correctness
revision. The [size-recovery guide](docs/workflows/RECOVERY.md#recover-from-oversized-generated-source)
also provides a narrow, evidence-checked recovery for an older round that stopped
at the size check before its target implementation was reviewed or executed.

- [Setup and operating guide](docs/workflows/DISCOVERY.md)
- [Scalable decisions and recovery of the nested Q5 failure](docs/workflows/SCALABLE_DECISIONS.md)
- [Update and recover the November 29 failures](docs/workflows/SUSTAINABLE_DISCOVERY.md)
- [Small planning tasks and pre-execution amendments](docs/workflows/PLANNING_RECOVERY.md)
- [Submit, inspect and cancel numerical jobs](docs/workflows/LOCAL_JOBS.md)
- [Recovering failed DeepSeek runs](docs/workflows/RECOVERY.md)
- [Streaming, bounded review and continuation](docs/workflows/BOUNDED_REVIEW.md)
- [Source citations, diagnostics and review repair](docs/workflows/REVIEW_EVIDENCE.md)
- [Check DSH launch and file writing](docs/workflows/DSH_PROBE.md)
- [Inspect development data contracts](docs/workflows/DATA_CONTRACT.md)
- [Review of the implementation-stage handoff](docs/research/IMPLEMENTATION_HANDOFF_REVIEW.md)
- [Review of the streaming and reasoning handoff](docs/research/REVIEW_FAILURE_HANDOFF.md)
- [Interpreting controls and the corrected example brief](docs/research/CONTROL_REVIEW.md)
- [21-source fungal network corpus](docs/corpus/fungal_networks/README.md)
- [Discovery questions and experiment programme](docs/research/README.md)
- [Graph contract and representation checks](docs/research/GRAPH_CONTRACT.md)
- [Verification model and migration notes](docs/workflows/VERIFICATION.md)

The manuscript used to design this workflow is a description of available data
and previous questions, not a paper being reviewed. The repository does not
contain the user's original biological graphs, raw microscopy or a connected
local model. Included numerical examples and integration tests are synthetic.

## Why

A proposal is a claim, not a result. `lab` forces every claim into the same
shape:

* a **treatment** the agent must construct (not select from pre-computed files),
* a **baseline** measured under identical conditions,
* a **decisive statistic** with a pre-declared threshold,
* a **declared holdout** when the design has independent observations,
* **L0 inputs hash-locked**, so a verdict can never be silently re-scored on
  different data.

The gate checks the experiment contract and records the basis of its verdict.
It does not prove the scientific construct, the independence of observations,
the correctness of an agent-written verifier, or worldwide novelty.

## Install

```bash
git clone git@github.com:Dormage/FDSH.git
cd FDSH
./lab --help
```

The harness requires Python 3.11+ (standard library only). Image-packet creation
additionally uses Pillow. Experiments may use a separately configured, existing
scientific Python environment; see the operating guide. Proposing requires a `dsh`
binary on `PATH` and an LLM endpoint:

```bash
export DEEPSEEKV4_API_KEY=...        # or the env var your profile reads
```

## Quickstart

```bash
# 1. create a problem: a question, an L0 input directory, a split policy
./lab --project my/project init --l0 l0 \
  --question "Does treatment X raise metric M over the frozen baseline?"

# 2. verify the profile and that L0 is unchanged
./lab --project my/project check

# 3. ask an agent for a proposal (writes experiment.toml, derive.py, verify.py)
./lab --project my/project propose --problem "the same question, in full"

# 4. promote and run it: derive -> verify -> verdict
./lab --project my/project adopt p0001 --name my-experiment
./lab --project my/project run experiments/my-experiment

# or do 3+4 repeatedly
./lab --project my/project loop --problem "..." --rounds 10
```

Verdicts look like:

```
exp-0003  d0  passed  mode full
  decisive: mean_treatment-mean_baseline=0.0466 (threshold=0.0, n=52)
  standing: exploratory
  limits: verifier_not_independently_pinned
```

## Layout

```
problem.toml          question, split policy (holdout fraction, salt), profiles
l0/                   frozen inputs (hash-locked, immutable)
.lab/proposals/pNNNN/ agent output: prompt.md, experiment.toml, derive.py, verify.py
.lab/runs/exp-NNNN/   artifacts, logs, verdict
experiments/<slug>/   adopted experiment (edited by humans, re-runnable)
```

`derive.py` builds the treatment artifact. `verify.py` receives a JSON payload
on stdin and recomputes the registered comparison. When a valid held-out split
exists, the checker evaluates it. The spine snapshots the code, protocol and
runtime before execution, validates verdict types and any fixed decision rule,
and records drift, failures and holdout use.

An agent-written checker gives an **exploratory, agent-reported** result. Trusted
confirmation additionally requires a separately reviewed checker pinned in the
project profile, a complete first-use holdout, and unchanged protocol and data.
Neither a blind prompt nor a reused holdout is independent confirmation. The
same-user Python/DSH execution is not an operating-system isolation boundary;
genuinely inaccessible confirmation data require separate permissions or an
external evaluation service.

## The split

`problem.toml` controls it:

```toml
[split]
holdout = 0.25          # fraction reserved for the verifier
salt    = "v1"          # change to re-split
```

For supported row tables, the proposer receives the declared visible portion;
the verifier receives the held-out directory. Use `key = "plate_id"` to keep
known biological clusters together across tables. If a table lacks the key,
the fallback is recorded and that evidence cannot establish confirmation.
Multiline CSV records require preprocessing into a supported format.
JSON graph objects and opaque images are whole objects, not rows to shuffle.

Verdicts record the input digest. Changing the salt or re-splitting previously
explored data does not create new independent evidence. The fungal starter
profile therefore defaults to **no holdout** for retrospective exploration.

## What it is not

* Not a benchmark harness — it does not know your metric; you supply it.
* Not a proof system — it checks experimental hygiene, not correctness of the
  construct. An agent can still design a vacuous experiment that passes.
* Not a service scheduler — `loop` and `discovery.py campaign` are bounded loops; run them from `cron`, `systemd`, or a
  container if it must outlive your shell.

## Status

Used in practice for a memory-model benchmark (LongMemEval, 500 questions,
frozen comparator) and for image-derived graph analysis. The general experiment
spine stays independent of discipline; fungal evidence and measurement tools
live in the corpus, research documents and companion modules.
