# Experiment report

Through 2026-10-28T22:27:30Z (last event: attempt_finished) — 3 attempts in `/home/dormage/Documents/Research/DSHRH/example_split`.

## Profile

- question: Does group B differ from group A on the response column, by more
than permuting the group labels would produce?
- check kinds: metric, statistical
- comparisons: null, target
- prior source: none
- holdout: 25% of every file, split by content

## Prior art

This project declares no prior-art source. Every claim in it records `no_prior_source`, and novelty is unverified by construction rather than measured.

## Evidence

- attempts: 3  (exp-0001, exp-0002, exp-0003)
  - confirmatory, blind: 0  (none)
  - confirmatory, held out: 3  (exp-0001, exp-0002, exp-0003)
  - exploratory: 0  (none)
  - retracted: 0  (none)
  - reproductions recorded as such: 0  (none)

Standing is how an attempt was adjudicated; verdict is what it found. Of the 3 attempts, 3 passed and 0 did not — a falsified claim is a result, and it is counted as one.

A blind attempt needs no holdout: the proposer never saw a value. A held-out attempt was proposed from data and counts only because it survived rows it did not see.

## Calibration

Brier score over resolved attempts. 0 is a perfect forecaster; 0.25 is a coin flip at p=0.5.

| mode | n | mean Brier |
|---|---|---|
| sampled | 3 | 0.0009 |

## Attempts

| attempt | mode | evaluated on | check | against | p | status | brier | gap | experiment |
|---|---|---|---|---|---|---|---|---|---|
| exp-0001 | sampled | holdout | statistical | null | 0.97 | passed | 0.0009 | 2.3751079916666678 | Group B mean response exceeds group A beyond label permutation |
| exp-0002 | sampled | holdout | statistical | null | 0.97 | passed | 0.0009 | 2.3751079916666678 | Group B mean response exceeds group A beyond label permutation |
| exp-0003 | sampled | holdout | statistical | null | 0.97 | passed | 0.0009 | 2.3751079916666678 | Group B mean response exceeds group A beyond label permutation |

## Detail

### exp-0001  Group B mean response exceeds group A beyond label permutation

- status: `passed`
- mode: `sampled` (exposure sampled, coverage 0.0286, inspection risk medium)
- evaluated on: `holdout` (holdout honoured, 98 of 98 held-out rows, scope rows)
- confirmatory: True
- depth: 0
- started: 2026-10-28T22:26:55Z
- duration: 0.532s

**Claim (pre-registered)**

> Group B has a larger mean response than group A by more than random permutation of the group labels would produce.

- falsifier: On the held-out rows, the one-sided permutation p-value for a positive B-minus-A mean difference is at least 0.05, or the observed B-minus-A difference is zero or negative.
- check: statistical  against: null
- predicate: B-minus-A mean difference exceeds the label-permutation null
- object: measurements.csv response values grouped by A and B
- regime: one-sided permutation test, 20,000 label shuffles, alpha=0.05
- p_confirm: 0.97

**Prior.** status `no_prior_source`, cited none. Nearest row by overlap: `None`; the cited row ranks None of None. Vocabulary already in the cited quote: None.

> (no argument recorded)


**Novelty.** status `none`, 0 queries recorded, agent web access True.

**Plan (written before the run)**

> Read measurements.csv from L0, split rows into groups A and B, and compute the
> observed difference in mean response (B minus A). Build a one-sided
> label-permutation null by repeatedly shuffling the group labels across the
> observed responses (20,000 shuffles, fixed seed) and recomputing the B minus A
> mean difference each time. The claim holds when the observed difference exceeds
> the 95th percentile of that null, equivalently when the one-sided permutation
> p-value is below 0.05. The verifier repeats the same computation using only the
> held-out rows and reports the gap between the observed difference and the null
> 95th-percentile threshold. The claim is falsified if, on the held-out rows, the
> B minus A difference is at or below the null 95th percentile (one-sided
> permutation p >= 0.05) or the observed difference is non-positive.

**Result**

