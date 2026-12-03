"""Synthetic dataset generation & filtering pipeline using Gemini Free API.

Runs `k` rollouts per seed inside `JsonSchemaEnv`, verifies each rollout with
`HardenedVerifier`, and writes:
- data/rollouts.jsonl          : every raw rollout + verification verdict
- data/dataset_sft.jsonl       : filtered PASS samples (with deduplication flag)
- data/dataset_dpo.jsonl       : preference pairs (chosen=PASS, rejected=FAIL)
- data/rejected_samples.jsonl  : filtered FAIL samples with exact failure codes & reasons
"""

from __future__ import annotations

import argparse
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from google import genai
from google.genai import types

from src.env import JsonSchemaEnv


def parse_seeds(spec: str) -> list[int]:
    """Parse seed spec like '1-18' or '1,2,7,13-15' into sorted unique ints."""
    seeds: set[int] = set()
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            a, b = part.split("-", 1)
            seeds.update(range(int(a), int(b) + 1))
        else:
            seeds.add(int(part))
    return sorted(seeds)


def list_available_models(client: genai.Client) -> None:
    """Print models supporting generateContent available to the current API key."""
    print("Available Gemini/Gemma models supporting generateContent:")
    for m in client.models.list():
        actions = getattr(m, "supported_actions", None) or []
        if "generateContent" in actions:
            print(f"  - {m.name}")


def call_gemini_with_retry(
    client: genai.Client,
    model: str,
    prompt: str,
    temperature: float,
    json_mode: bool,
    max_retries: int = 5,
) -> tuple[str, dict[str, Any]]:
    """Call Gemini generate_content with exponential backoff on rate limits."""
    config_kwargs: dict[str, Any] = {
        "temperature": temperature,
        "max_output_tokens": 4096,
    }
    if json_mode:
        config_kwargs["response_mime_type"] = "application/json"

    config = types.GenerateContentConfig(**config_kwargs)

    delay = 3.0
    last_exc: Exception | None = None
    for attempt in range(1, max_retries + 1):
        t0 = time.perf_counter()
        try:
            resp = client.models.generate_content(
                model=model,
                contents=prompt,
                config=config,
            )
            latency_ms = round((time.perf_counter() - t0) * 1000, 1)
            text = resp.text or ""
            usage = getattr(resp, "usage_metadata", None)
            meta = {
                "latency_ms": latency_ms,
                "prompt_tokens": getattr(usage, "prompt_token_count", None) if usage else None,
                "output_tokens": getattr(usage, "candidates_token_count", None) if usage else None,
                "attempts": attempt,
            }
            return text, meta
        except Exception as exc:
            last_exc = exc
            err_str = str(exc).lower()
            retryable = any(
                tok in err_str
                for tok in ("429", "resource_exhausted", "quota", "rate", "503", "unavailable", "timeout")
            )
            if not retryable or attempt == max_retries:
                raise
            print(f"    [retry {attempt}/{max_retries}] transient API error, sleeping {delay:.1f}s...")
            time.sleep(delay)
            delay = min(delay * 2.0, 45.0)
    raise RuntimeError(f"Unreachable retry loop end: {last_exc}")


