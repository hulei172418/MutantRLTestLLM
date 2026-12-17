#!/usr/bin/env python3
"""Sample SAMPLE_SIZE workbook mutants and measure RIP evidence/prompt sizes.

No model calls or evidence regeneration are performed. Evidence must already exist
at <mutant_graph_path>/output.json. Missing/invalid files are recorded and
replaced within the same project when possible.
"""

from __future__ import annotations

import collections
import json
import math
import os
from pathlib import Path
import random
import shutil
import subprocess
import sys
import tempfile


REPO = Path(__file__).resolve().parents[2]
WORKBOOK = REPO / "Baselines/data/mutant_total.xlsx"
SAMPLE_SIZE = 5000  # 106130
SEED = 20261201
INPUT_TOKEN_CEILING = 16000
INPUT_CHAR_CEILING = 30000
OUTPUT_TOKEN_CEILING = 16000
OUTPUT_DIR = REPO / f"Baselines/data/evidence_budget_{SAMPLE_SIZE}"
ACTIONS = ("BASELINE", "MUTATION_HEAVY", "ENTRY_HEAVY", "COMPILE_HEAVY", "ASSERTION_HEAVY", "COMPACT")


def graph_output_path(raw: object) -> Path:
    value = str(raw or "").strip()
    # The workbook deliberately stores Windows extended-length paths. Removing
    # the \\?\ prefix makes valid graph/output.json files with long method
    # signatures appear missing under the Win32 MAX_PATH limit.
    if not value:
        return Path("__missing_graph_path__")
    graph = Path(value)
    return graph / "output.json" if graph.name.lower() == "graph" else graph / "graph/output.json"


def is_equivalent(value: object) -> bool:
    return str(value).strip().lower() in {"1", "true", "yes"}


def load_groups(workbook: Path, seed: int):
    try:
        import openpyxl
    except ImportError as exc:
        raise SystemExit("Install openpyxl to read mutant_total.xlsx") from exc
    sheet = openpyxl.load_workbook(workbook, read_only=True, data_only=True).active
    rows = sheet.values
    columns = {name: index for index, name in enumerate(next(rows))}
    needed = {"project", "class", "method", "operator", "mutant_graph_path", "equivalent"}
    if not needed.issubset(columns):
        raise ValueError("Workbook missing columns: " + ", ".join(sorted(needed - columns.keys())))
    groups = collections.defaultdict(lambda: collections.defaultdict(lambda: collections.defaultdict(list)))
    seen_paths = set()
    non_equivalent_rows = 0
    for row_number, row in enumerate(rows, start=2):
        if is_equivalent(row[columns["equivalent"]]):
            continue
        non_equivalent_rows += 1
        project = str(row[columns["project"]] or "").strip()
        operator = str(row[columns["operator"]] or "").strip()
        class_name = str(row[columns["class"]] or "").strip()
        method = str(row[columns["method"]] or "").strip()
        evidence_path = graph_output_path(row[columns["mutant_graph_path"]])
        unique_path = os.path.normcase(str(evidence_path))
        if not project or not operator or not method or unique_path in seen_paths:
            continue
        seen_paths.add(unique_path)
        item = {
            "source_row_number": row_number,
            "project": project,
            "class": class_name,
            "method": method,
            "operator": operator,
            "operator_family": operator.split("_", 1)[0],
            "evidence_path": str(evidence_path),
        }
        groups[project][item["operator_family"]][(class_name, method)].append(item)
    rng = random.Random(seed)
    for operators in groups.values():
        for methods in operators.values():
            for records in methods.values():
                rng.shuffle(records)
    return groups, non_equivalent_rows


def evidence_available(item: dict, screened: collections.Counter, skipped: list[dict]) -> bool:
    path = Path(item["evidence_path"])
    if not path.is_file():
        screened["missing_output_json"] += 1
        skipped.append({**item, "reason": "missing_output_json"})
        return False
    try:
        with path.open("r", encoding="utf-8") as stream:
            if not isinstance(json.load(stream), dict):
                raise ValueError("JSON root is not an object")
    except (OSError, ValueError, UnicodeError):
        screened["invalid_output_json"] += 1
        skipped.append({**item, "reason": "invalid_output_json"})
        return False
    screened["available_output_json"] += 1
    return True


