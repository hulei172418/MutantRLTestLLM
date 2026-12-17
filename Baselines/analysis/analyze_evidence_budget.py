#!/usr/bin/env python3
"""Rebuild size-independent analyses from an evidence_budget_<N> run directory."""

import argparse
import collections
import json
from pathlib import Path
import re


REPO = Path(__file__).resolve().parents[2]
EVENT = re.compile(r"taskId=evidence-stat-(\d+).*?truncated=(true|false).*?charsBefore=(\d+).*?charsAfter=(\d+)")
CORE_FIELDS = ("entry", "reachability", "infection", "observable", "oracle")


def read_jsonl(path):
    with path.open(encoding="utf-8") as stream:
        for number, line in enumerate(stream, 1):
            if line.strip():
                try:
                    yield json.loads(line)
                except json.JSONDecodeError as exc:
                    raise ValueError(f"{path}:{number}: incomplete or invalid JSON") from exc


def analyze(directory):
    directory = Path(directory).resolve()
    summary = json.loads((directory / "summary.json").read_text(encoding="utf-8"))
    selected = {r["sample_index"]: r for r in read_jsonl(directory / "sampled_targets.jsonl")}
    metrics = {r["sample_index"]: r for r in read_jsonl(directory / "target_metrics.jsonl")}
    missing = list(read_jsonl(directory / "screened_missing_targets.jsonl"))
    if len(selected) != summary["selected_count"] or len(metrics) != summary["selected_count"]:
        raise ValueError("Summary, sample manifest, and metrics have different record counts")
    if set(selected) != set(metrics):
        raise ValueError("Sample indexes differ between manifest and metrics")
    if len(missing) != sum(v for k, v in summary["screened_evidence"].items() if k != "available_output_json"):
        raise ValueError("Screened-missing count differs from summary")
    success = [r for r in metrics.values() if r["status"] == "ok"]
    if len(success) != summary["analyzed_count"]:
        raise ValueError("Analyzed count differs from summary")
    present = collections.Counter()
    complete = 0
    for record in success:
        fields = record.get("core_part_estimated_tokens", {})
        for field in CORE_FIELDS:
            present[field] += field in fields
        complete += all(field in fields for field in CORE_FIELDS)
    logs = collections.Counter()
    logged_tasks = collections.Counter()
    with (directory / "probe_stderr.log").open(encoding="utf-8", errors="replace") as stream:
        for line in stream:
            match = EVENT.search(line)
            if not match:
                continue
            target, truncated, before, after = match.groups()
            logs["budget_events"] += 1
            logs["truncated_events"] += truncated == "true"
            logs["over_limit_events"] += int(before) > summary["budget"]["configured_initial_input_char_ceiling"]
            logs["max_bounded_chars"] = max(logs["max_bounded_chars"], int(after))
            logged_tasks[int(target)] += 1
    actions = summary["fixed_action_counterfactuals"]
    expected_events = len(success) * len(actions)
    log_complete = (logs["budget_events"] == expected_events
                    and all(logged_tasks[i] == len(actions) for i in metrics))
    if not log_complete:
        raise ValueError(f"Budget log incomplete: {logs['budget_events']} / {expected_events} events")
    report = {
        "sample_size": summary["selected_count"],
        "analyzed_count": len(success),
        "project_count": len(summary["analyzed_projects"]),
        "operator_family_count": len(summary["analyzed_operator_families"]),
        "distinct_methods": summary["distinct_analyzed_methods"],
        "screened_missing_count": len(missing),
        "skip_test_generation_count": sum(bool(r["skip_test_generation"]) for r in success),
        "core_field_present_count": dict(present),
        "complete_five_field_core_count": complete,
        "mean_core_estimated_tokens": summary["mean_core_estimated_tokens"],
        "mean_noncore_candidate_estimated_tokens": summary["mean_noncore_candidate_estimated_tokens"],
        "mean_core_fraction_per_target": summary["mean_core_fraction_of_compact_evidence"],
        "candidate_prompt_over_budget_count": summary["optional_candidate_pool_over_budget_count"],
        "candidate_prompt_over_budget_fraction": summary["optional_candidate_pool_over_budget_fraction"],
        "core_only_prompt_over_budget_count": summary["core_only_prompt_over_budget_count"],
        "budget_log": dict(logs),
        "fixed_action_counterfactuals": actions,
        "project_overflow": {
            name: {"count": item["count"], "over_budget": item["optional_candidate_pool_over_budget_count"]}
            for name, item in summary["by_project"].items()
        },
    }
    (directory / "analysis.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    n = len(success)
    lines = [f"# Evidence-budget analysis: {summary['selected_count']} selected targets", "",
             f"- Source: `{summary['workbook']}`; seed: `{summary['seed']}`.",
             f"- Analyzed: **{n}/{summary['selected_count']}**; {report['project_count']} projects, "
             f"{report['operator_family_count']} operator families, {report['distinct_methods']} distinct methods.",
             f"- Screened candidates without valid evidence: **{len(missing)}**; replaced within their project.",
             f"- Core: **{report['mean_core_estimated_tokens']:.2f}** estimated tokens on average; "
             f"non-Core candidate payload: **{report['mean_noncore_candidate_estimated_tokens']:.2f}**.",
             f"- Complete candidate prompt exceeds the {summary['budget']['configured_initial_input_char_ceiling']:,}-character "
             f"local limit: **{report['candidate_prompt_over_budget_count']}/{n} "
             f"({report['candidate_prompt_over_budget_fraction']:.2%})**; Core plus template exceeds it for "
             f"{report['core_only_prompt_over_budget_count']}/{n}.",
             f"- Budget log: {logs['budget_events']} events, {logs['truncated_events']} truncated, "
             f"maximum bounded prompt {logs['max_bounded_chars']:,} characters.", "",
             "## Core fields present in the compact evidence", "",
             "Field presence is distinct from retention: preserving an existing Core section does not create a missing RIP field.", "",
             "| Field | Targets |", "| --- | ---: |"]
    lines.extend(f"| {field} | {present[field]}/{n} |" for field in CORE_FIELDS)
    lines.extend([f"| All five | {complete}/{n} |", "", "## Fixed-action prompt counterfactuals", "",
                  "These are local `ceil(characters/3)` estimates on the same targets, not provider-billed tokens or actual LinUCB choices.", "",
                  "| Action | Mean bounded estimate | Raw over budget | Core retained |",
                  "| --- | ---: | ---: | ---: |"])
    lines.extend(f"| {name} | {item['mean_bounded_prompt_estimated_tokens']:.2f} | "
                 f"{item['over_char_budget_count']}/{n} | {item['core_retained_count']}/{n} |"
                 for name, item in actions.items())
    lines.extend(["", "## Interpretation", "",
                  "The non-Core payload includes repeated Core facts and fixed scaffolding; it is not a count of unique Optional constraints. "
                  "The over-budget rate describes this project-balanced sample, not the full workbook population. "
                  "No LLM calls, realized RL action selection, mutation outcomes, or provider token usage are measured.", ""])
    (directory / "ANALYSIS.md").write_text("\n".join(lines), encoding="utf-8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("result_dir", type=Path, help="Existing Baselines/data/evidence_budget_<N> directory")
    args = parser.parse_args()
    result = analyze(args.result_dir)
    print(f"Wrote analysis.json and ANALYSIS.md for {result['analyzed_count']} targets in {args.result_dir}")