def write_filtered_datasets(rollouts: list[dict[str, Any]], out_dir: Path) -> dict[str, int]:
    """Filter raw rollouts into SFT, DPO, and rejected_samples JSONL files."""
    sft_rows: list[dict[str, Any]] = []
    rejected_rows: list[dict[str, Any]] = []
    by_task: dict[str, list[dict[str, Any]]] = {}

    seen_canonical_per_task: dict[str, set[str]] = {}

    for r in rollouts:
        tid = r["task_id"]
        by_task.setdefault(tid, []).append(r)

        if r["passed"]:
            try:
                canonical = json.dumps(json.loads(r["raw_output"]), sort_keys=True)
            except Exception:
                canonical = r["raw_output"].strip()
            seen = seen_canonical_per_task.setdefault(tid, set())
            is_unique = canonical not in seen
            seen.add(canonical)

            sft_rows.append(
                {
                    "task_id": tid,
                    "seed": r["seed"],
                    "difficulty": r["difficulty"],
                    "domain": r["domain"],
                    "rollout_idx": r["rollout_idx"],
                    "model": r["model"],
                    "is_unique_for_task": is_unique,
                    "prompt": r["prompt"],
                    "completion": r["raw_output"],
                    "verification_reason": r["reason"],
                }
            )
        else:
            rejected_rows.append(
                {
                    "task_id": tid,
                    "seed": r["seed"],
                    "difficulty": r["difficulty"],
                    "domain": r["domain"],
                    "rollout_idx": r["rollout_idx"],
                    "model": r["model"],
                    "failure_code": r["failure_code"],
                    "reason": r["reason"],
                    "details": r["verification_details"],
                    "raw_output": r["raw_output"],
                }
            )

    dpo_rows: list[dict[str, Any]] = []
    for tid, items in sorted(by_task.items()):
        passes = [x for x in items if x["passed"]]
        fails = [x for x in items if not x["passed"]]
        if not passes or not fails:
            continue
        # Pair distinct (chosen, rejected) combinations for this task
        seen_pairs: set[tuple[str, str]] = set()
        for p_item in passes:
            for f_item in fails:
                key = (p_item["raw_output"].strip(), f_item["raw_output"].strip())
                if key in seen_pairs:
                    continue
                seen_pairs.add(key)
                dpo_rows.append(
                    {
                        "task_id": tid,
                        "seed": p_item["seed"],
                        "difficulty": p_item["difficulty"],
                        "domain": p_item["domain"],
                        "model": p_item["model"],
                        "prompt": p_item["prompt"],
                        "chosen": p_item["raw_output"],
                        "rejected": f_item["raw_output"],
                        "rejected_failure_code": f_item["failure_code"],
                        "rejected_reason": f_item["reason"],
                    }
                )

    def _dump_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
        with path.open("w", encoding="utf-8") as fh:
            for row in rows:
                fh.write(json.dumps(row, ensure_ascii=False) + "\n")

    _dump_jsonl(out_dir / "dataset_sft.jsonl", sft_rows)
    _dump_jsonl(out_dir / "dataset_dpo.jsonl", dpo_rows)
    _dump_jsonl(out_dir / "rejected_samples.jsonl", rejected_rows)

    return {
        "sft_total": len(sft_rows),
        "sft_unique": sum(1 for x in sft_rows if x["is_unique_for_task"]),
        "dpo_pairs": len(dpo_rows),
        "rejected_total": len(rejected_rows),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate & verify JSON Schema synthetic dataset with Gemini.")
    parser.add_argument("--model", default="gemini-3.5-flash-lite", help="Gemini model name")
    parser.add_argument("--seeds", default="1-18", help="Seed list/range, e.g. '1-18' or '1,7,13'")
    parser.add_argument("--k", type=int, default=4, help="Number of rollouts per task")
    parser.add_argument("--temperature", type=float, default=0.9, help="Sampling temperature")
    parser.add_argument("--json-mode", action="store_true", help="Set response_mime_type=application/json")
    parser.add_argument("--sleep", type=float, default=1.0, help="Seconds to pause between API calls")
    parser.add_argument("--out-dir", default="data", help="Output directory for JSONL files")
    parser.add_argument("--resume", action="store_true", help="Resume from existing rollouts.jsonl")
    parser.add_argument("--list-models", action="store_true", help="List available models and exit")
    args = parser.parse_args()

    load_dotenv()
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key or api_key == "your_gemini_api_key_here":
        raise SystemExit("ERROR: GEMINI_API_KEY is not configured in .env")

    client = genai.Client(api_key=api_key)
    if args.list_models:
        list_available_models(client)
        return

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    rollouts_path = out_dir / "rollouts.jsonl"

    existing: list[dict[str, Any]] = []
    done_keys: set[tuple[int, int]] = set()
    if args.resume and rollouts_path.exists():
        with rollouts_path.open("r", encoding="utf-8") as fh:
            for line in fh:
                if line.strip():
                    rec = json.loads(line)
                    existing.append(rec)
                    done_keys.add((rec["seed"], rec["rollout_idx"]))
        print(f"Resuming: loaded {len(existing)} existing rollout(s) from {rollouts_path}")
    elif rollouts_path.exists():
        rollouts_path.unlink()

    seeds = parse_seeds(args.seeds)
    env = JsonSchemaEnv(max_steps=1)

    total_planned = len(seeds) * args.k
    print(
        f"Starting generation: model={args.model}, seeds={len(seeds)}, k={args.k} "
        f"({total_planned} rollouts), temp={args.temperature}, json_mode={args.json_mode}"
    )

    all_rollouts = list(existing)
    with rollouts_path.open("a", encoding="utf-8") as log_fh:
        for seed in seeds:
            obs = env.reset(seed=seed)
            task_id = obs["task_id"]
            difficulty = obs["difficulty"]
            prompt = obs["prompt"]

            for r_idx in range(1, args.k + 1):
                if (seed, r_idx) in done_keys:
                    continue

                obs = env.reset(seed=seed)
                try:
                    raw_text, api_meta = call_gemini_with_retry(
                        client=client,
                        model=args.model,
                        prompt=prompt,
                        temperature=args.temperature,
                        json_mode=args.json_mode,
                    )
                    api_error = None
                except Exception as exc:
                    raw_text = ""
                    api_meta = {"latency_ms": None, "prompt_tokens": None, "output_tokens": None, "attempts": 0}
                    api_error = str(exc)

                _, reward, _, info = env.step({"type": "submit", "content": raw_text})
                ver = info["verification"]

                record = {
                    "timestamp_utc": datetime.now(timezone.utc).isoformat(),
                    "seed": seed,
                    "task_id": task_id,
                    "difficulty": difficulty,
                    "domain": obs["domain"],
                    "rollout_idx": r_idx,
                    "model": args.model,
                    "temperature": args.temperature,
                    "json_mode": args.json_mode,
                    "prompt": prompt,
                    "raw_output": raw_text,
                    "api_error": api_error,
                    "api_meta": api_meta,
                    "reward": reward,
                    "passed": ver["passed"],
                    "failure_code": ver["failure_code"] if not api_error else "API_ERROR",
                    "reason": ver["reason"] if not api_error else f"API_ERROR: {api_error}",
                    "verifier_version": ver["verifier_version"],
                    "verification_details": ver["details"],
                    "trajectory": info["trajectory"],
                }

                log_fh.write(json.dumps(record, ensure_ascii=False) + "\n")
                log_fh.flush()
                all_rollouts.append(record)

                status = "PASS" if record["passed"] else f"FAIL ({record['failure_code']})"
                print(f"  [{len(all_rollouts):>2}/{total_planned}] {task_id} r={r_idx} -> {status} ({api_meta.get('latency_ms')}ms)")

                if args.sleep > 0:
                    time.sleep(args.sleep)

    counts = write_filtered_datasets(all_rollouts, out_dir)
    print("\nFiltered datasets written:")
    print(f"  - {out_dir / 'rollouts.jsonl'}: {len(all_rollouts)} total rollouts")
    print(f"  - {out_dir / 'dataset_sft.jsonl'}: {counts['sft_total']} PASS ({counts['sft_unique']} unique)")
    print(f"  - {out_dir / 'dataset_dpo.jsonl'}: {counts['dpo_pairs']} DPO preference pairs")
    print(f"  - {out_dir / 'rejected_samples.jsonl'}: {counts['rejected_total']} FAIL samples")


if __name__ == "__main__":
    main()
