"""Deterministic procedural JSON Schema task generator with reference solutions.

Each seed deterministically produces a TaskSpec with:
- A natural-language contract specification (without spoon-feeding raw regexes)
- Visible valid/invalid examples (shown to the model)
- Hidden positive & negative test instances (used by HardenedVerifier)
- A canonical Draft 2020-12 reference_schema guaranteed to pass 100% of cases

Difficulty tiers:
- easy   (seeds 1..6)  : typed fields, natural-language ID/tag patterns, bounds,
                         exclusiveMinimum, uniqueItems, additionalProperties: false.
- medium (seeds 7..12) : Draft 2020-12 fixed-length heterogeneous tuple (prefixItems +
                         items: false + minItems), nullable bounded string, dependentSchemas,
                         if/then/else conditional required/forbidden, nested items array.
- hard   (seeds 13..18): 3-way mutually exclusive discriminated union, contains + minContains +
                         maxContains, patternProperties with min/maxProperties, recursive
                         $defs/$ref child nodes, multipleOf + exclusiveMinimum.
"""

from __future__ import annotations

import copy
import random
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class TestCase:
    case_id: str
    instance: Any
    expected_valid: bool
    rule_tag: str
    description: str


@dataclass(frozen=True)
class TaskSpec:
    seed: int
    task_id: str
    difficulty: str  # "easy" | "medium" | "hard"
    domain: str
    title: str
    specification: str
    visible_valid: list[dict[str, Any]]
    visible_invalid: list[dict[str, Any]]
    hidden_positive: list[TestCase]
    hidden_negative: list[TestCase]
    reference_schema: dict[str, Any]
    metadata: dict[str, Any] = field(default_factory=dict)

    def all_positive_cases(self) -> list[TestCase]:
        vis = [
            TestCase(
                case_id=f"vis_pos_{i + 1}",
                instance=inst,
                expected_valid=True,
                rule_tag="visible_valid",
                description=f"Visible valid example #{i + 1}",
            )
            for i, inst in enumerate(self.visible_valid)
        ]
        return vis + list(self.hidden_positive)

    def all_negative_cases(self) -> list[TestCase]:
        vis = [
            TestCase(
                case_id=f"vis_neg_{i + 1}",
                instance=inst,
                expected_valid=False,
                rule_tag="visible_invalid",
                description=f"Visible invalid example #{i + 1}",
            )
            for i, inst in enumerate(self.visible_invalid)
        ]
        return vis + list(self.hidden_negative)


# ---------------------------------------------------------------------------
# EASY TIER BUILDER
# ---------------------------------------------------------------------------

_EASY_DOMAINS = [
    {
        "domain": "order_item",
        "title": "E-Commerce Order Item",
        "id_field": "sku_code",
        "id_prefix": "SKU",
        "enum_field": "status",
        "enum_values": ["pending", "packed", "shipped", "cancelled"],
        "int_field": "quantity",
        "num_field": "unit_price",
        "arr_field": "tags",
        "opt_field": "is_gift",
    },
    {
        "domain": "sensor_reading",
        "title": "IoT Sensor Telemetry",
        "id_field": "sensor_id",
        "id_prefix": "SNS",
        "enum_field": "severity",
        "enum_values": ["ok", "warn", "alert"],
        "int_field": "battery_pct",
        "num_field": "voltage",
        "arr_field": "labels",
        "opt_field": "calibrated",
    },
    {
        "domain": "library_book",
        "title": "Library Catalog Entry",
        "id_field": "catalog_id",
        "id_prefix": "CAT",
        "enum_field": "format",
        "enum_values": ["hardcover", "paperback", "ebook", "audio"],
        "int_field": "pages",
        "num_field": "weight_kg",
        "arr_field": "genres",
        "opt_field": "in_stock",
    },
    {
        "domain": "support_ticket",
        "title": "Helpdesk Support Ticket",
        "id_field": "ticket_id",
        "id_prefix": "TCK",
        "enum_field": "priority",
        "enum_values": ["low", "medium", "high", "urgent"],
        "int_field": "retries",
        "num_field": "response_hours",
        "arr_field": "categories",
        "opt_field": "escalated",
    },
    {
        "domain": "parcel_label",
        "title": "Logistics Parcel Label",
        "id_field": "parcel_code",
        "id_prefix": "PCL",
        "enum_field": "zone",
        "enum_values": ["north", "central", "south"],
        "int_field": "box_count",
        "num_field": "mass_kg",
        "arr_field": "handling_flags",
        "opt_field": "fragile",
    },
    {
        "domain": "employee_badge",
        "title": "Office Access Badge",
        "id_field": "badge_id",
        "id_prefix": "BDG",
        "enum_field": "clearance",
        "enum_values": ["visitor", "staff", "manager", "admin"],
        "int_field": "floor_access",
        "num_field": "daily_hours",
        "arr_field": "zones",
        "opt_field": "active",
    },
]


