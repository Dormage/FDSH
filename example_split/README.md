# example_split

A second problem, in a second project directory, with the same spine.

`./` at the repository root is a 13-edge edge list where a quarter of the file is
five edges and the report says so. This directory is 420 rows where a quarter is
98, the proposer is shown a sample, and a claim made from that sample can still
count as confirmation because it was recomputed on rows it never saw.

Nothing in `lab` knows which of the two it is running. The differences are all in
`problem.toml`: a different question, a different exposure, a different split salt.

```bash
./lab --project example_split check
./lab --project example_split ls
./lab --project example_split report
```

## What is recorded here

```
l0/measurements.csv            420 rows: unit, group, response
problem.toml                   the profile: sampled exposure, 25% holdout
.lab/ledger.jsonl              every proposal and attempt, append-only
.lab/proposals/p0001/          the prompt the agent was given and what it wrote
.lab/proposals/p0001/prompt.md the prompt: 12 rows shown, no held-out row in it
experiments/e001_group_permutation/
                               adopted: claim, derive.py, verify.py, provenance
reports/report.md              generated digest
```

The dataset is synthetic (`random.Random(11)`, group B shifted by 3.4) and exists
so the split has enough rows to be a real split. It is a fixture, not a finding:
the effect is planted so that a correct analysis has something to detect.

## What this run showed

A headless agent was shown 12 of 322 visible rows. It declared
`scope = "rows"`, wrote a one-sided label-permutation test, and its verifier read
the 98 held-out rows from the `holdout` directory, reported
`evaluated_on: "holdout"` and `holdout_n: 98`. The spine matched that count
against the partition it had made, recorded `holdout: honoured`, and the attempt
became confirmatory despite the proposer having seen values.

The same run re-executes to a byte-identical artifact and an identical verdict,
because the partition is a hash of the row rather than a stored seed.
