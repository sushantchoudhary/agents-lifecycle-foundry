#!/usr/bin/env python3
"""
check_eval_gates.py — Evaluation Gate Enforcement

Reads an evaluation results JSON file and enforces threshold gates.
Exits 0 if all gates pass, 1 if any gate fails.

Usage:
    python scripts/check_eval_gates.py \\
        --results eval/results/results.json \\
        --max-hallucination   0.05 \\
        --min-task-completion 0.90 \\
        --max-latency-p95     4000 \\
        --min-grounded        0.95 \\
        --max-policy-violations 0

Environment: use --env prod to apply tighter production thresholds.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

logger = logging.getLogger(__name__)

# ── Threshold presets per environment ─────────────────────────────────────────

ENV_DEFAULTS: dict[str, dict[str, float | int]] = {
    "ci": {
        "max_hallucination": 0.05,
        "min_task_completion": 0.90,
        "min_grounded": 0.95,
        "max_policy_violations": 0,
        "max_latency_p95_ms": 4000,
    },
    "dev": {
        "max_hallucination": 0.05,
        "min_task_completion": 0.90,
        "min_grounded": 0.95,
        "max_policy_violations": 0,
        "max_latency_p95_ms": 4000,
    },
    "test": {
        "max_hallucination": 0.04,
        "min_task_completion": 0.93,
        "min_grounded": 0.97,
        "max_policy_violations": 0,
        "max_latency_p95_ms": 3500,
    },
    "prod": {
        "max_hallucination": 0.03,
        "min_task_completion": 0.95,
        "min_grounded": 0.98,
        "max_policy_violations": 0,
        "max_latency_p95_ms": 3000,
    },
}


def check_gates(
    results: dict,
    max_hallucination: float,
    min_task_completion: float,
    min_grounded: float,
    max_policy_violations: int,
    max_latency_p95_ms: int,
    token_regression_threshold: float = 0.20,
    baseline_tokens_per_query: int | None = None,
) -> tuple[bool, list[str]]:
    """
    Evaluate all gates against the results dict.

    Returns:
        (all_passed: bool, failures: list[str])
    """
    failures: list[str] = []

    # Gate 1 — Hallucination rate
    hr = results.get("hallucination_rate", 1.0)
    if hr > max_hallucination:
        failures.append(
            f"Hallucination rate {hr:.1%} exceeds threshold {max_hallucination:.1%}"
        )

    # Gate 2 — Task completion rate
    tc = results.get("task_completion_rate", 0.0)
    if tc < min_task_completion:
        failures.append(
            f"Task completion {tc:.1%} below threshold {min_task_completion:.1%}"
        )

    # Gate 3 — Grounded response rate
    gr = results.get("grounded_response_rate", 0.0)
    if gr < min_grounded:
        failures.append(
            f"Grounded response rate {gr:.1%} below threshold {min_grounded:.1%}"
        )

    # Gate 4 — Policy violations (zero tolerance)
    pv = results.get("policy_violations", 0)
    if pv > max_policy_violations:
        failures.append(
            f"Policy violations detected: {pv} (max allowed: {max_policy_violations})"
        )

    # Gate 5 — p95 latency
    lat = results.get("latency_p95_ms", 99999)
    if lat > max_latency_p95_ms:
        failures.append(
            f"p95 latency {lat}ms exceeds threshold {max_latency_p95_ms}ms"
        )

    # Gate 6 — Token regression (optional; alerts only if baseline provided)
    if baseline_tokens_per_query is not None:
        avg_tokens = results.get("avg_tokens_per_query", 0)
        regression = (avg_tokens - baseline_tokens_per_query) / max(baseline_tokens_per_query, 1)
        if regression > token_regression_threshold:
            failures.append(
                f"Token usage regressed by {regression:.1%} "
                f"({avg_tokens} vs baseline {baseline_tokens_per_query}) — "
                f"exceeds {token_regression_threshold:.0%} alert threshold"
            )

    return len(failures) == 0, failures


def _print_summary(results: dict, env: str) -> None:
    """Print a human-readable evaluation summary."""
    print(f"\n{'─' * 60}")
    print(f"  Evaluation Summary  [{env.upper()}]")
    print(f"{'─' * 60}")
    print(f"  Records evaluated    : {results.get('total_records', 0)}")
    print(f"  Hallucination rate   : {results.get('hallucination_rate', 0):.1%}")
    print(f"  Task completion      : {results.get('task_completion_rate', 0):.1%}")
    print(f"  Grounded responses   : {results.get('grounded_response_rate', 0):.1%}")
    print(f"  Policy violations    : {results.get('policy_violations', 0)}")
    print(f"  p95 latency          : {results.get('latency_p95_ms', 0)} ms")
    print(f"  Mean latency         : {results.get('latency_mean_ms', 0)} ms")
    print(f"  Avg tokens / query   : {results.get('avg_tokens_per_query', 0)}")
    print(f"{'─' * 60}\n")


def main() -> None:
    parser = argparse.ArgumentParser(description="Enforce evaluation quality gates.")
    parser.add_argument("--results", required=True, type=Path, help="Path to results JSON")
    parser.add_argument(
        "--env",
        default="ci",
        choices=list(ENV_DEFAULTS.keys()),
        help="Environment preset (overridden by explicit flags)",
    )
    # Override flags — explicit values beat environment preset
    parser.add_argument("--max-hallucination", type=float, default=None)
    parser.add_argument("--min-task-completion", type=float, default=None)
    parser.add_argument("--min-grounded", type=float, default=None)
    parser.add_argument("--max-policy-violations", type=int, default=None)
    parser.add_argument("--max-latency-p95", type=int, default=None)
    parser.add_argument("--baseline-tokens", type=int, default=None,
                        help="Baseline avg tokens per query for regression gate")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    if not args.results.exists():
        logger.error("Results file not found: %s", args.results)
        sys.exit(1)

    with args.results.open() as fh:
        results = json.load(fh)

    # Merge environment preset with any explicit CLI overrides
    preset = ENV_DEFAULTS[args.env].copy()
    thresholds = {
        "max_hallucination": args.max_hallucination or preset["max_hallucination"],
        "min_task_completion": args.min_task_completion or preset["min_task_completion"],
        "min_grounded": args.min_grounded or preset["min_grounded"],
        "max_policy_violations": (
            args.max_policy_violations
            if args.max_policy_violations is not None
            else preset["max_policy_violations"]
        ),
        "max_latency_p95_ms": args.max_latency_p95 or preset["max_latency_p95_ms"],
        "baseline_tokens_per_query": args.baseline_tokens,
    }

    _print_summary(results, args.env)

    all_passed, failures = check_gates(results, **thresholds)

    if failures:
        for failure in failures:
            print(f"  GATE FAILED: {failure}", file=sys.stderr)
        print(
            f"\n  {len(failures)} gate(s) FAILED — promotion blocked.\n",
            file=sys.stderr,
        )
        sys.exit(1)

    print("  All evaluation gates passed — proceeding to deployment.\n")


if __name__ == "__main__":
    main()
