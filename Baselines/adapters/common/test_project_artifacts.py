from __future__ import print_function

import tempfile
import unittest
from pathlib import Path

from project_artifacts import _experiment_run_id, _method_id


class ProjectArtifactRunIdTest(unittest.TestCase):
    def test_direct_batch_uses_the_batch_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            run_dir = Path(directory) / "runs" / "batch_001" / "targets" / "001"
            self.assertEqual("batch_001", _experiment_run_id(run_dir))

    def test_nested_matrix_includes_every_scope_above_targets(self):
        with tempfile.TemporaryDirectory() as directory:
            run_dir = (
                Path(directory)
                / "runs"
                / "matrix_002"
                / "ChatTester"
                / "bcel-6.10.0"
                / "targets"
                / "001"
            )
            run_id = _experiment_run_id(run_dir)
            self.assertRegex(run_id, r"^r_[0-9a-f]{16}$")
            self.assertEqual(run_id, _experiment_run_id(run_dir))

    def test_different_matrix_attempts_never_share_an_artifact_run_id(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "runs"
            first = root / "matrix_001" / "ChatTester" / "p" / "targets" / "001"
            second = root / "matrix_002" / "ChatTester" / "p" / "targets" / "001"
            self.assertNotEqual(_experiment_run_id(first), _experiment_run_id(second))

    def test_method_id_is_compact_and_deterministic(self):
        metadata = {
            "project": "commons-math-4.0-beta1",
            "class_name": "org.example.ExtremelyLongClassName",
            "method_signature": "double_solve(double,double,double)",
        }
        method_id = _method_id(metadata)
        self.assertRegex(method_id, r"^m_[0-9a-f]{12}$")
        self.assertEqual(method_id, _method_id(metadata))


if __name__ == "__main__":
    unittest.main()
