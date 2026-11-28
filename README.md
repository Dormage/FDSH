# lab — an experiment spine for agents

`lab` is a small, dependency-free Python tool that lets an LLM agent run
**falsifiable** experiments on a frozen dataset: the agent writes the code, the
spine decides whether the result counts.

It exists because agents are good at producing plausible analyses and bad at
knowing when they have fooled themselves.

## Why

A proposal is a claim, not a result. `lab` forces every claim into the same
shape:

* a **treatment** the agent must construct (not select from pre-computed files),
* a **baseline** measured under identical conditions,
* a **decisive statistic** with a pre-declared threshold,
* a **blind holdout** the proposer never sees,
* **L0 inputs hash-locked**, so a verdict can never be silently re-scored on
  different data.

The gate does not judge whether the hypothesis is interesting. It checks
whether the experiment is *evaluable*, *blind*, and *decisive*.

## Install

```bash
git clone git@github.com:Dormage/FDSH.git
cd FDSH
./lab --help
```

Requires Python 3.11+ (standard library only). Proposing requires a `dsh`
binary on `PATH` and an LLM endpoint:

```bash
export DEEPSEEKV4_API_KEY=...        # or the env var your profile reads
```

## Quickstart

```bash
# 1. create a problem: a question, an L0 input directory, a split policy
./lab --project my/project init --l0 my/project/l0 \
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
exp-0003  d0  passed  mode blind
  decisive: mean_treatment-mean_baseline=0.0466 (threshold=0.0, n=52)
  holdout: honoured — evaluated on holdout
```

## Layout

```
problem.toml          question, split policy (holdout fraction, salt), profiles
l0/                   frozen inputs (hash-locked, immutable)
.lab/proposals/pNNNN/ agent output: prompt.md, experiment.toml, derive.py, verify.py
.lab/runs/exp-NNNN/   artifacts, logs, verdict
experiments/<slug>/   adopted experiment (edited by humans, re-runnable)
```

`derive.py` builds the treatment artifact. `verify.py` receives the artifact on
stdin, re-fits the claim on L0 using only visible rows, and returns the
decisive statistic on the held-out rows. Neither may read the holdout rows at
propose time.

## The split

`problem.toml` controls it:

```toml
[split]
holdout = 0.25          # fraction reserved for the verifier
salt    = "v1"          # change to re-split
```

The proposer sees `holdout = 0.25` worth of data removed; the verifier sees
everything. Verdicts record the input digest they ran on, so changing L0 or the
salt starts a new verdict instead of rewriting an old one.

## What it is not

* Not a benchmark harness — it does not know your metric; you supply it.
* Not a proof system — it checks experimental hygiene, not correctness of the
  construct. An agent can still design a vacuous experiment that passes.
* Not a scheduler — `loop` is a loop; run it from `cron`, `systemd`, or a
  container if it must outlive your shell.

## Status

Used in practice for a memory-model benchmark (LongMemEval, 500 questions,
frozen comparator) and for image-derived graph analysis. Small on purpose:
~5k lines, no dependencies, no database.
