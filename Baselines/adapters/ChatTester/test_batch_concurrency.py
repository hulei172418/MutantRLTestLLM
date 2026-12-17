"""Concurrency configuration checks without making model calls."""

import tempfile
import json
import unittest
from pathlib import Path
from unittest.mock import patch

import run_batch
import run_feedback_batch


class BatchConcurrencyTest(unittest.TestCase):
    def test_feedback_summary_counts_original_failures_separately(self):
        with tempfile.TemporaryDirectory() as directory:
            run_dir = str(Path(directory) / "target")
            results = [
                {"status": "ORIGINAL_PASSED", "run_dir": run_dir},
                {"status": "ORIGINAL_FAILED", "run_dir": run_dir},
                {"status": "ORIGINAL_FAILED", "run_dir": run_dir},
                {"status": "REPAIR_LIMIT_REACHED", "run_dir": run_dir},
            ]
            summary = run_feedback_batch.summarize_feedback_results(
                directory, results, worker_count=4
            )
            self.assertEqual(1, summary["original_passed_count"])
            self.assertEqual(2, summary["original_failed_count"])
            self.assertEqual(1, summary["repair_limit_reached_count"])
            self.assertEqual(0, summary["failed_count"])

    def test_generation_workers_use_llm_threads_and_task_bound(self):
        with patch.object(run_batch, "load_config", return_value={"thread_count": 8}):
            self.assertEqual(8, run_batch._worker_count(0, 20))
            self.assertEqual(3, run_batch._worker_count(0, 3))
            self.assertEqual(2, run_batch._worker_count(2, 20))

    def test_feedback_workers_use_same_config_contract(self):
        with patch.object(
            run_feedback_batch, "load_config", return_value={"thread_count": 6}
        ):
            self.assertEqual(6, run_feedback_batch._worker_count(0, 20))
            self.assertEqual(2, run_feedback_batch._worker_count(9, 2))

    def test_invalid_worker_count_is_rejected(self):
        with patch.object(run_batch, "load_config", return_value={"thread_count": 0}):
            with self.assertRaises(ValueError):
                run_batch._worker_count(0, 1)

    def test_generation_failure_preserves_records_and_terminal_state(self):
        with tempfile.TemporaryDirectory() as directory:
            run_dir = Path(directory) / "target"
            records = [{"project": "p", "file_path": "m.class"}]
            error = RuntimeError("context extraction failed")
            run_batch._preserve_failed_target(run_dir, records, error)
            saved = [
                json.loads(line)
                for line in (run_dir / "source_records.jsonl")
                .read_text(encoding="utf-8")
                .splitlines()
                if line
            ]
            state = json.loads((run_dir / "state.json").read_text(encoding="utf-8"))
            self.assertEqual(records, saved)
            self.assertEqual("PIPELINE_FAILED", state["state"])
            self.assertFalse(state["api_called"])

    def test_selected_feedback_rerun_preserves_unselected_results(self):
        with tempfile.TemporaryDirectory() as directory:
            batch_dir = Path(directory)
            generation = [
                {"index": 1, "run_dir": str(batch_dir / "targets" / "001")},
                {"index": 2, "run_dir": str(batch_dir / "targets" / "002")},
            ]
            run_batch._write_jsonl(batch_dir / "batch_results.jsonl", generation)
            run_batch._write_jsonl(
                batch_dir / "feedback_results.jsonl",
                [
                    {"index": 1, "status": "ORIGINAL_PASSED", "run_dir": generation[0]["run_dir"]},
                    {"index": 2, "status": "FAILED", "run_dir": generation[1]["run_dir"]},
                ],
            )
            replacement = {
                "index": 2,
                "status": "REPAIR_LIMIT_REACHED",
                "run_dir": generation[1]["run_dir"],
            }
            with patch.object(run_feedback_batch, "_feedback_target", return_value=replacement):
                run_feedback_batch.run_batch_feedback(
                    batch_dir, selected_indices=[2], workers=1
                )
            merged = run_feedback_batch._read_jsonl(
                batch_dir / "feedback_results.jsonl"
            )
            self.assertEqual([1, 2], [item["index"] for item in merged])
            self.assertEqual("ORIGINAL_PASSED", merged[0]["status"])
            self.assertEqual("REPAIR_LIMIT_REACHED", merged[1]["status"])


if __name__ == "__main__":
    unittest.main()