```json
{
  "score": null,
  "metrics": {
    "alpha": 0.05,
    "decisive": "one_sided_permutation_p=4.99975e-05",
    "gap": 2.3751079916666678,
    "null_q95": 0.8735583416666668,
    "observed_diff": 3.2486663333333343,
    "permutation_p": 4.999750012499375e-05
  },
  "diagnostics": {
    "evidence": [
      "measurements.csv"
    ],
    "mean_A": 10.177891666666666,
    "mean_B": 13.426558,
    "n_A": 48,
    "n_B": 50,
    "permutations": 20000,
    "seed": 20261028
  },
  "falsifier_triggered": false
}
```

**Conclusion.** On the 98 held-out rows, group B had mean response 13.4266 and group A had mean response 10.1779, a B-minus-A difference of 3.2487. The label-permutation null 95th-percentile difference was 0.8736, giving a one-sided permutation p-value of 4.99975e-05 and an observed-minus-null gap of 2.3751. The difference exceeded the permutation null, so the claim held on the held-out rows.

**Reproduce**

```json
{
  "l0": "l0",
  "python": "3.14.4",
  "platform": "Linux-7.0.0-38-generic-x86_64-with-glibc2.43",
  "command": "python3 experiments/e001_group_permutation/derive.py",
  "hashes": {
    "code": "874b278f3e65a96f2598c63577208f06f35f9bdc02915083143010469d9470e2",
    "verifier": "ab608ea9950051e879be159062a88c5e94ecaf7e1208a27fa43db81f1349090b"
  }
}
```

### exp-0002  Group B mean response exceeds group A beyond label permutation

- status: `passed`
- mode: `sampled` (exposure sampled, coverage 0.0286, inspection risk medium)
- evaluated on: `holdout` (holdout honoured, 98 of 98 held-out rows, scope rows)
- confirmatory: True
- depth: 0
- started: 2026-10-28T22:26:59Z
- duration: 0.55s

**Claim (pre-registered)**

> Group B has a larger mean response than group A by more than random permutation of the group labels would produce.

- falsifier: On the held-out rows, the one-sided permutation p-value for a positive B-minus-A mean difference is at least 0.05, or the observed B-minus-A difference is zero or negative.
- check: statistical  against: null
- predicate: B-minus-A mean difference exceeds the label-permutation null
- object: measurements.csv response values grouped by A and B
- regime: one-sided permutation test, 20,000 label shuffles, alpha=0.05
- p_confirm: 0.97

**Prior.** status `no_prior_source`, cited none. Nearest row by overlap: `None`; the cited row ranks None of None. Vocabulary already in the cited quote: None.

> (no argument recorded)


**Novelty.** status `none`, 0 queries recorded, agent web access True.

**Plan (written before the run)**

> Read measurements.csv from L0, split rows into groups A and B, and compute the
> observed difference in mean response (B minus A). Build a one-sided
> label-permutation null by repeatedly shuffling the group labels across the
> observed responses (20,000 shuffles, fixed seed) and recomputing the B minus A
> mean difference each time. The claim holds when the observed difference exceeds
> the 95th percentile of that null, equivalently when the one-sided permutation
> p-value is below 0.05. The verifier repeats the same computation using only the
> held-out rows and reports the gap between the observed difference and the null
> 95th-percentile threshold. The claim is falsified if, on the held-out rows, the
> B minus A difference is at or below the null 95th percentile (one-sided
> permutation p >= 0.05) or the observed difference is non-positive.

**Result**

```json
{
  "score": null,
  "metrics": {
    "alpha": 0.05,
    "decisive": "one_sided_permutation_p=4.99975e-05",
    "gap": 2.3751079916666678,
    "null_q95": 0.8735583416666668,
    "observed_diff": 3.2486663333333343,
    "permutation_p": 4.999750012499375e-05
  },
  "diagnostics": {
    "evidence": [
      "measurements.csv"
    ],
    "mean_A": 10.177891666666666,
    "mean_B": 13.426558,
    "n_A": 48,
    "n_B": 50,
    "permutations": 20000,
    "seed": 20261028
  },
  "falsifier_triggered": false
}
```

**Conclusion.** On the 98 held-out rows, group B had mean response 13.4266 and group A had mean response 10.1779, a B-minus-A difference of 3.2487. The label-permutation null 95th-percentile difference was 0.8736, giving a one-sided permutation p-value of 4.99975e-05 and an observed-minus-null gap of 2.3751. The difference exceeded the permutation null, so the claim held on the held-out rows.

