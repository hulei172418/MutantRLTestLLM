"""Run the registered baselines over the ten-project, five-method matrix.

Each matrix cell invokes the baseline's existing public batch entry point.  The
only special case is ChatTester, whose documented workflow has separate
generation, feedback validation, per-target mutation execution, and batch
summarization commands.
"""

from __future__ import print_function

import argparse
import json
import os
import subprocess
import sys
import time
from collections import OrderedDict
from datetime import datetime
from pathlib import Path


COMMON_DIR = Path(__file__).resolve().parent
BASELINES_DIR = COMMON_DIR.parents[1]
RUNS_DIR = BASELINES_DIR / "runs"
DATA_DIR = BASELINES_DIR / "data"

PROJECTS = OrderedDict(
    [
        ("bcel-6.10.0", "target_manifest.bcel-6.10.0.first5.jsonl"),
        ("commons-cli-1.11.0", "target_manifest.commons-cli-1.11.0.first5.jsonl"),
        ("commons-codec-1.10", "target_manifest.commons-codec-1.10.first5.jsonl"),
        ("commons-csv-1.2", "target_manifest.commons-csv-1.2.first5.jsonl"),
        ("commons-lang3-3.17.0", "target_manifest.commons-lang3-3.17.0.first5.jsonl"),
        ("commons-math-4.0-beta1", "target_manifest.commons-math-4.0-beta1.first5.jsonl"),
        ("commons-numbers-1.0", "target_manifest.commons-numbers-1.0.first5.jsonl"),
        ("jackson-core-2.9.9", "target_manifest.jackson-core-2.9.9.first5.jsonl"),
        ("joda-time-2.14.0", "target_manifest.joda-time-2.14.0.first5.jsonl"),
        ("oot", "target_manifest.oot.first5.jsonl"),
    ]
)

BASELINES = (
    "ChatTester",
    "MutGen",
    "MuTAP",
    "HITS",
    "A3Test",
    "ASTER",
    "IntUT",
    "TestCTRL",
    "EvoSuite",
    "Randoop",
)


def _now():
    return datetime.now().astimezone().isoformat(timespec="milliseconds")


def _write_json(path, value):
    path = Path(path)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    for attempt in range(20):
        try:
            os.replace(str(temporary), str(path))
            break
        except PermissionError:
            if attempt >= 19:
                raise
            time.sleep(0.1)


def _read_json(path):
    path = Path(path)
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def _read_jsonl(path):
    path = Path(path)
    if not path.is_file():
        return []
    with path.open("r", encoding="utf-8") as stream:
        return [json.loads(line) for line in stream if line.strip()]


def _select(values, registered, label):
    if not values:
        return list(registered)
    selected = [item.strip() for item in values.split(",") if item.strip()]
    invalid = [item for item in selected if item not in registered]
    if invalid:
        raise ValueError("Unknown {0}: {1}".format(label, ", ".join(invalid)))
    return selected


def _base_command(baseline, manifest, batch_dir, workers, mutant_workers):
    command = [
        sys.executable,
        "-B",
        str(BASELINES_DIR / "adapters" / baseline / "run_batch.py"),
        "--manifest",
        str(manifest),
        "--limit",
        "5",
        "--batch-dir",
        str(batch_dir),
        "--workers",
        str(1 if baseline in ("EvoSuite", "Randoop") else workers),
    ]
    if baseline != "ChatTester":
        command.extend(["--mutant-workers", str(mutant_workers)])
    if baseline == "MuTAP":
        command.extend(["--survivor-seed", "42"])
    if baseline in ("EvoSuite", "Randoop"):
        command.extend(["--seed", "42"])
    return command


def build_commands(baseline, manifest, batch_dir, workers, mutant_workers):
    """Return the initial commands for a matrix cell; exposed for dry runs."""
    commands = [_base_command(baseline, manifest, batch_dir, workers, mutant_workers)]
    if baseline == "ChatTester":
        commands.append(
            [
                sys.executable,
                "-B",
                str(BASELINES_DIR / "adapters" / "ChatTester" / "run_feedback_batch.py"),
                "--batch-dir",
                str(batch_dir),
                "--workers",
                str(workers),
            ]
        )
    return commands