def choose_sample(groups, count: int, seed: int):
    rng = random.Random(seed ^ 0x51A7)
    projects = sorted(groups)
    if not projects:
        raise ValueError("No non-equivalent mutants with project/operator/method metadata")
    quotas = {p: count // len(projects) + int(i < count % len(projects))
              for i, p in enumerate(projects)}
    selected = []
    screened = collections.Counter()
    skipped = []
    per_project = collections.Counter()
    for project in projects:
        operators = groups[project]
        op_names = sorted(operators)
        rng.shuffle(op_names)
        method_names = {}
        for op in op_names:
            names = sorted(operators[op])
            rng.shuffle(names)
            method_names[op] = collections.deque(names)
        used_methods = set()
        while per_project[project] < quotas[project] and any(method_names.values()):
            advanced = False
            for op in op_names:
                if per_project[project] >= quotas[project]:
                    break
                names = method_names[op]
                while names:
                    method_key = names.popleft()
                    if method_key in used_methods:
                        continue
                    for item in operators[op][method_key]:
                        if evidence_available(item, screened, skipped):
                            selected.append(item)
                            used_methods.add(method_key)
                            per_project[project] += 1
                            advanced = True
                            break
                    if advanced:
                        break
            if not advanced and not any(method_names.values()):
                break
        if per_project[project] < quotas[project]:
            # A small project may have fewer distinct methods than its quota.
            fallback = [item for methods in operators.values()
                        for records in methods.values() for item in records
                        if item not in selected]
            rng.shuffle(fallback)
            for item in fallback:
                if per_project[project] >= quotas[project]:
                    break
                if evidence_available(item, screened, skipped):
                    selected.append(item)
                    per_project[project] += 1
        if per_project[project] != quotas[project]:
            raise RuntimeError(f"{project}: found {per_project[project]} / {quotas[project]} eligible targets")
    for index, item in enumerate(selected, start=1):
        item["sample_index"] = index
    return selected, screened, quotas, skipped


def run_java_probe(manifest: Path, metrics: Path, input_tokens: int, input_chars: int, output: Path):
    java_source = Path(__file__).with_name("EvidenceBudgetProbe.java")
    sourcepath = REPO / "MuTestLLM/src/main/java"
    maven = shutil.which("mvn.cmd" if os.name == "nt" else "mvn")
    if not maven:
        raise RuntimeError("Maven executable not found on PATH")
    with tempfile.TemporaryDirectory(prefix="rip-evidence-probe-") as temporary:
        tmp = Path(temporary)
        # Python can read the workbook's \\?\ long paths; Java 8 Paths.get
        # rejects the literal '?' prefix. Stage bytes under short temp paths.
        staged_dir = tmp / "evidence"
        staged_dir.mkdir()
        staged_manifest = tmp / "staged_targets.jsonl"
        deps = tmp / "dependencies.txt"
        dep = subprocess.run(
            [maven, "-o", "-q", "-pl", "MuTestLLM", "dependency:build-classpath",
             f"-Dmdep.outputFile={deps}"], cwd=REPO, capture_output=True, text=True)
        if dep.returncode:
            raise RuntimeError("Maven classpath failed:\n" + dep.stderr[-2500:])
        classpath = deps.read_text(encoding="utf-8").strip()
        compile_helper = subprocess.run(
            ["javac", "-encoding", "UTF-8", "-sourcepath", str(sourcepath),
             "-cp", classpath, "-d", str(tmp), str(java_source)],
            cwd=REPO, capture_output=True, text=True)
        if compile_helper.returncode:
            raise RuntimeError("EvidenceBudgetProbe compile failed:\n" + compile_helper.stderr[-2500:])
        prefix = ["java", "-Xmx2g", "-cp", os.pathsep.join((str(tmp), classpath)),
                  "mujava.testgenerator.tools.EvidenceBudgetProbe"]
        part = tmp / "part.jsonl"
        with manifest.open(encoding="utf-8") as rows, metrics.open("w", encoding="utf-8") as combined, \
                (output / "probe_stderr.log").open("w", encoding="utf-8") as stderr:
            while True:
                batch = [json.loads(line) for _, line in zip(range(1000), rows) if line.strip()]
                if not batch:
                    break
                with staged_manifest.open("w", encoding="utf-8") as staged_rows:
                    for item in batch:
                        source = Path(item["evidence_path"])
                        staged_path = staged_dir / f"{item['sample_index']}.json"
                        shutil.copyfile(source, staged_path)
                        staged_rows.write(json.dumps({**item, "evidence_path": str(staged_path)}, ensure_ascii=False) + "\n")
                result = subprocess.run(prefix + [str(staged_manifest), str(part), str(input_tokens), str(input_chars)],
                                        cwd=REPO, stdout=subprocess.PIPE, stderr=stderr, text=True)
                stderr.flush()
                if result.returncode:
                    raise RuntimeError(f"EvidenceBudgetProbe failed ({result.returncode}); see probe_stderr.log")
                with part.open(encoding="utf-8") as finished:
                    shutil.copyfileobj(finished, combined)
                combined.flush()
                for item in batch:
                    (staged_dir / f"{item['sample_index']}.json").unlink()


