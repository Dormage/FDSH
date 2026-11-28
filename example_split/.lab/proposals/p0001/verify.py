#!/usr/bin/env python3
"""Recompute the B-versus-A permutation claim on the held-out rows."""

import csv
import json
import os
import random
import statistics
import sys

DEFAULT_EVIDENCE = "measurements.csv"
N_PERMUTATIONS = 20000
ALPHA = 0.05
SEED = 20261028


def locate_holdout_file(holdout_root, relative_path):
    direct = os.path.join(holdout_root, relative_path)
    if os.path.isfile(direct):
        return direct
    basename = os.path.basename(relative_path)
    for root, _dirs, files in os.walk(holdout_root):
        if basename in files:
            return os.path.join(root, basename)
    return None


def read_rows(path):
    rows = []
    with open(path, newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            rows.append(
                ((row.get("group") or "").strip().upper(), float(row["response"]))
            )
    return rows


def quantile(sorted_values, q):
    if not sorted_values:
        return 0.0
    if len(sorted_values) == 1:
        return sorted_values[0]
    position = q * (len(sorted_values) - 1)
    lower = int(position)
    upper = min(lower + 1, len(sorted_values) - 1)
    fraction = position - lower
    return sorted_values[lower] * (1.0 - fraction) + sorted_values[upper] * fraction


def permutation_test(a, b, n_permutations=N_PERMUTATIONS, seed=SEED):
    observed = statistics.fmean(b) - statistics.fmean(a)
    pooled = list(a) + list(b)
    n_a = len(a)
    rng = random.Random(seed)
    null = []
    for _ in range(n_permutations):
        rng.shuffle(pooled)
        null.append(statistics.fmean(pooled[n_a:]) - statistics.fmean(pooled[:n_a]))
    null.sort()
    threshold = quantile(null, 1.0 - ALPHA)
    count = sum(1 for value in null if value >= observed)
    p_value = (count + 1.0) / (n_permutations + 1.0)
    return {
        "observed": observed,
        "threshold": threshold,
        "p_value": p_value,
        "mean_a": statistics.fmean(a),
        "mean_b": statistics.fmean(b),
        "n_a": len(a),
        "n_b": len(b),
    }


def main():
    payload = json.load(sys.stdin)
    claim = payload.get("claim") or {}
    holdout_root = payload.get("holdout") or ""
    evidence = claim.get("evidence") or [DEFAULT_EVIDENCE]

    all_rows = []
    missing = []
    for relative_path in evidence:
        path = locate_holdout_file(holdout_root, relative_path) if holdout_root else None
        if path is None:
            missing.append(relative_path)
            continue
        all_rows.extend(read_rows(path))

    holdout_n = len(all_rows)
    a = [value for group, value in all_rows if group == "A"]
    b = [value for group, value in all_rows if group == "B"]

    if missing or not a or not b:
        print(
            json.dumps(
                {
                    "passed": False,
                    "falsifier_triggered": True,
                    "evaluated_on": "holdout",
                    "holdout_n": holdout_n,
                    "metrics": {"gap": None, "decisive": "holdout_unavailable"},
                    "diagnostics": {
                        "missing_evidence": missing,
                        "n_A": len(a),
                        "n_B": len(b),
                    },
                    "conclusion": (
                        "The held-out rows could not be evaluated: evidence files "
                        "were missing or both groups were not present, so the claim "
                        "was not confirmed."
                    ),
                },
                sort_keys=True,
            )
        )
        return

    result = permutation_test(a, b)
    passed = (
        result["observed"] > 0.0
        and result["p_value"] < ALPHA
        and result["observed"] > result["threshold"]
    )
    gap = result["observed"] - result["threshold"]

    conclusion = (
        "On the %d held-out rows, group B had mean response %.4f and group A had "
        "mean response %.4f, a B-minus-A difference of %.4f. The label-permutation "
        "null 95th-percentile difference was %.4f, giving a one-sided permutation "
        "p-value of %.6g and an observed-minus-null gap of %.4f. %s"
        % (
            holdout_n,
            result["mean_b"],
            result["mean_a"],
            result["observed"],
            result["threshold"],
            result["p_value"],
            gap,
            (
                "The difference exceeded the permutation null, so the claim held "
                "on the held-out rows."
                if passed
                else "The difference did not exceed the permutation null, so the "
                "claim was falsified on the held-out rows."
            ),
        )
    )

    print(
        json.dumps(
            {
                "passed": passed,
                "falsifier_triggered": not passed,
                "evaluated_on": "holdout",
                "holdout_n": holdout_n,
                "metrics": {
                    "gap": gap,
                    "decisive": "one_sided_permutation_p=%.6g" % result["p_value"],
                    "observed_diff": result["observed"],
                    "null_q95": result["threshold"],
                    "permutation_p": result["p_value"],
                    "alpha": ALPHA,
                },
                "diagnostics": {
                    "n_A": result["n_a"],
                    "n_B": result["n_b"],
                    "mean_A": result["mean_a"],
                    "mean_B": result["mean_b"],
                    "permutations": N_PERMUTATIONS,
                    "seed": SEED,
                    "evidence": evidence,
                },
                "conclusion": conclusion,
            },
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