def _run(command, log_path):
    started = _now()
    with Path(log_path).open("a", encoding="utf-8", newline="\n") as log:
        log.write("\n[{0}] COMMAND {1}\n".format(started, subprocess.list2cmdline(command)))
        log.flush()
        completed = subprocess.run(
            command,
            cwd=str(BASELINES_DIR),
            stdout=log,
            stderr=subprocess.STDOUT,
            universal_newlines=True,
        )
        log.write("[{0}] RETURN_CODE {1}\n".format(_now(), completed.returncode))
    return completed.returncode


def _run_chattester_postprocess(batch_dir, log_path, mutant_workers):
    feedback_results = _read_jsonl(batch_dir / "feedback_results.jsonl")
    failures = []
    for result in feedback_results:
        if result.get("status") != "ORIGINAL_PASSED":
            continue
        run_dir = Path(result["run_dir"]).resolve()
        command = [
            sys.executable,
            "-B",
            str(BASELINES_DIR / "adapters" / "ChatTester" / "run_mutant_execution.py"),
            "--run-dir",
            str(run_dir),
            "--workers",
            str(mutant_workers),
        ]
        code = _run(command, log_path)
        if code:
            failures.append({"run_dir": str(run_dir), "return_code": code})

    command = [
        sys.executable,
        "-B",
        str(BASELINES_DIR / "adapters" / "common" / "summarize_mutation_batch.py"),
        "--batch-dir",
        str(batch_dir),
    ]
    summary_code = _run(command, log_path)
    return failures, summary_code


def _result_record(baseline, project, manifest, batch_dir, status, return_code):
    return {
        "baseline": baseline,
        "project": project,
        "manifest": str(manifest),
        "batch_dir": str(batch_dir),
        "status": status,
        "return_code": int(return_code),
        "updated_at": _now(),
        "batch_summary": _read_json(batch_dir / "batch_summary.json"),
        "mutation_summary": _read_json(batch_dir / "mutation_batch_summary.json"),
        "efficiency_summary": _read_json(batch_dir / "efficiency_summary.json"),
    }


def _persist(experiment_dir, metadata, records):
    completed = sum(item.get("status") == "COMPLETED" for item in records)
    failed = sum(item.get("status") == "FAILED" for item in records)
    running = sum(item.get("status") == "RUNNING" for item in records)
    value = dict(metadata)
    value.update(
        {
            "updated_at": _now(),
            "completed_cell_count": completed,
            "failed_cell_count": failed,
            "running_cell_count": running,
            "records": records,
        }
    )
    _write_json(experiment_dir / "matrix_status.json", value)
    (experiment_dir / "matrix_results.jsonl").write_text(
        "".join(json.dumps(item, ensure_ascii=False) + "\n" for item in records),
        encoding="utf-8",
    )


def _retry_batch_dir(batch_dir):
    batch_dir = Path(batch_dir)
    for sequence in range(1, 1000):
        candidate = batch_dir.with_name(
            batch_dir.name + "__retry{0:03d}".format(sequence)
        )
        if not candidate.exists():
            return candidate
    raise RuntimeError("Unable to allocate retry directory for {0}".format(batch_dir))