def _build_easy_task(seed: int, rng: random.Random) -> TaskSpec:
    cfg = _EASY_DOMAINS[(seed - 1) % len(_EASY_DOMAINS)]
    digits = rng.choice([4, 5])
    int_min = rng.choice([1, 2, 5])
    int_max = int_min + rng.choice([20, 50, 95])
    num_max = rng.choice([100.0, 250.0, 500.0])
    arr_min = rng.choice([1, 2])
    arr_max = arr_min + rng.choice([2, 3])

    id_field = cfg["id_field"]
    prefix = cfg["id_prefix"]
    enum_field = cfg["enum_field"]
    enum_values = list(cfg["enum_values"])
    int_field = cfg["int_field"]
    num_field = cfg["num_field"]
    arr_field = cfg["arr_field"]
    opt_field = cfg["opt_field"]

    id_pattern = f"^{prefix}-[0-9]{{{digits}}}$"
    tag_pattern = "^[a-z][a-z0-9_-]{1,14}$"

    schema: dict[str, Any] = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "type": "object",
        "additionalProperties": False,
        "required": [id_field, enum_field, int_field, num_field, arr_field],
        "properties": {
            id_field: {"type": "string", "pattern": id_pattern},
            enum_field: {"type": "string", "enum": enum_values},
            int_field: {"type": "integer", "minimum": int_min, "maximum": int_max},
            num_field: {"type": "number", "exclusiveMinimum": 0, "maximum": num_max},
            arr_field: {
                "type": "array",
                "minItems": arr_min,
                "maxItems": arr_max,
                "uniqueItems": True,
                "items": {"type": "string", "pattern": tag_pattern},
            },
            opt_field: {"type": "boolean"},
        },
    }

    sample_id_1 = f"{prefix}-" + "1" * digits
    sample_id_2 = f"{prefix}-" + "9" * digits
    valid_tags = ["alpha", "beta_2", "gamma-3", "delta4", "eps_5"]

    base_valid = {
        id_field: sample_id_1,
        enum_field: enum_values[0],
        int_field: int_min,
        num_field: 12.5,
        arr_field: valid_tags[:arr_min],
    }

    vis_valid_1 = copy.deepcopy(base_valid)
    vis_valid_2 = {
        id_field: sample_id_2,
        enum_field: enum_values[-1],
        int_field: int_max,
        num_field: num_max,
        arr_field: valid_tags[:arr_max],
        opt_field: True,
    }
    vis_invalid_1 = copy.deepcopy(base_valid)
    vis_invalid_1[int_field] = int_min - 1

    hidden_pos = [
        TestCase(
            "hp_min_boundaries",
            {
                id_field: f"{prefix}-" + "0" * digits,
                enum_field: enum_values[1],
                int_field: int_min,
                num_field: 0.01,
                arr_field: ["a1", "b2"][:arr_min],
                opt_field: False,
            },
            True,
            "boundary_min",
            "Minimum integer, tiny positive float (>0), minItems array, optional=False",
        ),
        TestCase(
            "hp_max_boundaries",
            {
                id_field: f"{prefix}-" + "7" * digits,
                enum_field: enum_values[-1],
                int_field: int_max,
                num_field: num_max,
                arr_field: ["t_1", "t-2", "t3", "t4", "t5"][:arr_max],
            },
            True,
            "boundary_max",
            "Maximum integer & number, maxItems array, optional omitted",
        ),
        TestCase(
            "hp_integer_as_number",
            {
                id_field: f"{prefix}-" + "2" * digits,
                enum_field: enum_values[0],
                int_field: int_min + 1,
                num_field: 10,
                arr_field: ["ok_tag", "second-tag"][:arr_min],
                opt_field: True,
            },
            True,
            "int_for_number",
            "Integer value is valid for JSON Schema type 'number'",
        ),
        TestCase(
            "hp_tag_len_bounds",
            {
                id_field: f"{prefix}-" + "3" * digits,
                enum_field: enum_values[1],
                int_field: int_min + 2,
                num_field: 42.25,
                arr_field: ["ab", "z" + "9" * 14][:arr_min] if arr_min == 2 else ["z" + "9" * 14],
            },
            True,
            "pattern_length_bounds",
            "Tag lengths at exact min (2) and max (15) of pattern",
        ),
        TestCase(
            "hp_mid_values",
            {
                id_field: f"{prefix}-" + "4" * digits,
                enum_field: enum_values[len(enum_values) // 2],
                int_field: (int_min + int_max) // 2,
                num_field: round(num_max / 2.0, 2),
                arr_field: ["core_1", "edge-2", "mid3"][: max(arr_min, min(arr_max, 3))],
                opt_field: False,
            },
            True,
            "mid_values",
            "Mid-range values across all fields",
        ),
        TestCase(
            "hp_distinct_digits",
            {
                id_field: f"{prefix}-" + "".join(str(i % 10) for i in range(1, digits + 1)),
                enum_field: enum_values[0],
                int_field: int_max - 1,
                num_field: 1.5,
                arr_field: ["item_a", "item_b"][:arr_min],
            },
            True,
            "distinct_digits",
            "Sequential digits in ID",
        ),
    ]

    def _mut(updates: dict[str, Any], remove: list[str] | None = None) -> dict[str, Any]:
        d = copy.deepcopy(base_valid)
        d.update(updates)
        for k in (remove or []):
            d.pop(k, None)
        return d

    hidden_neg = [
        TestCase("hn_missing_req", _mut({}, remove=[enum_field]), False, "missing_required", f"Missing required '{enum_field}'"),
        TestCase("hn_extra_prop", _mut({"extra_field": 123}), False, "additional_properties", "Extra unknown root property"),
        TestCase("hn_excl_min_zero", _mut({num_field: 0}), False, "exclusive_minimum", f"'{num_field}' is 0 but must be strictly > 0"),
        TestCase("hn_num_over_max", _mut({num_field: num_max + 0.1}), False, "maximum_exceeded", f"'{num_field}' exceeds maximum {num_max}"),
        TestCase("hn_int_float", _mut({int_field: int_min + 0.5}), False, "wrong_type_float_for_int", f"Float provided for integer '{int_field}'"),
        TestCase("hn_int_bool", _mut({int_field: True}), False, "wrong_type_bool_for_int", f"Boolean provided for integer '{int_field}'"),
        TestCase("hn_int_str", _mut({int_field: str(int_min)}), False, "wrong_type_str_for_int", f"String provided for integer '{int_field}'"),
        TestCase("hn_bad_enum", _mut({enum_field: "unknown_state"}), False, "invalid_enum", f"Invalid enum value for '{enum_field}'"),
        TestCase("hn_regex_prefix", _mut({id_field: f"XX-{sample_id_1}"}), False, "regex_unanchored_prefix", "ID has unanchored extra prefix"),
        TestCase("hn_regex_suffix", _mut({id_field: f"{sample_id_1}-9"}), False, "regex_unanchored_suffix", "ID has unanchored extra suffix"),
        TestCase("hn_arr_dups", _mut({arr_field: ["dup1", "dup1"] if arr_min <= 2 else ["dup1", "dup1", "ok3"]}), False, "unique_items", "Duplicate elements in array"),
        TestCase("hn_arr_too_few", _mut({arr_field: valid_tags[: arr_min - 1]}), False, "min_items", "Array below minItems"),
        TestCase("hn_arr_too_many", _mut({arr_field: ["a1", "b2", "c3", "d4", "e5", "f6"][: arr_max + 1]}), False, "max_items", "Array exceeds maxItems"),
        TestCase("hn_bad_tag_pattern", _mut({arr_field: ["1bad"] + valid_tags[: arr_min - 1]}), False, "item_pattern", "Array item starts with digit instead of lowercase letter"),
        TestCase("hn_tag_too_short", _mut({arr_field: ["a"] + valid_tags[: arr_min - 1]}), False, "item_pattern_minlen", "Array item has length 1 (must be 2..15)"),
        TestCase("hn_opt_wrong_type", _mut({opt_field: "true"}), False, "optional_wrong_type", f"Optional '{opt_field}' is string instead of boolean"),
    ]

    spec = (
        f"Write a JSON Schema (Draft 2020-12) for a '{cfg['title']}' JSON object.\n"
        f"Requirements:\n"
        f"1. Root must be a JSON object with NO additional properties beyond the fields listed below.\n"
        f"2. Required fields: `{id_field}`, `{enum_field}`, `{int_field}`, `{num_field}`, `{arr_field}`.\n"
        f"3. Optional field: `{opt_field}` (boolean).\n"
        f"4. `{id_field}`: string consisting ONLY of the exact prefix `{prefix}-` followed by exactly {digits} ASCII digits (0-9).\n"
        f"5. `{enum_field}`: string, must be one of {enum_values}.\n"
        f"6. `{int_field}`: integer between {int_min} and {int_max} inclusive.\n"
        f"7. `{num_field}`: number strictly greater than 0 and at most {num_max}.\n"
        f"8. `{arr_field}`: array of {arr_min} to {arr_max} unique strings; each string must start with a lowercase ASCII letter (a-z), followed by 1 to 14 characters from lowercase ASCII letters, digits, `_`, or `-` (total length 2 to 15, nothing else)."
    )

    return TaskSpec(
        seed=seed,
        task_id=f"schema_easy_s{seed:02d}_{cfg['domain']}",
        difficulty="easy",
        domain=cfg["domain"],
        title=cfg["title"],
        specification=spec,
        visible_valid=[vis_valid_1, vis_valid_2],
        visible_invalid=[vis_invalid_1],
        hidden_positive=hidden_pos,
        hidden_negative=hidden_neg,
        reference_schema=schema,
        metadata={"digits": digits, "int_range": [int_min, int_max], "num_max": num_max, "arr_range": [arr_min, arr_max]},
    )


# ---------------------------------------------------------------------------
# MEDIUM TIER BUILDER (Draft 2020-12 Tuple + dependentSchemas + Conditional)
# ---------------------------------------------------------------------------

_MEDIUM_DOMAINS = [
    {"domain": "subscription_invoice", "title": "SaaS Subscription Invoice", "id_prefix": "INV"},
    {"domain": "shipment_manifest", "title": "Freight Shipment Manifest", "id_prefix": "SHP"},
    {"domain": "cloud_deployment", "title": "Cloud Service Order", "id_prefix": "DEP"},
    {"domain": "clinic_booking", "title": "Clinic Treatment Plan", "id_prefix": "CLN"},
    {"domain": "grant_budget", "title": "Research Grant Budget", "id_prefix": "GRN"},
    {"domain": "event_booking", "title": "Conference Group Booking", "id_prefix": "EVT"},
]


def _build_medium_task(seed: int, rng: random.Random) -> TaskSpec:
    cfg = _MEDIUM_DOMAINS[(seed - 1) % len(_MEDIUM_DOMAINS)]
    prefix = cfg["id_prefix"]
    max_items = rng.choice([3, 4])
    sla_max = rng.choice([8, 12, 24])
    discount_step = rng.choice([5, 10])
    discount_max = rng.choice([40, 50])
    price_step = rng.choice([0.5, 0.25])
    rack_max = rng.choice([20, 40, 50])

    id_pattern = f"^{prefix}-[0-9]{{6}}$"
    promo_pattern = "^PROMO-[A-Z]{2}[0-9]{2}$"
    item_code_pattern = "^ITM-[0-9]{3}$"
    zone_code_pattern = "^[A-Z]{2}$"

    schema: dict[str, Any] = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "type": "object",
        "additionalProperties": False,
        "required": ["record_id", "tier", "notes", "slot_tuple", "items"],
        "dependentSchemas": {
            "promo_code": {
                "required": ["discount_pct"],
                "properties": {
                    "tier": {"enum": ["pro", "enterprise"]},
                },
            }
        },
        "properties": {
            "record_id": {"type": "string", "pattern": id_pattern},
            "tier": {"type": "string", "enum": ["free", "pro", "enterprise"]},
            "notes": {
                "anyOf": [
                    {"type": "null"},
                    {"type": "string", "minLength": 3, "maxLength": 60},
                ]
            },
            "slot_tuple": {
                "type": "array",
                "minItems": 3,
                "prefixItems": [
                    {"type": "string", "pattern": zone_code_pattern},
                    {"type": "integer", "minimum": 1, "maximum": rack_max},
                    {"type": "boolean"},
                ],
                "items": False,
            },
            "promo_code": {"type": "string", "pattern": promo_pattern},
            "discount_pct": {
                "type": "integer",
                "minimum": discount_step,
                "maximum": discount_max,
                "multipleOf": discount_step,
            },
            "sla_hours": {"type": "integer", "minimum": 1, "maximum": sla_max},
            "account_rep": {"type": "string", "minLength": 2, "maxLength": 30},
            "items": {
                "type": "array",
                "minItems": 1,
                "maxItems": max_items,
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["item_code", "qty", "unit_price"],
                    "properties": {
                        "item_code": {"type": "string", "pattern": item_code_pattern},
                        "qty": {"type": "integer", "minimum": 1, "maximum": 50},
                        "unit_price": {
                            "type": "number",
                            "exclusiveMinimum": 0,
                            "maximum": 1000,
                            "multipleOf": price_step,
                        },
                    },
                },
            },
        },
        "allOf": [
            {
                "if": {"properties": {"tier": {"const": "enterprise"}}, "required": ["tier"]},
                "then": {"required": ["sla_hours", "account_rep"]},
                "else": {
                    "not": {"anyOf": [{"required": ["sla_hours"]}, {"required": ["account_rep"]}]}
                },
            }
        ],
    }

    base_free = {
        "record_id": f"{prefix}-100200",
        "tier": "free",
        "notes": None,
        "slot_tuple": ["VN", 1, True],
        "items": [{"item_code": "ITM-001", "qty": 2, "unit_price": 10.5}],
    }
    base_ent = {
        "record_id": f"{prefix}-900800",
        "tier": "enterprise",
        "notes": "Priority onboarding",
        "slot_tuple": ["SG", rack_max, False],
        "sla_hours": 4,
        "account_rep": "Linh Nguyen",
        "promo_code": "PROMO-AB12",
        "discount_pct": discount_step * 2,
        "items": [
            {"item_code": "ITM-101", "qty": 10, "unit_price": 25.0},
            {"item_code": "ITM-202", "qty": 1, "unit_price": price_step},
        ],
    }
    vis_invalid = copy.deepcopy(base_free)
    vis_invalid["sla_hours"] = 4  # forbidden when tier != enterprise

    hidden_pos = [
        TestCase(
            "hp_pro_with_promo",
            {
                "record_id": f"{prefix}-123456",
                "tier": "pro",
                "notes": "abc",
                "slot_tuple": ["US", 5, True],
                "promo_code": "PROMO-XY99",
                "discount_pct": discount_step,
                "items": [{"item_code": "ITM-999", "qty": 50, "unit_price": 1000}],
            },
            True,
            "pro_dependent_schema",
            "Pro tier with promo_code and valid discount_pct",
        ),
        TestCase(
            "hp_free_with_manual_discount_no_promo",
            {
                "record_id": f"{prefix}-222333",
                "tier": "free",
                "notes": "Manual discount allowed",
                "slot_tuple": ["JP", 2, False],
                "discount_pct": discount_max,
                "items": [{"item_code": "ITM-005", "qty": 3, "unit_price": 15.0}],
            },
            True,
            "one_way_dependent_schema",
            "Free tier with discount_pct (without promo_code) is allowed",
        ),
        TestCase(
            "hp_ent_min_sla_null_notes",
            {
                "record_id": f"{prefix}-555666",
                "tier": "enterprise",
                "notes": None,
                "slot_tuple": ["EU", 1, False],
                "sla_hours": 1,
                "account_rep": "An",
                "items": [{"item_code": "ITM-002", "qty": 5, "unit_price": 2.5}],
            },
            True,
            "enterprise_min_bounds",
            "Enterprise tier with sla_hours=1, 2-char rep, null notes",
        ),
        TestCase(
            "hp_ent_max_items_max_sla",
            {
                "record_id": f"{prefix}-777888",
                "tier": "enterprise",
                "notes": "x" * 60,
                "slot_tuple": ["KR", rack_max, True],
                "sla_hours": sla_max,
                "account_rep": "B" * 30,
                "items": [{"item_code": f"ITM-00{i}", "qty": i + 1, "unit_price": 5.0} for i in range(max_items)],
            },
            True,
            "enterprise_max_boundaries",
            "Enterprise tier at max boundaries",
        ),
        TestCase(
            "hp_pro_no_promo",
            {
                "record_id": f"{prefix}-333444",
                "tier": "pro",
                "notes": None,
                "slot_tuple": ["AU", rack_max // 2, True],
                "items": [{"item_code": "ITM-321", "qty": 12, "unit_price": 100.0}],
            },
            True,
            "pro_plain",
            "Pro tier without optional fields",
        ),
    ]

    def _m(base: dict[str, Any], updates: dict[str, Any], remove: list[str] | None = None) -> dict[str, Any]:
        d = copy.deepcopy(base)
        d.update(updates)
        for k in (remove or []):
            d.pop(k, None)
        return d

    hidden_neg = [
        TestCase("hn_tuple_too_short", _m(base_free, {"slot_tuple": ["VN", 1]}), False, "tuple_min_items", "slot_tuple has only 2 items instead of exact 3"),
        TestCase("hn_tuple_extra_elem", _m(base_free, {"slot_tuple": ["VN", 1, True, "extra"]}), False, "tuple_extra_item", "slot_tuple has 4 items (Draft 2020-12 items: false required)"),
        TestCase("hn_tuple_bad_zone", _m(base_free, {"slot_tuple": ["vn", 1, True]}), False, "tuple_pos0_pattern", "slot_tuple[0] is lowercase instead of 2 uppercase letters"),
        TestCase("hn_tuple_bad_rack", _m(base_free, {"slot_tuple": ["VN", rack_max + 1, True]}), False, "tuple_pos1_max", f"slot_tuple[1] exceeds max {rack_max}"),
        TestCase("hn_tuple_bad_bool", _m(base_free, {"slot_tuple": ["VN", 1, "yes"]}), False, "tuple_pos2_type", "slot_tuple[2] is string instead of boolean"),
        TestCase("hn_promo_on_free_tier", _m(base_free, {"promo_code": "PROMO-ZZ01", "discount_pct": discount_step}), False, "dependent_schema_tier", "promo_code is forbidden on 'free' tier"),
        TestCase("hn_promo_missing_discount", _m(base_free, {"tier": "pro", "promo_code": "PROMO-ZZ01"}), False, "dependent_schema_discount", "promo_code present without discount_pct"),
        TestCase("hn_ent_missing_sla", _m(base_ent, {}, ["sla_hours"]), False, "conditional_missing_sla", "Enterprise missing required sla_hours"),
        TestCase("hn_ent_missing_rep", _m(base_ent, {}, ["account_rep"]), False, "conditional_missing_rep", "Enterprise missing required account_rep"),
        TestCase("hn_pro_forbidden_sla", _m(base_free, {"tier": "pro", "sla_hours": 2}), False, "conditional_forbidden_sla", "Non-enterprise tier has forbidden sla_hours"),
        TestCase("hn_pro_forbidden_rep", _m(base_free, {"tier": "pro", "account_rep": "Bob"}), False, "conditional_forbidden_rep", "Non-enterprise tier has forbidden account_rep (De Morgan trap!)"),
        TestCase("hn_notes_too_short", _m(base_free, {"notes": "hi"}), False, "nullable_string_minlen", "Non-null notes shorter than 3 chars"),
        TestCase("hn_extra_root_prop", _m(base_free, {"currency": "USD"}), False, "additional_properties_root", "Unknown property at root"),
        TestCase("hn_item_extra_prop", _m(base_free, {"items": [{"item_code": "ITM-001", "qty": 1, "unit_price": 5.0, "tax": 1}]}), False, "additional_properties_item", "Unknown property inside item object"),
        TestCase("hn_item_price_zero", _m(base_free, {"items": [{"item_code": "ITM-001", "qty": 1, "unit_price": 0}]}), False, "exclusive_minimum_item", "unit_price is 0 (must be > 0)"),
        TestCase("hn_item_price_step", _m(base_free, {"items": [{"item_code": "ITM-001", "qty": 1, "unit_price": 1.13}]}), False, "multiple_of_price", f"unit_price not a multiple of {price_step}"),
        TestCase("hn_unanchored_id", _m(base_free, {"record_id": f"X-{prefix}-100200"}), False, "regex_unanchored_id", "record_id has unanchored prefix"),
    ]

    spec = (
        f"Write a JSON Schema (Draft 2020-12) for a '{cfg['title']}' JSON object.\n"
        f"Requirements:\n"
        f"1. Root must be a JSON object with NO additional properties beyond: `record_id`, `tier`, `notes`, `slot_tuple`, `promo_code`, `discount_pct`, `sla_hours`, `account_rep`, `items`.\n"
        f"2. Always required fields: `record_id`, `tier`, `notes`, `slot_tuple`, `items`.\n"
        f"3. `record_id`: string consisting ONLY of `{prefix}-` followed by exactly 6 ASCII digits.\n"
        f"4. `tier`: string, one of `[\"free\", \"pro\", \"enterprise\"]`.\n"
        f"5. `notes`: either `null` OR a string of length 3 to 60 inclusive.\n"
        f"6. `slot_tuple`: a fixed-length 3-element JSON array (exact length 3, NO fewer and NO extra items) where:\n"
        f"   - index 0: string of exactly 2 uppercase ASCII letters (A-Z),\n"
        f"   - index 1: integer between 1 and {rack_max} inclusive,\n"
        f"   - index 2: boolean.\n"
        f"7. `promo_code` (optional): string consisting ONLY of `PROMO-`, followed by 2 uppercase ASCII letters, followed by 2 digits.\n"
        f"8. `discount_pct` (optional): integer between {discount_step} and {discount_max} inclusive, and a multiple of {discount_step}.\n"
        f"9. Dependent rule on `promo_code`: whenever `promo_code` is present, BOTH of the following must hold: (a) `discount_pct` MUST be present, AND (b) `tier` MUST be `\"pro\"` or `\"enterprise\"` (promo codes are not allowed on `\"free\"`). Having `discount_pct` without `promo_code` is allowed on any tier.\n"
        f"10. Conditional rule on `tier`:\n"
        f"    - If `tier` == `\"enterprise\"`, BOTH `sla_hours` (integer 1..{sla_max}) and `account_rep` (string length 2..30) are REQUIRED.\n"
        f"    - If `tier` is NOT `\"enterprise\"` (`\"free\"` or `\"pro\"`), NEITHER `sla_hours` NOR `account_rep` may be present (having even one of them is invalid).\n"
        f"11. `items`: array of 1 to {max_items} objects. Each item allows NO additional properties and requires `item_code` (`ITM-` + exactly 3 digits), `qty` (integer 1..50), and `unit_price` (number strictly > 0, <= 1000, multiple of {price_step})."
    )

    return TaskSpec(
        seed=seed,
        task_id=f"schema_medium_s{seed:02d}_{cfg['domain']}",
        difficulty="medium",
        domain=cfg["domain"],
        title=cfg["title"],
        specification=spec,
        visible_valid=[base_free, base_ent],
        visible_invalid=[vis_invalid],
        hidden_positive=hidden_pos,
        hidden_negative=hidden_neg,
        reference_schema=schema,
        metadata={"max_items": max_items, "sla_max": sla_max, "rack_max": rack_max, "discount_step": discount_step},
    )


# ---------------------------------------------------------------------------
# HARD TIER BUILDER (3-way Union + contains + patternProperties + recursive $defs)
# ---------------------------------------------------------------------------

_HARD_DOMAINS = [
    {
        "domain": "payment_tx",
        "title": "Payment Gateway Transaction",
        "id_prefix": "PAY",
        "disc_field": "method",
        "branches": ("card", "bank", "wallet"),
        "core_prefix": "core:",
    },
    {
        "domain": "access_policy",
        "title": "Zero-Trust Access Policy",
        "id_prefix": "POL",
        "disc_field": "auth_mode",
        "branches": ("oidc", "mtls", "apikey"),
        "core_prefix": "sec:",
    },
    {
        "domain": "workflow_trigger",
        "title": "Pipeline Workflow Trigger",
        "id_prefix": "TRG",
        "disc_field": "source",
        "branches": ("cron", "webhook", "queue"),
        "core_prefix": "sys:",
    },
    {
        "domain": "audit_event",
        "title": "Security Audit Record",
        "id_prefix": "AUD",
        "disc_field": "channel",
        "branches": ("web", "cli", "svc"),
        "core_prefix": "req:",
    },
    {
        "domain": "iot_command",
        "title": "Edge Device Command",
        "id_prefix": "CMD",
        "disc_field": "transport",
        "branches": ("mqtt", "ble", "lora"),
        "core_prefix": "hw:",
    },
    {
        "domain": "webhook_rule",
        "title": "Outbound Webhook Rule",
        "id_prefix": "WHK",
        "disc_field": "delivery",
        "branches": ("http", "sns", "pubsub"),
        "core_prefix": "net:",
    },
]


def _build_hard_task(seed: int, rng: random.Random) -> TaskSpec:
    cfg = _HARD_DOMAINS[(seed - 1) % len(_HARD_DOMAINS)]
    prefix = cfg["id_prefix"]
    disc = cfg["disc_field"]
    b1, b2, b3 = cfg["branches"]
    core_pfx = cfg["core_prefix"]

    schema_ver = rng.choice([1, 2])
    amount_step = rng.choice([5, 10])
    amount_max = rng.choice([500, 1000])
    meta_max = rng.choice([3, 4])
    scopes_min = 2
    scopes_max = rng.choice([4, 5])
    max_contains = rng.choice([1, 2])

    id_pattern = f"^{prefix}-[A-Z]{{2}}[0-9]{{4}}$"
    b1_code_pat = "^[0-9]{4}$"
    b2_code_pat = "^[A-Z]{2}[0-9]{8}$"
    b3_code_pat = "^W-[a-z0-9]{6}$"
    scope_pat = "^[a-z]+:[a-z0-9_]+$"
    core_scope_pat = f"^{core_pfx}[a-z0-9_]+$"
    meta_key_pat = "^x_[a-z][a-z0-9_]{1,10}$"
    node_id_pat = "^N-[0-9]{2}$"

    schema: dict[str, Any] = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$defs": {
            "step_node": {
                "type": "object",
                "additionalProperties": False,
                "required": ["node_id", "weight"],
                "properties": {
                    "node_id": {"type": "string", "pattern": node_id_pat},
                    "weight": {"type": "integer", "minimum": 1, "maximum": 10},
                    "children": {
                        "type": "array",
                        "minItems": 1,
                        "maxItems": 3,
                        "items": {"$ref": "#/$defs/step_node"},
                    },
                },
            }
        },
        "type": "object",
        "additionalProperties": False,
        "required": ["tx_id", "version", "amount", disc, "scopes", "metadata", "root_step"],
        "properties": {
            "tx_id": {"type": "string", "pattern": id_pattern},
            "version": {"type": "integer", "const": schema_ver},
            "amount": {
                "type": "integer",
                "exclusiveMinimum": 0,
                "maximum": amount_max,
                "multipleOf": amount_step,
            },
            disc: {"type": "string", "enum": [b1, b2, b3]},
            "b1_code": {"type": "string", "pattern": b1_code_pat},
            "b1_level": {"type": "integer", "minimum": 1, "maximum": 12},
            "b2_account": {"type": "string", "pattern": b2_code_pat},
            "b3_token": {"type": "string", "pattern": b3_code_pat},
            "scopes": {
                "type": "array",
                "minItems": scopes_min,
                "maxItems": scopes_max,
                "uniqueItems": True,
                "items": {"type": "string", "pattern": scope_pat},
                "contains": {"type": "string", "pattern": core_scope_pat},
                "minContains": 1,
                "maxContains": max_contains,
            },
            "metadata": {
                "type": "object",
                "minProperties": 1,
                "maxProperties": meta_max,
                "additionalProperties": False,
                "patternProperties": {
                    meta_key_pat: {"type": "string", "minLength": 1, "maxLength": 24}
                },
            },
            "root_step": {"$ref": "#/$defs/step_node"},
        },
        "oneOf": [
            {
                "properties": {disc: {"const": b1}},
                "required": [disc, "b1_code", "b1_level"],
                "not": {"anyOf": [{"required": ["b2_account"]}, {"required": ["b3_token"]}]},
            },
            {
                "properties": {disc: {"const": b2}},
                "required": [disc, "b2_account"],
                "not": {"anyOf": [{"required": ["b1_code"]}, {"required": ["b1_level"]}, {"required": ["b3_token"]}]},
            },
            {
                "properties": {disc: {"const": b3}},
                "required": [disc, "b3_token"],
                "not": {"anyOf": [{"required": ["b1_code"]}, {"required": ["b1_level"]}, {"required": ["b2_account"]}]},
            },
        ],
    }

    ex_b1 = {
        "tx_id": f"{prefix}-AB1234",
        "version": schema_ver,
        "amount": amount_step * 2,
        disc: b1,
        "b1_code": "4242",
        "b1_level": 6,
        "scopes": [f"{core_pfx}read", "app:write"],
        "metadata": {"x_env": "prod"},
        "root_step": {"node_id": "N-01", "weight": 5},
    }
    ex_b2 = {
        "tx_id": f"{prefix}-CD5678",
        "version": schema_ver,
        "amount": amount_max,
        disc: b2,
        "b2_account": "VN12345678",
        "scopes": [f"{core_pfx}init", "ext:sync", "log:emit"],
        "metadata": {"x_region": "ap_se1", "x_trace": "t99"},
        "root_step": {
            "node_id": "N-10",
            "weight": 1,
            "children": [{"node_id": "N-11", "weight": 10}],
        },
    }
    ex_b3 = {
        "tx_id": f"{prefix}-EF9012",
        "version": schema_ver,
        "amount": amount_step,
        disc: b3,
        "b3_token": "W-ab12cd",
        "scopes": [f"{core_pfx}run", "ui:view"],
        "metadata": {"x_owner": "team1"},
        "root_step": {
            "node_id": "N-01",
            "weight": 3,
            "children": [
                {
                    "node_id": "N-02",
                    "weight": 4,
                    "children": [{"node_id": "N-03", "weight": 2}],
                }
            ],
        },
    }
    vis_invalid = copy.deepcopy(ex_b1)
    vis_invalid["b2_account"] = "VN12345678"

    extra_core_valid = (
        [f"{core_pfx}a1", f"{core_pfx}a2", "ext:b1"]
        if max_contains >= 2
        else [f"{core_pfx}a1", "ext:b1", "ext:b2"]
    )
    too_many_core = [f"{core_pfx}k{i}" for i in range(max_contains + 1)]
    if len(too_many_core) < scopes_min:
        too_many_core.append("ext:extra")

    hidden_pos = [
        TestCase("hp_branch3_deep_tree", ex_b3, True, "branch3_recursive_tree", f"Valid '{b3}' with 3-level recursive root_step"),
        TestCase(
            "hp_b1_min_bounds",
            {
                "tx_id": f"{prefix}-AA0000",
                "version": schema_ver,
                "amount": amount_step,
                disc: b1,
                "b1_code": "0000",
                "b1_level": 1,
                "scopes": [f"{core_pfx}x", "misc:y"],
                "metadata": {"x_ab": "1"},
                "root_step": {"node_id": "N-00", "weight": 1},
            },
            True,
            "b1_min_bounds",
            "Branch 1 at minimum bounds",
        ),
        TestCase(
            "hp_b1_max_bounds",
            {
                "tx_id": f"{prefix}-ZZ9999",
                "version": schema_ver,
                "amount": amount_max,
                disc: b1,
                "b1_code": "9999",
                "b1_level": 12,
                "scopes": (extra_core_valid + ["ext:c3", "ext:d4"])[:scopes_max],
                "metadata": {f"x_k{i}": "v" * 24 for i in range(meta_max)},
                "root_step": {
                    "node_id": "N-99",
                    "weight": 10,
                    "children": [
                        {"node_id": "N-11", "weight": 1},
                        {"node_id": "N-12", "weight": 2},
                        {"node_id": "N-13", "weight": 3},
                    ],
                },
            },
            True,
            "b1_max_bounds",
            "Branch 1 at max bounds with 3 child nodes",
        ),
        TestCase(
            "hp_b2_valid",
            {
                "tx_id": f"{prefix}-KL3456",
                "version": schema_ver,
                "amount": amount_step * 3,
                disc: b2,
                "b2_account": "US00000001",
                "scopes": ["other:one", f"{core_pfx}two"],
                "metadata": {"x_a1234567890": "valid_val"},
                "root_step": {"node_id": "N-55", "weight": 5},
            },
            True,
            "b2_valid_max_key",
            "Branch 2 with 13-char metadata key",
        ),
        TestCase(
            "hp_exact_max_contains",
            {
                "tx_id": f"{prefix}-PQ1122",
                "version": schema_ver,
                "amount": amount_step,
                disc: b2,
                "b2_account": "GB99887766",
                "scopes": extra_core_valid,
                "metadata": {"x_ok": "yes"},
                "root_step": {"node_id": "N-07", "weight": 7},
            },
            True,
            "exact_max_contains",
            f"Array containing exact maxContains ({max_contains}) core scopes",
        ),
    ]

    def _m(base: dict[str, Any], updates: dict[str, Any], remove: list[str] | None = None) -> dict[str, Any]:
        d = copy.deepcopy(base)
        d.update(updates)
        for k in (remove or []):
            d.pop(k, None)
        return d

    hidden_neg = [
        TestCase("hn_wrong_version", _m(ex_b1, {"version": schema_ver + 1}), False, "const_version", f"version must be exact constant {schema_ver}"),
        TestCase("hn_amount_zero", _m(ex_b1, {"amount": 0}), False, "exclusive_minimum_zero", "amount=0 violates exclusiveMinimum 0"),
        TestCase("hn_amount_not_multiple", _m(ex_b1, {"amount": amount_step + 1}), False, "multiple_of_amount", f"amount not multiple of {amount_step}"),
        TestCase("hn_b1_missing_level", _m(ex_b1, {}, ["b1_level"]), False, "branch1_missing_field", "Branch 1 missing required b1_level"),
        TestCase("hn_b1_forbidden_b3", _m(ex_b1, {"b3_token": "W-ab12cd"}), False, "branch1_forbidden_sibling", "Branch 1 contains forbidden b3_token"),
        TestCase("hn_b2_missing_account", _m(ex_b2, {}, ["b2_account"]), False, "branch2_missing_field", "Branch 2 missing required b2_account"),
        TestCase("hn_b2_forbidden_b1", _m(ex_b2, {"b1_code": "1234"}), False, "branch2_forbidden_sibling", "Branch 2 contains forbidden b1_code"),
        TestCase("hn_b3_forbidden_b2", _m(ex_b3, {"b2_account": "VN12345678"}), False, "branch3_forbidden_sibling", "Branch 3 contains forbidden b2_account"),
        TestCase("hn_b3_bad_token", _m(ex_b3, {"b3_token": "W-AB12CD"}), False, "branch3_pattern_case", "b3_token has uppercase letters"),
        TestCase("hn_scopes_no_core", _m(ex_b1, {"scopes": ["app:read", "app:write"]}), False, "contains_missing", f"scopes has 0 items matching '{core_pfx}'"),
        TestCase("hn_scopes_too_many_core", _m(ex_b1, {"scopes": too_many_core}), False, "max_contains_exceeded", f"scopes exceeds maxContains ({max_contains})"),
        TestCase("hn_scopes_dup", _m(ex_b1, {"scopes": [f"{core_pfx}read", f"{core_pfx}read"]}), False, "scopes_unique_items", "Duplicate entries in scopes"),
        TestCase("hn_meta_empty", _m(ex_b1, {"metadata": {}}), False, "meta_min_properties", "metadata is empty"),
        TestCase("hn_meta_bad_key", _m(ex_b1, {"metadata": {"bad_key": "prod"}}), False, "pattern_properties_key", "metadata key does not match x_ pattern"),
        TestCase("hn_extra_root", _m(ex_b1, {"debug": True}), False, "additional_properties_root", "Unknown property at root"),
        TestCase("hn_unanchored_tx_id", _m(ex_b1, {"tx_id": f"X-{prefix}-AB1234-Y"}), False, "regex_unanchored_tx_id", "tx_id has unanchored extra prefix/suffix"),
        TestCase("hn_b1_code_unanchored", _m(ex_b1, {"b1_code": "42429"}), False, "regex_unanchored_b1_code", "b1_code has 5 digits"),
        TestCase("hn_tree_empty_children", _m(ex_b1, {"root_step": {"node_id": "N-01", "weight": 2, "children": []}}), False, "recursive_children_min_items", "children array is empty (minItems=1 when present)"),
        TestCase(
            "hn_tree_deep_bad_node",
            _m(ex_b1, {"root_step": {"node_id": "N-01", "weight": 2, "children": [{"node_id": "N-02", "weight": 2, "children": [{"node_id": "BAD", "weight": 2}]}]}}),
            False,
            "recursive_deep_invalid_id",
            "Depth-3 child node violates node_id pattern (tests true recursion)",
        ),
        TestCase(
            "hn_tree_extra_prop_nested",
            _m(ex_b1, {"root_step": {"node_id": "N-01", "weight": 2, "children": [{"node_id": "N-02", "weight": 2, "extra": 1}]}}),
            False,
            "recursive_additional_properties",
            "Nested child node has unknown property",
        ),
    ]

    spec = (
        f"Write a JSON Schema (Draft 2020-12) for a '{cfg['title']}' JSON object.\n"
        f"Requirements:\n"
        f"1. Root must be a JSON object allowing NO additional properties beyond: `tx_id`, `version`, `amount`, `{disc}`, `b1_code`, `b1_level`, `b2_account`, `b3_token`, `scopes`, `metadata`, `root_step`.\n"
        f"2. Always required fields: `tx_id`, `version`, `amount`, `{disc}`, `scopes`, `metadata`, `root_step`.\n"
        f"3. `tx_id`: string consisting ONLY of `{prefix}-`, followed by 2 uppercase ASCII letters, followed by 4 digits.\n"
        f"4. `version`: integer with exact constant value `{schema_ver}`.\n"
        f"5. `amount`: integer strictly greater than 0, at most {amount_max}, and a multiple of {amount_step}.\n"
        f"6. `{disc}`: string, one of `[\"{b1}\", \"{b2}\", \"{b3}\"]`, with mutually exclusive branch rules:\n"
        f"   - If `{disc}` == `\"{b1}\"`: `b1_code` (exactly 4 ASCII digits) and `b1_level` (integer 1..12) are REQUIRED; NEITHER `b2_account` NOR `b3_token` may be present.\n"
        f"   - If `{disc}` == `\"{b2}\"`: `b2_account` (2 uppercase ASCII letters followed by 8 digits, nothing else) is REQUIRED; NONE of `b1_code`, `b1_level`, `b3_token` may be present.\n"
        f"   - If `{disc}` == `\"{b3}\"`: `b3_token` (`W-` followed by exactly 6 lowercase ASCII letters/digits, nothing else) is REQUIRED; NONE of `b1_code`, `b1_level`, `b2_account` may be present.\n"
        f"7. `scopes`: array of {scopes_min} to {scopes_max} unique strings; EVERY string must have format `<lowercase_letters>:<lowercase_letters_digits_or_underscores>` (at least 1 char on each side of `:`); AND the array must contain at least 1 and at most {max_contains} strings starting with `{core_pfx}`.\n"
        f"8. `metadata`: object with 1 to {meta_max} properties; EVERY key must start with `x_`, followed by 1 lowercase ASCII letter, followed by 1 to 10 lowercase ASCII letters/digits/underscores (no other keys allowed); EVERY value must be a string of length 1 to 24 inclusive.\n"
        f"9. `root_step`: a recursive step-node object (using `$defs` and `$ref`) allowing NO additional properties, with required `node_id` (`N-` + exactly 2 digits), required `weight` (integer 1..10), and optional `children` (array of 1 to 3 recursive step-node objects)."
    )

    return TaskSpec(
        seed=seed,
        task_id=f"schema_hard_s{seed:02d}_{cfg['domain']}",
        difficulty="hard",
        domain=cfg["domain"],
        title=cfg["title"],
        specification=spec,
        visible_valid=[ex_b1, ex_b2],
        visible_invalid=[vis_invalid],
        hidden_positive=hidden_pos,
        hidden_negative=hidden_neg,
        reference_schema=schema,
        metadata={
            "schema_ver": schema_ver,
            "amount_step": amount_step,
            "amount_max": amount_max,
            "max_contains": max_contains,
            "meta_max": meta_max,
        },
    )


def difficulty_for_seed(seed: int) -> str:
    """Default seed-to-difficulty schedule:
    1..6 -> easy, 7..12 -> medium, 13..18 -> hard, >18 cycles.
    """
    if seed < 1:
        raise ValueError("seed must be a positive integer >= 1")
    block = ((seed - 1) // 6) % 3
    return ("easy", "medium", "hard")[block]


def generate_task(seed: int, difficulty: str | None = None) -> TaskSpec:
    """Deterministically generate a JSON Schema synthesis TaskSpec from `seed`."""
    tier = difficulty or difficulty_for_seed(seed)
    rng = random.Random(seed * 10007 + {"easy": 1, "medium": 2, "hard": 3}[tier])
    if tier == "easy":
        return _build_easy_task(seed, rng)
    if tier == "medium":
        return _build_medium_task(seed, rng)
    if tier == "hard":
        return _build_hard_task(seed, rng)
    raise ValueError(f"Unknown difficulty: {tier}")
