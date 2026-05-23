#!/usr/bin/env python3
"""
validate_agent_config.py — Agent YAML / JSON Schema Validator

Usage:
    python scripts/validate_agent_config.py --config agent.yaml
    python scripts/validate_agent_config.py --config agent.yaml --strict

Exits with code 0 on success, 1 on validation failure.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

import jsonschema
import yaml

logger = logging.getLogger(__name__)

# ── Schema definition ──────────────────────────────────────────────────────────
# Keep this in sync with agent.yaml structure.

AGENT_SCHEMA: dict = {
    "$schema": "http://json-schema.org/draft-07/schema#",
    "title": "Agent Configuration",
    "type": "object",
    "required": ["apiVersion", "kind", "metadata", "spec"],
    "properties": {
        "apiVersion": {
            "type": "string",
            "pattern": r"^foundry/v\d+$",
        },
        "kind": {
            "type": "string",
            "enum": ["Agent"],
        },
        "metadata": {
            "type": "object",
            "required": ["name"],
            "properties": {
                "name": {
                    "type": "string",
                    "minLength": 3,
                    "maxLength": 64,
                    "pattern": r"^[a-z0-9][a-z0-9\-]*[a-z0-9]$",
                    "description": "Lowercase alphanumeric + hyphens.",
                },
                "description": {"type": "string", "maxLength": 512},
            },
            "additionalProperties": True,
        },
        "spec": {
            "type": "object",
            "required": ["model", "instructions"],
            "properties": {
                "model": {
                    "type": "string",
                    "enum": [
                        "gpt-4o",
                        "gpt-4o-mini",
                        "gpt-4-turbo",
                        "gpt-35-turbo",
                        "o1-preview",
                        "o1-mini",
                    ],
                },
                "instructions": {"type": "string", "minLength": 10},
                "temperature": {"type": "number", "minimum": 0, "maximum": 2},
                "max_tokens": {"type": "integer", "minimum": 1, "maximum": 128000},
                "top_p": {"type": "number", "minimum": 0, "maximum": 1},
                "tools": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "required": ["type"],
                        "properties": {
                            "type": {
                                "type": "string",
                                "enum": [
                                    "code_interpreter",
                                    "file_search",
                                    "function",
                                ],
                            },
                        },
                    },
                },
                "evaluation": {
                    "type": "object",
                    "properties": {
                        "dataset": {"type": "string"},
                        "metrics": {"type": "array", "items": {"type": "string"}},
                    },
                },
                "version_metadata": {"type": "object"},
            },
            "additionalProperties": True,
        },
    },
}

# ── Validation rules beyond schema ─────────────────────────────────────────────

SAFETY_KEYWORDS_REQUIRED = [
    "grounded",
    "accurate",
    "do not",
    "never",
]


def validate_instructions_safety(instructions: str, strict: bool = False) -> list[str]:
    """
    Heuristic safety check: warn if instructions lack common safety guardrails.
    In strict mode these become errors.
    """
    warnings = []
    instructions_lower = instructions.lower()
    found_keywords = [k for k in SAFETY_KEYWORDS_REQUIRED if k in instructions_lower]
    if not found_keywords and strict:
        warnings.append(
            "Instructions appear to lack safety guardrails. "
            f"Expected at least one of: {SAFETY_KEYWORDS_REQUIRED}"
        )
    return warnings


def validate_tool_names_unique(tools: list[dict]) -> list[str]:
    """Ensure function tool names are unique."""
    errors = []
    fn_names = [
        t["function"]["name"]
        for t in tools
        if t.get("type") == "function" and "function" in t
    ]
    duplicates = {n for n in fn_names if fn_names.count(n) > 1}
    for name in duplicates:
        errors.append(f"Duplicate function tool name: '{name}'")
    return errors


def validate_eval_dataset_exists(dataset_path: str, config_dir: Path) -> list[str]:
    """Warn if the declared evaluation dataset does not exist on disk."""
    warnings = []
    resolved = config_dir / dataset_path
    if not resolved.exists():
        warnings.append(
            f"Evaluation dataset '{dataset_path}' not found at '{resolved}'. "
            "Create it before running CI."
        )
    return warnings


# ── Main entry point ───────────────────────────────────────────────────────────

def main() -> None:
    parser = argparse.ArgumentParser(description="Validate agent.yaml configuration.")
    parser.add_argument(
        "--config",
        required=True,
        type=Path,
        help="Path to the agent configuration file (YAML or JSON).",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Treat warnings as errors.",
    )
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    config_path: Path = args.config
    if not config_path.exists():
        logger.error("Configuration file not found: %s", config_path)
        sys.exit(1)

    # Load YAML or JSON
    with config_path.open() as fh:
        raw = fh.read()

    try:
        if config_path.suffix in (".yaml", ".yml"):
            config = yaml.safe_load(raw)
        else:
            config = json.loads(raw)
    except (yaml.YAMLError, json.JSONDecodeError) as exc:
        logger.error("Failed to parse config file: %s", exc)
        sys.exit(1)

    errors: list[str] = []
    warnings: list[str] = []

    # 1. JSON Schema validation
    validator = jsonschema.Draft7Validator(AGENT_SCHEMA)
    for error in sorted(validator.iter_errors(config), key=lambda e: e.path):
        errors.append(f"Schema: {'.'.join(str(p) for p in error.path) or 'root'}: {error.message}")

    spec = config.get("spec", {})

    # 2. Safety check on instructions
    if "instructions" in spec:
        issues = validate_instructions_safety(spec["instructions"], strict=args.strict)
        if args.strict:
            errors.extend(issues)
        else:
            warnings.extend(issues)

    # 3. Tool name uniqueness
    if "tools" in spec:
        errors.extend(validate_tool_names_unique(spec["tools"]))

    # 4. Eval dataset existence
    if "evaluation" in spec and "dataset" in spec["evaluation"]:
        ds_issues = validate_eval_dataset_exists(
            spec["evaluation"]["dataset"], config_path.parent
        )
        if args.strict:
            errors.extend(ds_issues)
        else:
            warnings.extend(ds_issues)

    # ── Report ─────────────────────────────────────────────────────────────────
    for w in warnings:
        logger.warning("WARNING: %s", w)

    if errors:
        for e in errors:
            logger.error("ERROR: %s", e)
        logger.error("Validation FAILED — %d error(s), %d warning(s)", len(errors), len(warnings))
        sys.exit(1)

    logger.info(
        "Validation PASSED — 0 errors, %d warning(s) for '%s'",
        len(warnings),
        config_path,
    )


if __name__ == "__main__":
    main()
