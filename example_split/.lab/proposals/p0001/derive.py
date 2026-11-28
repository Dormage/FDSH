#!/usr/bin/env python3
"""Compute the observed B-minus-A mean gap and its label-permutation null."""

import csv
import os
import random
import statistics

EVIDENCE = "measurements.csv"
N_PERMUTATIONS = 20000
ALPHA = 0.05
SEED = 20261028
PRODUCES = "results.csv"


def find_input(l0):
    candidate = os.path.join(l0, EVIDENCE)
    if os.path.isfile(candidate):
        return candidate
    if os.path.isfile(l0):
        return l0
    raise FileNotFoundError("could not find %s under %s" % (EVIDENCE, l0))


def read_rows(path):
    rows = []
    with open(path, newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            group = (row.get("group") or "").strip().upper()
            if group not in ("A", "B"):
                continue
            rows.append((group, float(row["response"])))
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
        "n_permutations": n_permutations,
        "null_min": null[0],
        "null_max": null[-1],
    }


def main():
    l0 = os.environ.get("L0")
    out = os.environ.get("OUT")
    if not l0:
        raise SystemExit("L0 is not set")
    if not out:
        raise SystemExit("OUT is not set")

    rows = read_rows(find_input(l0))
    a = [value for group, value in rows if group == "A"]
    b = [value for group, value in rows if group == "B"]
    if not a or not b:
        raise SystemExit("both groups A and B are required")

    result = permutation_test(a, b)
    os.makedirs(out, exist_ok=True)
    artifact_path = os.path.join(out, PRODUCES)
    with open(artifact_path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["metric", "value"])
        writer.writerow(["n_rows", len(rows)])
        writer.writerow(["n_A", result["n_a"]])
        writer.writerow(["n_B", result["n_b"]])
        writer.writerow(["mean_A", "%.6f" % result["mean_a"]])
        writer.writerow(["mean_B", "%.6f" % result["mean_b"]])
        writer.writerow(["observed_diff_B_minus_A", "%.6f" % result["observed"]])
        writer.writerow(["null_q95_diff", "%.6f" % result["threshold"]])
        writer.writerow(["permutation_p_one_sided", "%.8f" % result["p_value"]])
        writer.writerow(["alpha", "%.4f" % ALPHA])
        writer.writerow(["permutations", result["n_permutations"]])
        writer.writerow(["direction", "B_minus_A"])

    print(
        "n_A=%d n_B=%d observed_diff=%.4f null_q95=%.4f p=%.6g alpha=%.2f"
        % (
            result["n_a"],
            result["n_b"],
            result["observed"],
            result["threshold"],
            result["p_value"],
            ALPHA,
        )
    )


if __name__ == "__main__":
    main()