def mean(values):
    return sum(values) / len(values) if values else None


def summarize(items, metrics_path: Path, screened, quotas):
    metrics = [json.loads(line) for line in metrics_path.read_text(encoding="utf-8").splitlines() if line]
    by_index = {item["sample_index"]: item for item in items}
    ok = [record for record in metrics if record["status"] == "ok"]
    errors = [{"sample_index": record["sample_index"], "error": record.get("error", "")}
              for record in metrics if record["status"] != "ok"]
    core = [r["core_estimated_tokens"] for r in ok]
    optional = [r["noncore_candidate_estimated_tokens"] for r in ok]
    core_parts = collections.defaultdict(list)
    optional_parts = collections.defaultdict(list)
    for record in ok:
        for key, value in record["core_part_estimated_tokens"].items():
            core_parts[key].append(value)
        for key, value in record["noncore_field_estimated_tokens"].items():
            optional_parts[key].append(value)
    action_summary = {}
    for action in ACTIONS:
        sizes = [r["actions"][action] for r in ok]
        action_summary[action] = {
            "mean_raw_prompt_estimated_tokens": mean([x["raw_estimated_tokens"] for x in sizes]),
            "mean_bounded_prompt_estimated_tokens": mean([x["bounded_estimated_tokens"] for x in sizes]),
            "over_char_budget_count": sum(x["over_char_budget"] for x in sizes),
            "over_char_budget_fraction": mean([int(x["over_char_budget"]) for x in sizes]),
            "core_retained_count": sum(x["core_retained"] for x in sizes),
        }
    baseline = action_summary["BASELINE"]["mean_bounded_prompt_estimated_tokens"]
    for action in ACTIONS:
        current = action_summary[action]["mean_bounded_prompt_estimated_tokens"]
        action_summary[action]["mean_token_reduction_vs_fixed_baseline"] = (
            baseline - current if baseline is not None and current is not None else None)
    overflow = [r for r in ok if r["actions"]["BASELINE"]["over_char_budget"]
                and r["core_and_template_fit"]]
    projects = collections.Counter(by_index[r["sample_index"]]["project"] for r in ok)
    operators = collections.Counter(by_index[r["sample_index"]]["operator_family"] for r in ok)
    methods = {(by_index[r["sample_index"]]["project"], by_index[r["sample_index"]]["class"],
                by_index[r["sample_index"]]["method"]) for r in ok}
    def stratum_report(field):
        grouped = collections.defaultdict(list)
        for record in ok:
            grouped[by_index[record["sample_index"]][field]].append(record)
        return {name: {
            "count": len(rows),
            "mean_core_estimated_tokens": mean([r["core_estimated_tokens"] for r in rows]),
            "mean_noncore_candidate_estimated_tokens": mean(
                [r["noncore_candidate_estimated_tokens"] for r in rows]),
            "optional_candidate_pool_over_budget_count": sum(
                r["actions"]["BASELINE"]["over_char_budget"] and r["core_and_template_fit"]
                for r in rows),
        } for name, rows in sorted(grouped.items())}
    return {
        "schema_version": 1,
        "workbook": str(WORKBOOK), "seed": SEED, "sampling": "equal quota per project; shuffled operator/method round robin; evidence-available replacement",
        "selected_count": len(items), "analyzed_count": len(ok), "errors": errors,
        "screened_evidence": dict(screened), "project_quotas": quotas,
        "analyzed_projects": dict(sorted(projects.items())),
        "analyzed_operator_families": dict(sorted(operators.items())),
        "distinct_analyzed_methods": len(methods),
        "by_project": stratum_report("project"),
        "by_operator_family": stratum_report("operator_family"),
        "budget": {
            "configured_initial_input_token_ceiling": INPUT_TOKEN_CEILING,
            "configured_initial_input_char_ceiling": INPUT_CHAR_CEILING,
            "configured_output_token_ceiling": OUTPUT_TOKEN_CEILING,
            "token_estimator": "ceil(Java UTF-16 char count / 3); not provider-billed tokens",
        },
        "mean_core_estimated_tokens": mean(core),
        "mean_noncore_candidate_estimated_tokens": mean(optional),
        "mean_core_only_prompt_estimated_tokens": mean(
            [math.ceil(r["core_only_prompt_chars"] / 3) for r in ok]),
        "mean_additional_preselection_prompt_estimated_tokens": mean([
            math.ceil(r["actions"]["BASELINE"]["raw_prompt_chars"] / 3)
            - math.ceil(r["core_only_prompt_chars"] / 3) for r in ok]),
        "mean_core_fraction_of_compact_evidence": mean([c / (c + o) if c + o else 0 for c, o in zip(core, optional)]),
        "core_only_prompt_over_budget_count": sum(not r["core_and_template_fit"] for r in ok),
        "optional_candidate_pool_over_budget_count": len(overflow),
        "optional_candidate_pool_over_budget_fraction": len(overflow) / len(ok) if ok else None,
        "core_part_mean_estimated_tokens_including_absent_as_zero": {
            key: sum(values) / len(ok) for key, values in sorted(core_parts.items())} if ok else {},
        "noncore_field_mean_estimated_tokens_including_absent_as_zero": {
            key: sum(values) / len(ok) for key, values in sorted(optional_parts.items())} if ok else {},
        "fixed_action_counterfactuals": action_summary,
    }


