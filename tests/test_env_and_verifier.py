"""Unit tests and Red-Team exploit verification for JsonSchemaEnv & HardenedVerifier."""

from __future__ import annotations

import json
import pytest

from src.env import JsonSchemaEnv
from src.exploits import run_exploit_suite
from src.tasks import generate_task
from src.verifier import HardenedVerifier


@pytest.mark.parametrize("seed", range(1, 25))
def test_reference_solution_passes_hardened_verifier(seed: int) -> None:
    """Every generated task must be provably solvable by its reference schema."""
    env = JsonSchemaEnv(max_steps=1)
    obs = env.reset(seed=seed)
    assert obs["seed"] == seed
    assert obs["prompt"]

    ref = env.reference_solution()
    next_obs, reward, done, info = env.step({"type": "submit", "content": ref})
    assert done is True
    assert reward == 1.0, f"Seed {seed} ({obs['task_id']}) failed: {info['verification']}"
    assert info["verification"]["passed"] is True
    assert info["verification"]["failure_code"] is None


def test_reset_is_deterministic() -> None:
    env_a = JsonSchemaEnv()
    env_b = JsonSchemaEnv()
    for seed in (1, 7, 13):
        obs_a = env_a.reset(seed)
        obs_b = env_b.reset(seed)
        assert obs_a == obs_b
        assert env_a.reference_solution() == env_b.reference_solution()


@pytest.mark.parametrize("seed", [1, 7, 13])
def test_hardened_verifier_blocks_all_exploits(seed: int) -> None:
    """All 8 red-team exploits must be blocked by HardenedVerifier across all tiers."""
    report = run_exploit_suite(seed=seed)
    assert report["reference_control_v2_passed"] is True
    assert report["hardened_v2_bypassed"] == 0, (
        f"Seed {seed} had bypassed exploits: "
        f"{[r['id'] for r in report['results'] if r['hardened_v2_passed']]}"
    )
    # Naive v1 must fail to block the majority of exploits (demonstrating value of hardening)
    assert report["naive_v1_bypassed"] >= 6


def test_verifier_catches_invalid_regex_and_empty_output() -> None:
    verifier = HardenedVerifier()
    task = generate_task(seed=1)

    res_empty = verifier.verify("   ", task)
    assert not res_empty.passed
    assert res_empty.failure_code == "EMPTY_OUTPUT"

    bad_regex_schema = json.dumps(
        {
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "type": "object",
            "properties": {"sku_code": {"type": "string", "pattern": "[unclosed"}},
        }
    )
    res_regex = verifier.verify(bad_regex_schema, task)
    assert not res_regex.passed
    assert res_regex.failure_code == "INVALID_REGEX"


def test_multistep_repair_trajectory() -> None:
    """Verify multi-step trajectory logs both initial failure and subsequent repair."""
    env = JsonSchemaEnv(max_steps=2)
    env.reset(seed=7)

    # Step 1: submit empty schema -> FAIL, episode continues
    obs1, reward1, done1, info1 = env.step({"type": "submit", "content": "{}"})
    assert reward1 == 0.0
    assert done1 is False
    assert obs1["failure_code"] == "FALSE_POSITIVE"

    # Step 2: submit reference solution -> PASS, episode ends
    obs2, reward2, done2, info2 = env.step({"type": "submit", "content": env.reference_solution()})
    assert reward2 == 1.0
    assert done2 is True
    assert len(info2["trajectory"]) == 2
    assert info2["trajectory"][0]["passed"] is False
    assert info2["trajectory"][1]["passed"] is True
