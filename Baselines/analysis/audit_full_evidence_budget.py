#!/usr/bin/env python3
"""Audit every non-equivalent workbook row, weighting shared evidence by row count."""

import collections
from concurrent.futures import ThreadPoolExecutor
import json
import math
from pathlib import Path
import shutil
import sys

import openpyxl

from sample_evidence_budget import (
    WORKBOOK, REPO, INPUT_TOKEN_CEILING,
    graph_output_path, is_equivalent, run_java_probe,
)


OUTPUT = REPO / "Baselines/data/evidence_budget_full_106130"
# Formal Table 8 runs used a 30,000-character override, confirmed by the author.
# The embedded MuTestLLM default is 60,000; do not use it for this audit.
RIP_INPUT_CHAR_CEILING = 30000
ACTIONS = ("BASELINE", "MUTATION_HEAVY", "ENTRY_HEAVY", "COMPILE_HEAVY", "ASSERTION_HEAVY", "COMPACT")
CORE_FIELDS = ("entry", "reachability", "infection", "observable", "oracle")


def probe_parallel(manifest, metrics_path):
    entries = [json.loads(line) for line in manifest.open(encoding="utf-8")]
    completed = 0
    if metrics_path.exists():
        with metrics_path.open(encoding="utf-8") as source:
            for line in source:
                completed += 1
                if json.loads(line)["sample_index"] != completed:
                    raise ValueError("Existing metrics are not a contiguous prefix of the manifest")
    if completed == len(entries):
        return
    print(f"Resuming probe from {completed}/{len(entries)} unique evidence paths", flush=True)
    remaining = entries[completed:]
    part_dir = OUTPUT / "probe_parts"
    part_dir.mkdir(exist_ok=True)
    workers = min(3, len(remaining))
    chunks = [remaining[i * len(remaining) // workers:(i + 1) * len(remaining) // workers]
              for i in range(workers)]
    jobs = []
    for number, chunk in enumerate(chunks):
        path = part_dir / f"part_{number}"
        path.mkdir(exist_ok=True)
        part_manifest = path / "sampled_targets.jsonl"
        with part_manifest.open("w", encoding="utf-8") as output:
            for item in chunk:
                output.write(json.dumps(item, ensure_ascii=False) + "\n")
        jobs.append((part_manifest, path / "target_metrics.jsonl", path))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(run_java_probe, source, target, INPUT_TOKEN_CEILING,
                               RIP_INPUT_CHAR_CEILING, directory) for source, target, directory in jobs]
        for number, future in enumerate(futures):
            future.result()
            print(f"Finished probe part {number + 1}/{workers}", flush=True)
    with metrics_path.open("a", encoding="utf-8") as combined:
        for _, path, _ in jobs:
            with path.open(encoding="utf-8") as source:
                shutil.copyfileobj(source, combined)
    print(f"Completed probe of {len(entries)} unique evidence paths", flush=True)


def inventory():
    sheet = openpyxl.load_workbook(WORKBOOK, read_only=True, data_only=True).active
    values = sheet.values
    columns = {name: i for i, name in enumerate(next(values))}
    grouped = {}
    total = 0
    for row_number, row in enumerate(values, 2):
        if is_equivalent(row[columns["equivalent"]]):
            continue
        total += 1
        path = str(graph_output_path(row[columns["mutant_graph_path"]]))
        item = grouped.get(path)
        if item is None:
            item = {
                "source_row_number": row_number,
                "project": str(row[columns["project"]] or ""),
                "class": str(row[columns["class"]] or ""),
                "target_class_fqn": str(row[columns["package"]] or ""),
                "method": str(row[columns["method"]] or ""),
                "operator": str(row[columns["operator"]] or ""),
                "evidence_path": path,
                "workbook_row_weight": 0,
            }
            grouped[path] = item
        item["workbook_row_weight"] += 1
    return list(grouped.values()), total


