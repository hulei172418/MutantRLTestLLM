"""Recalculate TestCTRL batch timing from paired raw timestamp events."""

from __future__ import print_function

import argparse
import json
from collections import defaultdict
from pathlib import Path


PHASES = ("preparation", "pipeline", "llm_call", "validation_round",
          "mutation_execution")
METRICS = ("t_pre", "t_llm", "t_run", "t_other", "t_total")


def _read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _read_jsonl(path):
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines()
            if line.strip()]


def _stage_seconds(path):
    by_id = defaultdict(dict)
    for event in _read_jsonl(path):
        span_id = event["span_id"]
        edge = event["edge"]
        if edge in by_id[span_id]:
            raise ValueError("Duplicate edge for span {0}: {1}".format(span_id, path))
        by_id[span_id][edge] = event
    stages = defaultdict(float)
    for span_id, pair in by_id.items():
        if set(pair) != {"begin", "end"}:
            raise ValueError("Unpaired timing span {0}: {1}".format(span_id, path))
        start, finish = pair["begin"], pair["end"]
        if start["phase"] != finish["phase"] or start["process_id"] != finish["process_id"]:
            raise ValueError("Mismatched timing span {0}: {1}".format(span_id, path))
        nanos = int(finish["monotonic_ns"]) - int(start["monotonic_ns"])
        if nanos < 0:
            raise ValueError("Negative timing span {0}: {1}".format(span_id, path))
        stages[start["phase"]] += nanos / 1000000000.0
    return stages, len(by_id)


def summarize(batch_dir, output=None):
    batch_dir = Path(batch_dir).resolve()
    metadata = _read_json(batch_dir / "batch_metadata.json")
    if metadata.get("baseline") != "TestCTRL-DS-Adapted":
        raise ValueError("Not a TestCTRL-DS-Adapted batch: {0}".format(batch_dir))
    results = _read_jsonl(batch_dir / "batch_results.jsonl")
    if len(results) != int(metadata["selected_method_count"]):
        raise ValueError("Batch result count does not match selection")
    targets = []
    for result in sorted(results, key=lambda item: int(item["index"])):
        run_dir = Path(result["run_dir"])
        stages, span_count = _stage_seconds(run_dir / "timing_events.jsonl")
        for phase in ("preparation", "pipeline", "llm_call"):
            if stages[phase] <= 0:
                raise ValueError("Missing {0} span: {1}".format(phase, run_dir))
        calls = sorted((run_dir / "calls").glob("*/call.json"))
        if len(calls) != 1 or _read_json(calls[0]).get("stage") != "testctrl_generation":
            raise ValueError("Expected exactly one TestCTRL generation and no repair: {0}".format(run_dir))
        values = {
            "target": run_dir.name,
            "state": result.get("terminal_state"),
            "span_count": span_count,
            "repair_rounds": 0,
            "t_pre": stages["preparation"],
            "t_llm": stages["llm_call"],
            "t_run": stages["validation_round"] + stages["mutation_execution"],
            "t_total": stages["preparation"] + stages["pipeline"],
        }
        values["t_other"] = values["t_total"] - values["t_pre"] - values["t_llm"] - values["t_run"]
        if values["t_other"] < -0.001:
            raise ValueError("Overlapping or duplicated target spans: {0}".format(run_dir))
        targets.append(values)
    count = len(targets)
    report = {
        "schema_version": 1,
        "source": "paired monotonic_ns begin/end events; see TIMING_EVENTS.md",
        "batch_dir": str(batch_dir),
        "sample_type": "selected batch; label as pilot if not the full study sample",
        "selected_method_target_count": count,
        "selected_unique_physical_mutant_count": int(metadata["selected_unique_physical_mutant_count"]),
        "paired_span_count": sum(item["span_count"] for item in targets),
        "mean_seconds_per_focal_method": {
            key: sum(item[key] for item in targets) / count for key in METRICS
        },
        "mean_repair_rounds_per_focal_method": 0.0,
        "targets": targets,
    }
    output = Path(output) if output else batch_dir / "timing_from_events.json"
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--batch-dir", required=True)
    parser.add_argument("--output")
    args = parser.parse_args()
    report = summarize(args.batch_dir, args.output)
    print(json.dumps({key: report[key] for key in ("selected_method_target_count",
          "selected_unique_physical_mutant_count", "paired_span_count",
          "mean_seconds_per_focal_method", "mean_repair_rounds_per_focal_method")},
          ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
