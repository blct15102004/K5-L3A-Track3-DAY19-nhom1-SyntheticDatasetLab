"""Interactive Environment for JSON Schema Synthesis.

Implements the four core Lab 19 environment primitives:
- reset(seed): deterministic task creation & initial state
- actions: allowed action schema ('submit')
- step(action): updates state, logs trajectory, invokes verify(state)
- verify(state): deterministic PASS / FAIL + reason via HardenedVerifier
- reference_solution(): returns canonical Draft 2020-12 JSON string for the current task
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from src.tasks import TaskSpec, generate_task
from src.verifier import HardenedVerifier, VerificationResult


@dataclass
class EnvState:
    seed: int
    task: TaskSpec
    step_count: int = 0
    max_steps: int = 1
    done: bool = False
    last_submission: str | None = None
    last_verification: VerificationResult | None = None
    trajectory: list[dict[str, Any]] = field(default_factory=list)


class JsonSchemaEnv:
    """Environment for synthesizing and verifying Draft 2020-12 JSON Schemas."""

    ALLOWED_ACTIONS = ("submit",)

    def __init__(self, max_steps: int = 1, verifier: HardenedVerifier | None = None) -> None:
        if max_steps < 1:
            raise ValueError("max_steps must be >= 1")
        self.max_steps = max_steps
        self.verifier = verifier or HardenedVerifier()
        self.state: EnvState | None = None

    def build_prompt(self, task: TaskSpec) -> str:
        """Render the exact task prompt given to the model."""
        ex_valid_json = json.dumps(task.visible_valid, indent=2, ensure_ascii=False)
        ex_invalid_json = json.dumps(task.visible_invalid, indent=2, ensure_ascii=False)
        return (
            "You are a senior data-contract engineer.\n"
            "Output ONLY a single valid raw JSON Schema (Draft 2020-12) JSON object.\n"
            "Do NOT wrap the output in markdown fences (no ```json), and do NOT include any prose or explanation.\n\n"
            f"### Task: {task.title} ({task.task_id})\n"
            f"{task.specification}\n\n"
            f"### Example VALID instances (your schema MUST accept these and other unseen valid instances):\n"
            f"{ex_valid_json}\n\n"
            f"### Example INVALID instance (your schema MUST reject this and other unseen invalid instances):\n"
            f"{ex_invalid_json}\n"
        )

    def reset(self, seed: int, difficulty: str | None = None) -> dict[str, Any]:
        """Deterministically create a task from `seed` and return initial observation."""
        task = generate_task(seed=seed, difficulty=difficulty)
        self.state = EnvState(seed=seed, task=task, max_steps=self.max_steps)
        return {
            "seed": seed,
            "task_id": task.task_id,
            "difficulty": task.difficulty,
            "domain": task.domain,
            "title": task.title,
            "prompt": self.build_prompt(task),
            "allowed_actions": list(self.ALLOWED_ACTIONS),
            "max_steps": self.max_steps,
            "step_count": 0,
        }

    def verify(self, state: EnvState | None = None) -> VerificationResult:
        """Verify the latest submission stored in `state`."""
        st = state or self.state
        if st is None:
            raise RuntimeError("Environment has not been reset. Call reset(seed) first.")
        if st.last_submission is None:
            return VerificationResult(
                passed=False,
                failure_code="NO_SUBMISSION",
                reason="No candidate schema has been submitted yet.",
                verifier_version=self.verifier.version,
            )
        return self.verifier.verify(st.last_submission, st.task)

    def step(self, action: dict[str, Any]) -> tuple[dict[str, Any], float, bool, dict[str, Any]]:
        """Execute an action in the environment and record the trajectory."""
        if self.state is None:
            raise RuntimeError("Environment has not been reset. Call reset(seed) first.")
        if self.state.done:
            raise RuntimeError("Episode is already done. Call reset(seed) to start a new episode.")

        act_type = action.get("type")
        if act_type not in self.ALLOWED_ACTIONS:
            raise ValueError(f"Unsupported action type {act_type!r}. Allowed: {self.ALLOWED_ACTIONS}")

        content = str(action.get("content", ""))
        self.state.step_count += 1
        self.state.last_submission = content

        verification = self.verify(self.state)
        self.state.last_verification = verification

        reward = 1.0 if verification.passed else 0.0
        self.state.done = verification.passed or (self.state.step_count >= self.state.max_steps)

        step_record = {
            "step": self.state.step_count,
            "action_type": act_type,
            "submission_chars": len(content),
            "passed": verification.passed,
            "failure_code": verification.failure_code,
            "reason": verification.reason,
        }
        self.state.trajectory.append(step_record)

        obs = {
            "task_id": self.state.task.task_id,
            "step_count": self.state.step_count,
            "done": self.state.done,
            "feedback": verification.reason,
            "failure_code": verification.failure_code,
        }
        info = {
            "verification": verification.to_dict(),
            "trajectory": list(self.state.trajectory),
        }
        return obs, reward, self.state.done, info

    def reference_solution(self) -> str:
        """Return the canonical Draft 2020-12 JSON Schema string for the active task."""
        if self.state is None:
            raise RuntimeError("Environment has not been reset. Call reset(seed) first.")
        return json.dumps(self.state.task.reference_schema, indent=2)