def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    manifest = OUTPUT / "sampled_targets.jsonl"
    missing_manifest = OUTPUT / "screened_missing_targets.jsonl"
    if "--resume-inventory" in sys.argv:
        available = [json.loads(line) for line in manifest.open(encoding="utf-8")]
        missing = [json.loads(line) for line in missing_manifest.open(encoding="utf-8")]
        population = sum(item["workbook_row_weight"] for item in available + missing)
        entries = available + missing
    else:
        entries, population = inventory()
        available, missing = [], []
        with ThreadPoolExecutor(max_workers=24) as pool:
            for index, (item, exists) in enumerate(zip(entries, pool.map(
                    lambda record: Path(record["evidence_path"]).is_file(), entries)), 1):
                (available if exists else missing).append(item)
                if index % 10000 == 0:
                    print(f"Checked evidence paths {index}/{len(entries)}", flush=True)
        for index, item in enumerate(available, 1):
            item["sample_index"] = index
        with manifest.open("w", encoding="utf-8") as output:
            for item in available:
                output.write(json.dumps(item, ensure_ascii=False) + "\n")
        with missing_manifest.open("w", encoding="utf-8") as output:
            for item in missing:
                output.write(json.dumps({**item, "reason": "missing_output_json"}, ensure_ascii=False) + "\n")
    if population != 106130:
        raise ValueError(f"Workbook non-equivalent row count changed: {population}")
    print(f"Workbook rows={population}; unique graph paths={len(entries)}; available={len(available)}; missing={len(missing)}", flush=True)
    metrics_path = OUTPUT / "target_metrics.jsonl"
    probe_parallel(manifest, metrics_path)
    weights = {item["sample_index"]: item["workbook_row_weight"] for item in available}
    totals = collections.Counter()
    action_sums = {name: collections.Counter() for name in ACTIONS}
    errors = []
    with metrics_path.open(encoding="utf-8") as source:
        for line in source:
            record = json.loads(line)
            weight = weights[record["sample_index"]]
            if record["status"] != "ok":
                errors.append({"sample_index": record["sample_index"], "weight": weight, "error": record.get("error", "")})
                totals["error_rows"] += weight
                continue
            totals["analyzed_unique_paths"] += 1
            totals["analyzed_workbook_rows"] += weight
            totals["core_estimated_tokens"] += weight * record["core_estimated_tokens"]
            totals["noncore_candidate_estimated_tokens"] += weight * record["noncore_candidate_estimated_tokens"]
            totals["core_only_prompt_chars"] += weight * record["core_only_prompt_chars"]
            baseline_raw_chars = record["actions"]["BASELINE"]["raw_prompt_chars"]
            totals["baseline_within_250_chars_of_guard"] += weight * (
                abs(baseline_raw_chars - RIP_INPUT_CHAR_CEILING) <= 250)
            totals["noncore_prompt_increment_estimated_tokens"] += weight * math.ceil(
                max(0, baseline_raw_chars - record["core_only_prompt_chars"]) / 3)
            totals["remaining_after_core_and_template_estimated_tokens"] += weight * math.ceil(
                max(0, RIP_INPUT_CHAR_CEILING - record["core_only_prompt_chars"]) / 3)
            totals["skip_test_generation"] += weight * bool(record["skip_test_generation"])
            totals["core_plus_template_over_budget"] += weight * (not record["core_and_template_fit"])
            core_parts = record["core_part_estimated_tokens"]
            for field in CORE_FIELDS:
                totals["core_" + field] += weight * (field in core_parts)
            totals["complete_core"] += weight * all(field in core_parts for field in CORE_FIELDS)
            baseline_over = record["actions"]["BASELINE"]["over_char_budget"]
            totals["baseline_candidate_over_budget"] += weight * baseline_over
            totals["optional_over_budget_with_core_and_template_fit"] += weight * (
                baseline_over and record["core_and_template_fit"])
            for name in ACTIONS:
                action = record["actions"][name]
                out = action_sums[name]
                out["raw_tokens"] += weight * action["raw_estimated_tokens"]
                out["bounded_tokens"] += weight * action["bounded_estimated_tokens"]
                out["raw_over_budget"] += weight * action["over_char_budget"]
                out["core_retained"] += weight * action["core_retained"]
                out["same_evidence_as_baseline"] += weight * action["same_evidence_as_baseline"]
                out["same_final_prompt_as_baseline"] += weight * action["same_final_prompt_as_baseline"]
                if not baseline_over:
                    out["same_evidence_when_baseline_fits"] += weight * action["same_evidence_as_baseline"]
    denominator = totals["analyzed_workbook_rows"]
    report = {
        "schema_version": 1,
        "population_non_equivalent_rows": population,
        "unique_evidence_paths": len(entries),
        "available_unique_evidence_paths": len(available),
        "missing_unique_evidence_paths": len(missing),
        "missing_workbook_rows": sum(x["workbook_row_weight"] for x in missing),
        "analyzed_unique_evidence_paths": totals["analyzed_unique_paths"],
        "analyzed_workbook_rows": denominator,
        "error_workbook_rows": totals["error_rows"],
        "errors": errors,
        "measurement": "Workbook-row-weighted offline replay of existing output.json; ceil(Java characters/3), not provider tokens",
        "budget": {"initial_input_tokens": INPUT_TOKEN_CEILING, "initial_input_chars": RIP_INPUT_CHAR_CEILING},
        "mean_core_estimated_tokens": totals["core_estimated_tokens"] / denominator,
        "mean_noncore_candidate_estimated_tokens": totals["noncore_candidate_estimated_tokens"] / denominator,
        "mean_core_only_prompt_chars": totals["core_only_prompt_chars"] / denominator,
        "mean_noncore_prompt_increment_estimated_tokens": totals["noncore_prompt_increment_estimated_tokens"] / denominator,
        "mean_remaining_after_core_and_template_estimated_tokens": totals["remaining_after_core_and_template_estimated_tokens"] / denominator,
        "candidate_prompt_over_budget_rows": totals["baseline_candidate_over_budget"],
        "candidate_prompt_over_budget_fraction": totals["baseline_candidate_over_budget"] / denominator,
        "baseline_prompt_within_250_chars_of_guard_rows": totals["baseline_within_250_chars_of_guard"],
        "baseline_prompt_fits_rows": denominator - totals["baseline_candidate_over_budget"],
        "candidate_overflow_fraction_of_all_targets_lower_bound": totals["baseline_candidate_over_budget"] / population,
        "candidate_overflow_fraction_of_all_targets_upper_bound": (
            totals["baseline_candidate_over_budget"]
            + sum(x["workbook_row_weight"] for x in missing) + totals["error_rows"]) / population,
        "optional_over_budget_with_core_and_template_fit_rows": totals["optional_over_budget_with_core_and_template_fit"],
        "core_plus_template_over_budget_rows": totals["core_plus_template_over_budget"],
        "skip_generation_rows": totals["skip_test_generation"],
        "complete_core_rows": totals["complete_core"],
        "core_field_present_rows": {field: totals["core_" + field] for field in CORE_FIELDS},
        "actions": {name: {
            "mean_raw_estimated_tokens": data["raw_tokens"] / denominator,
            "mean_bounded_estimated_tokens": data["bounded_tokens"] / denominator,
            "raw_over_budget_rows": data["raw_over_budget"],
            "core_retained_rows": data["core_retained"],
            "same_evidence_as_baseline_rows": data["same_evidence_as_baseline"],
            "same_final_prompt_as_baseline_rows": data["same_final_prompt_as_baseline"],
            "same_evidence_when_baseline_fits_rows": data["same_evidence_when_baseline_fits"],
        } for name, data in action_sums.items()},
    }
    (OUTPUT / "population_summary.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Analyzed workbook rows={denominator}/{population}; summary={OUTPUT / 'population_summary.json'}", flush=True)


if __name__ == "__main__":
    main()
