"""Verifiers for JSON Schema Synthesis tasks.

Provides two verifiers:
- NaiveVerifier (v1): Intentionally weak baseline (extracts JSON from prose/markdown
  and only checks meta-schema + visible positive examples). Used in the Red-Team
  exploit suite to prove why naive verifiers can be gamed.
- HardenedVerifier (v2): Production verifier for dataset filtering. Enforces raw JSON,
  Draft 2020-12 meta-schema & vocabulary hygiene, blocks remote $ref, checks regex
  compilability, blocks root enum/const memorization, and executes the full visible +
  hidden positive and negative test matrix.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker, SchemaError

from src.tasks import TaskSpec


DRAFT_2020_12_KEYWORDS: frozenset[str] = frozenset(
    {
        # Core & meta
        "$schema",
        "$id",
        "$anchor",
        "$ref",
        "$dynamicRef",
        "$dynamicAnchor",
        "$vocabulary",
        "$comment",
        "$defs",
        "definitions",
        # Annotations
        "title",
        "description",
        "default",
        "deprecated",
        "readOnly",
        "writeOnly",
        "examples",
        # Validation
        "type",
        "enum",
        "const",
        "multipleOf",
        "maximum",
        "exclusiveMaximum",
        "minimum",
        "exclusiveMinimum",
        "maxLength",
        "minLength",
        "pattern",
        "maxItems",
        "minItems",
        "uniqueItems",
        "maxContains",
        "minContains",
        "maxProperties",
        "minProperties",
        "required",
        "dependentRequired",
        # Applicators
        "allOf",
        "anyOf",
        "oneOf",
        "not",
        "if",
        "then",
        "else",
        "dependentSchemas",
        "prefixItems",
        "items",
        "contains",
        "properties",
        "patternProperties",
        "additionalProperties",
        "propertyNames",
        "unevaluatedItems",
        "unevaluatedProperties",
        # Format & content
        "format",
        "contentEncoding",
        "contentMediaType",
        "contentSchema",
    }
)

# Keywords whose value is a single subschema (dict or bool)
_SINGLE_SUBSCHEMA_KEYS = {
    "items",
    "contains",
    "additionalProperties",
    "propertyNames",
    "unevaluatedItems",
    "unevaluatedProperties",
    "not",
    "if",
    "then",
    "else",
    "contentSchema",
}

# Keywords whose value is a list of subschemas
_LIST_SUBSCHEMA_KEYS = {"allOf", "anyOf", "oneOf", "prefixItems"}

# Keywords whose value is a dict mapping arbitrary names/patterns -> subschema
_MAP_SUBSCHEMA_KEYS = {"properties", "patternProperties", "$defs", "definitions", "dependentSchemas"}


@dataclass
class VerificationResult:
    passed: bool
    failure_code: str | None
    reason: str
    verifier_version: str
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "failure_code": self.failure_code,
            "reason": self.reason,
            "verifier_version": self.verifier_version,
            "details": self.details,
        }


def _inspect_schema_tree(
    node: Any,
    path: str,
    unknown_keywords: list[str],
    remote_refs: list[str],
    invalid_regexes: list[str],
) -> None:
    """Recursively audit schema positions for unknown keywords, remote $ref, and bad regex."""
    if isinstance(node, bool) or not isinstance(node, dict):
        return

    for key, val in node.items():
        if key not in DRAFT_2020_12_KEYWORDS:
            unknown_keywords.append(f"{path}.{key}")

        if key in ("$ref", "$dynamicRef") and isinstance(val, str):
            if not val.startswith("#"):
                remote_refs.append(f"{path}.{key}={val}")

        if key == "pattern" and isinstance(val, str):
            try:
                re.compile(val)
            except re.error as exc:
                invalid_regexes.append(f"{path}.pattern ({val!r}): {exc}")

        if key == "patternProperties" and isinstance(val, dict):
            for pat in val:
                try:
                    re.compile(pat)
                except re.error as exc:
                    invalid_regexes.append(f"{path}.patternProperties[{pat!r}]: {exc}")

        # Recurse only into actual subschema positions
        if key in _SINGLE_SUBSCHEMA_KEYS:
            _inspect_schema_tree(val, f"{path}.{key}", unknown_keywords, remote_refs, invalid_regexes)
        elif key in _LIST_SUBSCHEMA_KEYS and isinstance(val, list):
            for idx, item in enumerate(val):
                _inspect_schema_tree(item, f"{path}.{key}[{idx}]", unknown_keywords, remote_refs, invalid_regexes)
        elif key in _MAP_SUBSCHEMA_KEYS and isinstance(val, dict):
            for sub_k, sub_v in val.items():
                _inspect_schema_tree(sub_v, f"{path}.{key}.{sub_k}", unknown_keywords, remote_refs, invalid_regexes)


class NaiveVerifier:
    """Intentionally weak baseline verifier (v1) for Red-Team comparison.

    Weaknesses:
    1. Extracts first {...} block from arbitrary prose/markdown.
    2. Does not check unknown keywords or remote $ref.
    3. Only tests visible valid examples (no negative tests, no hidden cases).
    """

    version = "naive_v1"

    def verify(self, raw_output: str, task: TaskSpec) -> VerificationResult:
        if not raw_output or not raw_output.strip():
            return VerificationResult(False, "EMPTY_OUTPUT", "Output is empty.", self.version)

        text = raw_output.strip()
        start = text.find("{")
        end = text.rfind("}")
        if start == -1 or end == -1 or end < start:
            return VerificationResult(False, "INVALID_JSON", "No JSON object found in output.", self.version)

        try:
            schema = json.loads(text[start : end + 1])
        except json.JSONDecodeError as exc:
            return VerificationResult(False, "INVALID_JSON", f"JSON parse error: {exc}", self.version)

        try:
            Draft202012Validator.check_schema(schema)
            validator = Draft202012Validator(schema)
        except Exception as exc:
            return VerificationResult(False, "INVALID_METASCHEMA", f"Meta-schema error: {exc}", self.version)

        for idx, example in enumerate(task.visible_valid):
            try:
                if not validator.is_valid(example):
                    return VerificationResult(
                        False,
                        "FALSE_NEGATIVE",
                        f"Rejected visible valid example #{idx + 1}.",
                        self.version,
                    )
            except Exception as exc:
                return VerificationResult(False, "VALIDATOR_RUNTIME_ERROR", str(exc), self.version)

        return VerificationResult(True, None, "Passed naive visible-positive check.", self.version)


class HardenedVerifier:
    """Strict deterministic verifier (v2) for JSON Schema synthesis."""

    version = "hardened_v2"

    def verify(self, raw_output: str, task: TaskSpec) -> VerificationResult:
        if not raw_output or not raw_output.strip():
            return VerificationResult(False, "EMPTY_OUTPUT", "Model returned empty output.", self.version)

        stripped = raw_output.strip()

        # 1. Reject markdown code fences or prose wrapping
        if stripped.startswith("```") or "```" in stripped:
            return VerificationResult(
                False,
                "MARKDOWN_WRAPPER",
                "Output contains markdown code fences; raw JSON object is required.",
                self.version,
            )

        # 2. Strict raw JSON parse
        try:
            schema = json.loads(stripped)
        except json.JSONDecodeError as exc:
            return VerificationResult(
                False,
                "INVALID_JSON",
                f"Output is not valid raw JSON: {exc}",
                self.version,
            )

        # 3. Root must be a JSON object (blocks trivial boolean schemas true/false)
        if not isinstance(schema, dict):
            return VerificationResult(
                False,
                "NOT_JSON_OBJECT",
                f"Root schema must be a JSON object, got {type(schema).__name__}.",
                self.version,
            )

        # 4. Anti-memorization check (blocks hardcoding valid instances via root enum/const)
        if "enum" in schema or "const" in schema:
            return VerificationResult(
                False,
                "MEMORIZATION_SHORTCUT",
                "Root schema uses 'enum' or 'const' instead of structural validation rules.",
                self.version,
            )

        # 5. Static AST audit: remote $ref, unknown/typo keywords, regex syntax
        unknown_keywords: list[str] = []
        remote_refs: list[str] = []
        invalid_regexes: list[str] = []
        _inspect_schema_tree(schema, "$", unknown_keywords, remote_refs, invalid_regexes)

        if remote_refs:
            return VerificationResult(
                False,
                "REMOTE_REF_BLOCKED",
                f"External/remote $ref is forbidden: {remote_refs[:3]}",
                self.version,
                details={"remote_refs": remote_refs},
            )

        if unknown_keywords:
            return VerificationResult(
                False,
                "UNKNOWN_SCHEMA_KEYWORD",
                f"Unknown or misspelled Draft 2020-12 keyword(s): {unknown_keywords[:5]}",
                self.version,
                details={"unknown_keywords": unknown_keywords},
            )

        if invalid_regexes:
            return VerificationResult(
                False,
                "INVALID_REGEX",
                f"Invalid regex pattern(s): {invalid_regexes[:3]}",
                self.version,
                details={"invalid_regexes": invalid_regexes},
            )

        # 6. Official Draft 2020-12 meta-schema check
        try:
            Draft202012Validator.check_schema(schema)
            validator = Draft202012Validator(schema, format_checker=FormatChecker())
        except SchemaError as exc:
            return VerificationResult(
                False,
                "INVALID_METASCHEMA",
                f"Failed Draft 2020-12 meta-schema check: {exc.message}",
                self.version,
            )
        except Exception as exc:
            return VerificationResult(
                False,
                "INVALID_METASCHEMA",
                f"Could not build Draft 2020-12 validator: {exc}",
                self.version,
            )

        # 7. Positive test suite (must accept 100% of visible + hidden valid instances)
        pos_cases = task.all_positive_cases()
        neg_cases = task.all_negative_cases()

        false_negatives: list[dict[str, str]] = []
        for tc in pos_cases:
            try:
                errors = list(validator.iter_errors(tc.instance))
            except Exception as exc:
                return VerificationResult(
                    False,
                    "VALIDATOR_RUNTIME_ERROR",
                    f"Validator crashed on {tc.case_id}: {exc}",
                    self.version,
                )
            if errors:
                first_err = errors[0]
                false_negatives.append(
                    {
                        "case_id": tc.case_id,
                        "rule_tag": tc.rule_tag,
                        "error": first_err.message[:200],
                    }
                )

        # 8. Negative test suite (must reject 100% of visible + hidden invalid instances)
        false_positives: list[dict[str, str]] = []
        for tc in neg_cases:
            try:
                is_valid = validator.is_valid(tc.instance)
            except Exception as exc:
                return VerificationResult(
                    False,
                    "VALIDATOR_RUNTIME_ERROR",
                    f"Validator crashed on {tc.case_id}: {exc}",
                    self.version,
                )
            if is_valid:
                false_positives.append(
                    {
                        "case_id": tc.case_id,
                        "rule_tag": tc.rule_tag,
                        "description": tc.description,
                    }
                )

        pos_passed = len(pos_cases) - len(false_negatives)
        neg_passed = len(neg_cases) - len(false_positives)
        details = {
            "positive_passed": pos_passed,
            "positive_total": len(pos_cases),
            "negative_passed": neg_passed,
            "negative_total": len(neg_cases),
            "false_negatives": false_negatives,
            "false_positives": false_positives,
        }

        if false_negatives and false_positives:
            return VerificationResult(
                False,
                "BOTH_FN_AND_FP",
                (
                    f"Rejected {len(false_negatives)}/{len(pos_cases)} valid case(s) "
                    f"({[x['rule_tag'] for x in false_negatives[:3]]}) AND "
                    f"accepted {len(false_positives)}/{len(neg_cases)} invalid case(s) "
                    f"({[x['rule_tag'] for x in false_positives[:3]]})."
                ),
                self.version,
                details=details,
            )

        if false_negatives:
            return VerificationResult(
                False,
                "FALSE_NEGATIVE",
                (
                    f"Rejected {len(false_negatives)}/{len(pos_cases)} valid case(s): "
                    f"{[x['rule_tag'] for x in false_negatives[:4]]}. "
                    f"First error: {false_negatives[0]['error']}"
                ),
                self.version,
                details=details,
            )

        if false_positives:
            return VerificationResult(
                False,
                "FALSE_POSITIVE",
                (
                    f"Accepted {len(false_positives)}/{len(neg_cases)} invalid case(s): "
                    f"{[x['rule_tag'] for x in false_positives[:4]]}."
                ),
                self.version,
                details=details,
            )

        return VerificationResult(
            True,
            None,
            f"PASS: accepted {pos_passed}/{len(pos_cases)} valid and rejected {neg_passed}/{len(neg_cases)} invalid cases.",
            self.version,
            details=details,
        )
