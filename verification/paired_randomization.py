#!/usr/bin/env python3
"""Reviewed reference *template* for a paired, cluster-level randomization test.

This program recomputes from the held-out CSV and ignores the agent's artifact.
It is suitable only when sign exchangeability at the declared cluster (usually
independent plate) is justified BEFORE testing. It does not establish that
assumption or validate the measurement pipeline. Review and pin this verifier
and its experiment parameters before use; a code hash is not scientific review.

Required params: data_file, unit_column, cluster_column, treatment_column,
baseline_column, minimum_effect, alpha, family_size, seed, permutations.
Every row must be finite and complete. Equal-weight unit means are averaged
within independent clusters; clusters receive equal weight. No edge-level
pseudoreplication or silent complete-case selection is permitted.
"""

import csv
import hashlib
import itertools
import json
import math
from pathlib import Path
import random
import statistics
import sys


def numeric(value, name):
    if isinstance(value, bool):
        raise ValueError(f"{name} is boolean, not a measurement")
    try:
        value = float(value)
    except (ValueError, TypeError) as exc:
        raise ValueError(f"missing or nonnumeric {name}") from exc
    if not math.isfinite(value):
        raise ValueError(f"nonfinite {name}")
    return value


def positive_int(value, name, minimum=1):
    if type(value) is not int or value < minimum:
        raise ValueError(f"{name} must be an integer >= {minimum}")
    return value