**Reproduce**

```json
{
  "l0": "l0",
  "python": "3.14.4",
  "platform": "Linux-7.0.0-38-generic-x86_64-with-glibc2.43",
  "command": "python3 experiments/e001_group_permutation/derive.py",
  "hashes": {
    "code": "874b278f3e65a96f2598c63577208f06f35f9bdc02915083143010469d9470e2",
    "verifier": "ab608ea9950051e879be159062a88c5e94ecaf7e1208a27fa43db81f1349090b"
  }
}
```

### exp-0003  Group B mean response exceeds group A beyond label permutation

- status: `passed`
- mode: `sampled` (exposure sampled, coverage 0.0286, inspection risk medium)
- evaluated on: `holdout` (holdout honoured, 98 of 98 held-out rows, scope rows)
- confirmatory: True
- depth: 0
- started: 2026-10-28T22:27:29Z
- duration: 0.566s

**Claim (pre-registered)**

> Group B has a larger mean response than group A by more than random permutation of the group labels would produce.

- falsifier: On the held-out rows, the one-sided permutation p-value for a positive B-minus-A mean difference is at least 0.05, or the observed B-minus-A difference is zero or negative.
- check: statistical  against: null
- predicate: B-minus-A mean difference exceeds the label-permutation null
- object: measurements.csv response values grouped by A and B
- regime: one-sided permutation test, 20,000 label shuffles, alpha=0.05
- p_confirm: 0.97

**Prior.** status `no_prior_source`, cited none. Nearest row by overlap: `None`; the cited row ranks None of None. Vocabulary already in the cited quote: None.

> (no argument recorded)


**Novelty.** status `none`, 0 queries recorded, agent web access True.

**Plan (written before the run)**

> Read measurements.csv from L0, split rows into groups A and B, and compute the
> observed difference in mean response (B minus A). Build a one-sided
> label-permutation null by repeatedly shuffling the group labels across the
> observed responses (20,000 shuffles, fixed seed) and recomputing the B minus A
> mean difference each time. The claim holds when the observed difference exceeds
> the 95th percentile of that null, equivalently when the one-sided permutation
> p-value is below 0.05. The verifier repeats the same computation using only the
> held-out rows and reports the gap between the observed difference and the null
> 95th-percentile threshold. The claim is falsified if, on the held-out rows, the
> B minus A difference is at or below the null 95th percentile (one-sided
> permutation p >= 0.05) or the observed difference is non-positive.

**Result**

```json
{
  "score": null,
  "metrics": {
    "alpha": 0.05,
    "decisive": "one_sided_permutation_p=4.99975e-05",
    "gap": 2.3751079916666678,
    "null_q95": 0.8735583416666668,
    "observed_diff": 3.2486663333333343,
    "permutation_p": 4.999750012499375e-05
  },
  "diagnostics": {
    "evidence": [
      "measurements.csv"
    ],
    "mean_A": 10.177891666666666,
    "mean_B": 13.426558,
    "n_A": 48,
    "n_B": 50,
    "permutations": 20000,
    "seed": 20261028
  },
  "falsifier_triggered": false
}
```

**Conclusion.** On the 98 held-out rows, group B had mean response 13.4266 and group A had mean response 10.1779, a B-minus-A difference of 3.2487. The label-permutation null 95th-percentile difference was 0.8736, giving a one-sided permutation p-value of 4.99975e-05 and an observed-minus-null gap of 2.3751. The difference exceeded the permutation null, so the claim held on the held-out rows.

**Reproduce**

```json
{
  "l0": "l0",
  "python": "3.14.4",
  "platform": "Linux-7.0.0-38-generic-x86_64-with-glibc2.43",
  "command": "python3 experiments/e001_group_permutation/derive.py",
  "hashes": {
    "code": "874b278f3e65a96f2598c63577208f06f35f9bdc02915083143010469d9470e2",
    "verifier": "ab608ea9950051e879be159062a88c5e94ecaf7e1208a27fa43db81f1349090b"
  }
}
```