def main() -> int:
    if len(sys.argv) != 1:
        raise SystemExit("This script has fixed settings; run it without arguments.")
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    manifest = OUTPUT_DIR / "sampled_targets.jsonl"
    metrics = OUTPUT_DIR / "target_metrics.jsonl"
    groups, non_equivalent_rows = load_groups(WORKBOOK, SEED)
    if SAMPLE_SIZE > non_equivalent_rows:
        raise ValueError(f"SAMPLE_SIZE={SAMPLE_SIZE} exceeds the {non_equivalent_rows} non-equivalent workbook rows")
    items, screened, quotas, skipped = choose_sample(groups, SAMPLE_SIZE, SEED)
    manifest.write_text("".join(json.dumps(item, ensure_ascii=False) + "\n" for item in items), encoding="utf-8")
    (OUTPUT_DIR / "screened_missing_targets.jsonl").write_text(
        "".join(json.dumps(item, ensure_ascii=False) + "\n" for item in skipped), encoding="utf-8")
    print(f"Selected {len(items)} targets across {len(quotas)} projects from {non_equivalent_rows} non-equivalent workbook rows.", flush=True)
    run_java_probe(manifest, metrics, INPUT_TOKEN_CEILING, INPUT_CHAR_CEILING, OUTPUT_DIR)
    summary = summarize(items, metrics, screened, quotas)
    summary["non_equivalent_workbook_rows"] = non_equivalent_rows
    (OUTPUT_DIR / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    from analyze_evidence_budget import analyze
    analyze(OUTPUT_DIR)
    print(f"Analyzed {summary['analyzed_count']} / {len(items)}; summary: {OUTPUT_DIR / 'summary.json'}")
    return 0 if summary["analyzed_count"] == len(items) else 2


if __name__ == "__main__":
    sys.exit(main())
