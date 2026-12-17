from __future__ import print_function

import unittest
from pathlib import Path

from run_experiment_matrix import (
    BASELINES,
    PROJECTS,
    _retry_batch_dir,
    build_commands,
)


class ExperimentMatrixTest(unittest.TestCase):
    def test_registry_contains_the_requested_matrix(self):
        self.assertEqual(10, len(BASELINES))
        self.assertIn("TestCTRL", BASELINES)
        self.assertEqual(10, len(PROJECTS))
        self.assertEqual(
            "target_manifest.oot.first5.jsonl", PROJECTS["oot"]
        )

    def test_regular_baseline_receives_both_worker_counts(self):
        command = build_commands(
            "HITS", Path("manifest.jsonl"), Path("batch"), 5, 4
        )[0]
        self.assertIn("--workers", command)
        self.assertIn("--mutant-workers", command)
        self.assertEqual("5", command[command.index("--workers") + 1])
        self.assertEqual("4", command[command.index("--mutant-workers") + 1])

    def test_chattester_uses_its_documented_two_batch_stages(self):
        commands = build_commands(
            "ChatTester", Path("manifest.jsonl"), Path("batch"), 5, 4
        )
        self.assertEqual(2, len(commands))
        self.assertNotIn("--mutant-workers", commands[0])
        self.assertTrue(commands[1][2].endswith("run_feedback_batch.py"))

    def test_traditional_generation_is_serial_and_seeded(self):
        command = build_commands(
            "EvoSuite", Path("manifest.jsonl"), Path("batch"), 5, 4
        )[0]
        self.assertEqual("1", command[command.index("--workers") + 1])
        self.assertEqual("42", command[command.index("--seed") + 1])

    def test_retry_directory_preserves_the_interrupted_attempt(self):
        with self.subTest("first available retry"):
            import tempfile

            with tempfile.TemporaryDirectory() as directory:
                batch = Path(directory) / "project"
                batch.mkdir()
                retry = _retry_batch_dir(batch)
                self.assertEqual("project__retry001", retry.name)
                retry.mkdir()
                self.assertEqual("project__retry002", _retry_batch_dir(batch).name)


if __name__ == "__main__":
    unittest.main()