def run_matrix(experiment_dir, baselines, projects, workers, mutant_workers, resume=False):
    experiment_dir = Path(experiment_dir).resolve()
    if experiment_dir.exists() and not resume:
        raise FileExistsError(
            "Experiment directory already exists; use --resume or a new path: {0}".format(
                experiment_dir
            )
        )
    experiment_dir.mkdir(parents=True, exist_ok=True)
    metadata = {
        "schema_version": 1,
        "experiment": "ten_projects_five_methods_all_baselines",
        "started_at": _now(),
        "experiment_dir": str(experiment_dir),
        "baselines": list(baselines),
        "projects": list(projects),
        "method_limit_per_project": 5,
        "method_workers": int(workers),
        "mutant_workers": int(mutant_workers),
        "cell_count": len(baselines) * len(projects),
    }
    existing = _read_json(experiment_dir / "matrix_status.json") or {}
    records_by_key = {
        (item["baseline"], item["project"]): item
        for item in existing.get("records", [])
    }

    for baseline in baselines:
        for project in projects:
            manifest = (DATA_DIR / PROJECTS[project]).resolve()
            if not manifest.is_file():
                raise FileNotFoundError("Missing project manifest: {0}".format(manifest))
            batch_dir = experiment_dir / baseline / project
            log_path = experiment_dir / "logs" / (baseline + "__" + project + ".log")
            log_path.parent.mkdir(parents=True, exist_ok=True)
            key = (baseline, project)
            previous = records_by_key.get(key)
            if previous and previous.get("status") == "COMPLETED":
                records_by_key[key] = _result_record(
                    baseline,
                    project,
                    manifest,
                    Path(previous.get("batch_dir") or batch_dir),
                    "COMPLETED",
                    int(previous.get("return_code") or 0),
                )
                _persist(experiment_dir, metadata, list(records_by_key.values()))
                print("[{0}] SKIP completed {1}/{2}".format(_now(), baseline, project), flush=True)
                continue
            if batch_dir.exists():
                if not resume:
                    records_by_key[key] = _result_record(
                        baseline, project, manifest, batch_dir,
                        "FAILED", 2,
                    )
                    records_by_key[key]["error"] = (
                        "Partial batch directory already exists and the baseline entry point "
                        "is not resumable; inspect it before selecting a new experiment directory."
                    )
                    _persist(experiment_dir, metadata, list(records_by_key.values()))
                    print("[{0}] PARTIAL {1}/{2}".format(_now(), baseline, project), flush=True)
                    continue
                batch_dir = _retry_batch_dir(batch_dir)

            records_by_key[key] = {
                "baseline": baseline,
                "project": project,
                "manifest": str(manifest),
                "batch_dir": str(batch_dir),
                "status": "RUNNING",
                "started_at": _now(),
                "previous_attempt": (
                    {
                        "batch_dir": previous.get("batch_dir"),
                        "status": previous.get("status"),
                    }
                    if previous
                    else None
                ),
            }
            _persist(experiment_dir, metadata, list(records_by_key.values()))
            print("[{0}] START {1}/{2}".format(_now(), baseline, project), flush=True)

            return_code = 0
            commands = build_commands(
                baseline, manifest, batch_dir, workers, mutant_workers
            )
            for command in commands:
                return_code = _run(command, log_path)
                if return_code:
                    break
            if baseline == "ChatTester" and return_code == 0:
                mutant_failures, summary_code = _run_chattester_postprocess(
                    batch_dir, log_path, mutant_workers
                )
                return_code = summary_code or (1 if mutant_failures else 0)

            mutation_summary = batch_dir / "mutation_batch_summary.json"
            status = "COMPLETED" if return_code == 0 and mutation_summary.is_file() else "FAILED"
            records_by_key[key] = _result_record(
                baseline, project, manifest, batch_dir, status, return_code
            )
            _persist(experiment_dir, metadata, list(records_by_key.values()))
            print(
                "[{0}] {1} {2}/{3}".format(_now(), status, baseline, project),
                flush=True,
            )

    records = list(records_by_key.values())
    _persist(experiment_dir, metadata, records)
    return {
        "experiment_dir": str(experiment_dir),
        "completed": sum(item.get("status") == "COMPLETED" for item in records),
        "failed": sum(item.get("status") == "FAILED" for item in records),
        "total": len(baselines) * len(projects),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--experiment-dir",
        default=str(RUNS_DIR / "20260325_baseline_matrix10x5_001"),
    )
    parser.add_argument("--baselines", default="")
    parser.add_argument("--projects", default="")
    parser.add_argument("--workers", type=int, default=5)
    parser.add_argument("--mutant-workers", type=int, default=4)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    baselines = _select(args.baselines, BASELINES, "baseline")
    projects = _select(args.projects, PROJECTS, "project")

    if args.dry_run:
        for baseline in baselines:
            for project in projects:
                manifest = (DATA_DIR / PROJECTS[project]).resolve()
                batch_dir = Path(args.experiment_dir).resolve() / baseline / project
                for command in build_commands(
                    baseline, manifest, batch_dir, args.workers, args.mutant_workers
                ):
                    print(subprocess.list2cmdline(command))
        return

    result = run_matrix(
        args.experiment_dir,
        baselines,
        projects,
        args.workers,
        args.mutant_workers,
        resume=args.resume,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
