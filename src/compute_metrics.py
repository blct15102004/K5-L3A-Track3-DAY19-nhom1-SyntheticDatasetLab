"""Independent metrics recomputation & live re-verification script.

Reads `data/rollouts.jsonl`, optionally re-verifies every single rollout live with
`HardenedVerifier` to guarantee 0% discrepancy, and outputs exact reproducible metrics
to `data/metrics_summary.json` and stdout.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from src.tasks import generate_task
from src.verifier import HardenedVerifier


def compute_metrics(rollouts_path: Path, reverify: bool = True) -> dict[str, Any]:
    if not rollouts_path.exists():
        raise FileNotFoundError(f"Rollouts file not found: {rollouts_path}")

    rollouts: list[dict[str, Any]] = []
    with rollouts_path.open("r", encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                rollouts.append(json.loads(line))

    if not rollouts:
        raise ValueError("Rollouts file is empty.")

    verifier = HardenedVerifier()
    reverify_mismatches = 0
    if reverify:
        task_cache = {}
        for r in rollouts:
            if r.get("api_error"):
                continue
            seed = r["seed"]
            if seed not in task_cache:
                task_cache[seed] = generate_task(seed=seed)
            live = verifier.verify(r["raw_output"], task_cache[seed])
            if live.passed != r["passed"] or live.failure_code != r["failure_code"]:
                reverify_mismatches += 1

    total_rollouts = len(rollouts)
    total_pass = sum(1 for r in rollouts if r["passed"])
    total_fail = total_rollouts - total_pass
    api_errors = sum(1 for r in rollouts if r.get("api_error"))
    pass_rate = total_pass / total_rollouts

    # Group by task
    by_task: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in rollouts:
        by_task[r["task_id"]].append(r)

    n_tasks = len(by_task)
    ks = sorted({len(v) for v in by_task.values()})
    k_uniform = ks[0] if len(ks) == 1 else None

    tasks_all_pass = 0
    tasks_all_fail = 0
    tasks_mixed = 0
    tasks_sft_covered = 0

    by_diff: dict[str, dict[str, Any]] = {}
    failure_codes: Counter[str] = Counter()
    violated_rule_tags: Counter[str] = Counter()
    fn_rule_tags: Counter[str] = Counter()

    unique_sft_count = 0
    dpo_pairs_count = 0

    for tid, items in sorted(by_task.items()):
        diff = items[0]["difficulty"]
        dstat = by_diff.setdefault(
            diff,
            {
                "tasks": 0,
                "rollouts": 0,
                "pass": 0,
                "fail": 0,
                "tasks_sft_covered": 0,
                "tasks_mixed_dpo": 0,
                "tasks_all_pass": 0,
                "tasks_all_fail": 0,
            },
        )
        dstat["tasks"] += 1
        dstat["rollouts"] += len(items)

        p_items = [x for x in items if x["passed"]]
        f_items = [x for x in items if not x["passed"]]
        p_cnt = len(p_items)
        f_cnt = len(f_items)
        dstat["pass"] += p_cnt
        dstat["fail"] += f_cnt

        if p_cnt > 0:
            tasks_sft_covered += 1
            dstat["tasks_sft_covered"] += 1
            seen_canon = set()
            for x in p_items:
                try:
                    seen_canon.add(json.dumps(json.loads(x["raw_output"]), sort_keys=True))
                except Exception:
                    seen_canon.add(x["raw_output"].strip())
            unique_sft_count += len(seen_canon)

        if p_cnt > 0 and f_cnt > 0:
            tasks_mixed += 1
            dstat["tasks_mixed_dpo"] += 1
            seen_pairs = {(p["raw_output"].strip(), f["raw_output"].strip()) for p in p_items for f in f_items}
            dpo_pairs_count += len(seen_pairs)
        elif p_cnt == len(items):
            tasks_all_pass += 1
            dstat["tasks_all_pass"] += 1
        elif f_cnt == len(items):
            tasks_all_fail += 1
            dstat["tasks_all_fail"] += 1

        for f in f_items:
            failure_codes[f["failure_code"] or "UNKNOWN"] += 1
            det = f.get("verification_details") or {}
            for fp in det.get("false_positives", []):
                violated_rule_tags[fp["rule_tag"]] += 1
            for fn in det.get("false_negatives", []):
                fn_rule_tags[fn["rule_tag"]] += 1

    for diff, dstat in by_diff.items():
        dstat["pass_rate"] = round(dstat["pass"] / dstat["rollouts"], 4) if dstat["rollouts"] else 0.0

    # Theoretical Lab 19 mixed-task rate: 1 - p^k - (1-p)^k
    theoretical_mixed_rate = None
    if k_uniform is not None:
        theoretical_mixed_rate = round(1.0 - (pass_rate**k_uniform) - ((1.0 - pass_rate) ** k_uniform), 4)

    models = sorted({r["model"] for r in rollouts})
    temps = sorted({r["temperature"] for r in rollouts})
    json_modes = sorted({bool(r.get("json_mode")) for r in rollouts})

    summary = {
        "config": {
            "models": models,
            "temperatures": temps,
            "json_modes": json_modes,
            "tasks_n": n_tasks,
            "rollouts_per_task_k": k_uniform if k_uniform is not None else ks,
        },
        "reverification": {
            "enabled": reverify,
            "mismatches": reverify_mismatches,
        },
        "overall": {
            "total_rollouts": total_rollouts,
            "pass_count": total_pass,
            "fail_count": total_fail,
            "api_errors": api_errors,
            "pass_rate_p": round(pass_rate, 4),
            "tasks_sft_covered": tasks_sft_covered,
            "tasks_sft_coverage_rate": round(tasks_sft_covered / n_tasks, 4),
            "tasks_mixed_pass_and_fail": tasks_mixed,
            "tasks_mixed_rate_observed": round(tasks_mixed / n_tasks, 4),
            "tasks_mixed_rate_theoretical_iid": theoretical_mixed_rate,
            "tasks_all_pass": tasks_all_pass,
            "tasks_all_fail": tasks_all_fail,
            "sft_unique_schemas": unique_sft_count,
            "dpo_unique_pairs": dpo_pairs_count,
        },
        "by_difficulty": by_diff,
        "failure_codes": dict(failure_codes.most_common()),
        "top_false_positive_rules": dict(violated_rule_tags.most_common(10)),
        "top_false_negative_rules": dict(fn_rule_tags.most_common(10)),
    }
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Recompute exact metrics from data/rollouts.jsonl")
    parser.add_argument("--rollouts", default="data/rollouts.jsonl", help="Path to rollouts.jsonl")
    parser.add_argument("--out", default="data/metrics_summary.json", help="Path to write metrics JSON")
    parser.add_argument("--no-reverify", action="store_true", help="Skip live re-verification")
    args = parser.parse_args()

    summary = compute_metrics(Path(args.rollouts), reverify=not args.no_reverify)
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")

    ov = summary["overall"]
    cfg = summary["config"]
    print("=== LAB 19 · REPRODUCIBLE METRICS SUMMARY ===")
    print(f"Model(s): {cfg['models']} | temp={cfg['temperatures']} | json_mode={cfg['json_modes']}")
    print(f"Tasks N={cfg['tasks_n']} | k={cfg['rollouts_per_task_k']} | Total rollouts={ov['total_rollouts']}")
    print(f"Live re-verification mismatches: {summary['reverification']['mismatches']}")
    print(
        f"PASS: {ov['pass_count']} | FAIL: {ov['fail_count']} | API errors: {ov['api_errors']} | "
        f"pass rate p = {ov['pass_rate_p']:.2%}"
    )
    print(
        f"SFT tasks (>=1 PASS): {ov['tasks_sft_covered']}/{cfg['tasks_n']} ({ov['tasks_sft_coverage_rate']:.1%}) | "
        f"Unique PASS schemas: {ov['sft_unique_schemas']}"
    )
    print(
        f"Mixed tasks (PASS & FAIL -> DPO/RL): {ov['tasks_mixed_pass_and_fail']}/{cfg['tasks_n']} "
        f"({ov['tasks_mixed_rate_observed']:.1%}, iid formula 1-p^k-(1-p)^k = {ov['tasks_mixed_rate_theoretical_iid']})"
    )
    print(f"All-PASS tasks: {ov['tasks_all_pass']} | All-FAIL tasks: {ov['tasks_all_fail']} | DPO pairs: {ov['dpo_unique_pairs']}")
    print("\nBy difficulty:")
    for diff in ("easy", "medium", "hard"):
        if diff in summary["by_difficulty"]:
            d = summary["by_difficulty"][diff]
            print(
                f"  - {diff:<6}: {d['pass']}/{d['rollouts']} PASS ({d['pass_rate']:.1%}) | "
                f"SFT={d['tasks_sft_covered']}/{d['tasks']} | Mixed={d['tasks_mixed_dpo']}/{d['tasks']} | "
                f"AllPass={d['tasks_all_pass']} | AllFail={d['tasks_all_fail']}"
            )
    print("\nFailure codes:", summary["failure_codes"])
    print("Top False-Positive rules (invalid cases leaked):", summary["top_false_positive_rules"])
    print("Top False-Negative rules (valid cases rejected):", summary["top_false_negative_rules"])


if __name__ == "__main__":
    main()