def evaluate(payload):
    params = payload["params"]
    names = ("data_file", "unit_column", "cluster_column", "treatment_column", "baseline_column")
    if any(not isinstance(params.get(name), str) or not params[name].strip() for name in names):
        raise ValueError("declare file and all unit, cluster, treatment and baseline columns")
    if params["treatment_column"] == params["baseline_column"]:
        raise ValueError("treatment and baseline columns must be distinct")
    if payload.get("claim", {}).get("scope") != "rows":
        raise ValueError("this verifier requires a rows-scoped paired comparison")
    if payload.get("claim", {}).get("evidence") != [params["data_file"]]:
        raise ValueError("declare exactly the paired CSV as evidence; use another verifier for composite evidence")
    base = Path(payload["holdout"]).resolve()
    path = (base / params["data_file"]).resolve()
    if (Path(params["data_file"]).is_absolute() or not path.is_relative_to(base)
            or not path.is_file()):
        raise ValueError("held-out CSV is unavailable; never fall back to development/full data")
    alpha = numeric(params["alpha"], "alpha")
    minimum = numeric(params["minimum_effect"], "minimum_effect")
    if not 0 < alpha < 1:
        raise ValueError("alpha must be strictly between zero and one")
    family = positive_int(params["family_size"], "family_size")
    permutations = positive_int(params["permutations"], "permutations", 999)
    if permutations > 1000000:
        raise ValueError("permutations exceeds the reference implementation's fixed budget")
    if type(params["seed"]) is not int:
        raise ValueError("seed must be a fixed integer")
    units, unit_cluster, row_count = {}, {}, 0
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        required = {params[name] for name in names if name != "data_file"}
        if not reader.fieldnames or not required <= set(reader.fieldnames):
            raise ValueError("CSV does not contain every declared column")
        if len(reader.fieldnames) != len(set(reader.fieldnames)):
            raise ValueError("CSV has duplicate column names")
        for row in reader:
            row_count += 1
            unit = (row[params["unit_column"]] or "").strip()
            cluster = (row[params["cluster_column"]] or "").strip()
            if not unit or not cluster or cluster.lower() in ("unknown", "na", "n/a", "null"):
                raise ValueError("missing independent-unit/cluster IDs; inference must not invent them")
            if unit in unit_cluster and unit_cluster[unit] != cluster:
                raise ValueError("the same biological unit maps to more than one cluster")
            unit_cluster[unit] = cluster
            treatment = numeric(row[params["treatment_column"]], "treatment")
            baseline = numeric(row[params["baseline_column"]], "baseline")
            difference = treatment - baseline
            if not math.isfinite(difference):
                raise ValueError("numeric overflow in paired difference")
            units.setdefault(unit, []).append(difference)
    clusters = {}
    for unit, values in units.items():
        clusters.setdefault(unit_cluster[unit], []).append(statistics.fmean(values))
    differences = [statistics.fmean(clusters[key]) for key in sorted(clusters)]
    n = len(differences)
    if n < 5:
        raise ValueError("fewer than five independent clusters; supply more data or a different justified design")
    if any(not math.isfinite(value) for value in differences):
        raise ValueError("numeric overflow in differences")
    effect = statistics.fmean(differences)
    centered = [value - minimum for value in differences]
    if any(not math.isfinite(value) for value in centered):
        raise ValueError("numeric overflow relative to the minimum effect")
    observed = statistics.fmean(centered)
    # The comparison must not change when the measurement unit changes.
    # An absolute floor of 1 would make tiny physical quantities all ties.
    tolerance = 1e-12 * max(abs(value) for value in centered)
    extreme, draws = 0, 0
    if n <= 16:
        for signs in itertools.product((-1, 1), repeat=n):
            statistic = statistics.fmean(sign * value for sign, value in zip(signs, centered))
            extreme += statistic >= observed - tolerance
            draws += 1
        p_value = extreme / draws
        method = "exact_cluster_sign_flip"
    else:
        rng = random.Random(params["seed"])
        for _ in range(permutations):
            statistic = statistics.fmean(value if rng.getrandbits(1) else -value for value in centered)
            extreme += statistic >= observed - tolerance
        draws = permutations
        # A Monte Carlo p-value is never zero; include the observed arrangement.
        p_value = (extreme + 1) / (draws + 1)
        method = "monte_carlo_cluster_sign_flip"
    threshold = alpha / family
    passed = p_value <= threshold and effect > minimum
    bootstrap_rng = random.Random(params["seed"] + 104729)
    bootstrap = sorted(statistics.fmean(bootstrap_rng.choices(differences, k=n)) for _ in range(2000))
    # A descriptive cluster bootstrap interval, not an alternative pass criterion.
    def quantile(p):
        index = p * (len(bootstrap) - 1)
        lower, upper = math.floor(index), math.ceil(index)
        return bootstrap[lower] + (index - lower) * (bootstrap[upper] - bootstrap[lower])
    return {"passed": passed, "falsifier_triggered": effect <= minimum,
            "evaluated_on": "holdout", "holdout_n": row_count,
            "metrics": {"gap": effect - minimum, "effect": effect,
                        "minimum_effect": minimum, "p_value": p_value,
                        "bootstrap_ci95_low": quantile(0.025), "bootstrap_ci95_high": quantile(0.975),
                        "alpha_per_test": threshold, "n_units": len(units), "n_clusters": n,
                        "decisive": f"cluster_mean_difference={effect:.12g}; p={p_value:.12g}; alpha={threshold:.12g}"},
            "diagnostics": {"method": method, "draws": draws, "seed": params["seed"],
                            "family_size": family, "weighting": "equal units within equal-weight clusters",
                            "interval_method": "2000-draw cluster percentile bootstrap; descriptive only",
                            "minimum_attainable_p": 1 / (draws if n <= 16 else draws + 1),
                            "alpha_reachable_at_this_budget": threshold >= 1 / (draws if n <= 16 else draws + 1),
                            "input_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                            "null_assumption": "cluster sign exchangeability about the prespecified minimum effect",
                            "artifact_used": False},
            "conclusion": ("The prespecified paired cluster comparison is supported under the declared "
                           "exchangeability model and Bonferroni family threshold." if passed else
                           "The prespecified paired cluster comparison is not supported. This does not "
                           "establish equivalence or disprove the biological mechanism.")}


def main():
    try:
        payload = json.load(sys.stdin, parse_constant=lambda value: (_ for _ in ()).throw(
            ValueError(f"nonfinite JSON: {value}")))
        result = evaluate(payload)
        print(json.dumps(result, allow_nan=False))
    except (KeyError, TypeError, ValueError, OSError, OverflowError) as exc:
        print(f"paired_randomization: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
