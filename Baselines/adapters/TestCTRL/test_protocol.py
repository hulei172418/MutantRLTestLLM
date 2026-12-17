from __future__ import print_function

import sys
import unittest
from pathlib import Path


HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from context import build_testctrl_context
from protocol import build_generation_prompt, normalize_test_source, test_count
from run_batch import select_first_mutants


class TestCTRLProtocolTest(unittest.TestCase):
    def context(self):
        return {
            "class_name": "p.C", "simple_class_name": "C",
            "method_name": "value", "method_signature": "int_value()",
            "package_name": "p", "focal_method": "public int value(){return 1;}",
        }

    def test_context_keeps_native_focal_method_input(self):
        value = build_testctrl_context(dict(self.context(), method_body="public int value(){return 1;}"))
        self.assertEqual("focal_method_only_plus_harness_coordinates", value["context_encoding"])
        self.assertEqual(
            "Focal method: public int value(){return 1;}\n\nTest case: ",
            value["native_inference_input"],
        )

    def test_prompt_encodes_cot_inputs_and_coverage_without_mutants(self):
        prompt = build_generation_prompt(self.context(), "C_TestCTRLTest")
        for expected in ("intention", "at least five", "boundary", "rare/unexpected", "line and", "branch coverage"):
            self.assertIn(expected, prompt)
        self.assertNotIn("mutation_statement", prompt)
        self.assertNotIn("equivalent mutant", prompt)

    def test_normalizer_rewrites_harness_coordinates_and_junit5(self):
        source, audit = normalize_test_source(
            """```java
package wrong;
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;
public class WrongName {
 @Test public void testValue() { assertEquals(1, new C().value()); }
}
```""",
            "p", "C_TestCTRLTest",
        )
        self.assertIn("package p;", source)
        self.assertIn("public class C_TestCTRLTest", source)
        self.assertIn("import org.junit.Test;", source)
        self.assertNotIn("jupiter", source)
        self.assertTrue(audit["junit5_rewritten_to_junit4"])
        self.assertEqual(1, audit["test_count"])

    def test_normalizer_accepts_multi_test_suite(self):
        source, audit = normalize_test_source(
            "public class X { @org.junit.Test public void testA(){} @org.junit.Test public void testB(){} }",
            "", "C_TestCTRLTest",
        )
        self.assertEqual(2, test_count(source))
        self.assertEqual(2, audit["test_count"])

    def test_normalizer_rejects_non_test_output(self):
        with self.assertRaises(ValueError):
            normalize_test_source("public class X {}", "p", "C_TestCTRLTest")

    def test_normalizer_balances_truncated_class_only_deterministically(self):
        source, audit = normalize_test_source(
            "public class X { @org.junit.Test public void testA(){ assertTrue(true); }",
            "", "C_TestCTRLTest",
        )
        self.assertEqual(1, audit["closing_braces_added"])
        self.assertTrue(source.rstrip().endswith("}"))

    def test_five_mutant_selection_retains_duplicate_associations(self):
        import json
        import tempfile

        rows = [
            {"project": "p", "class_name": "C", "method_signature": "m", "source_path": "C.java", "file_path": path}
            for path in ("one.class", "two.class", "three.class", "four.class", "five.class", "six.class")
        ]
        rows.append(dict(rows[0], association="duplicate"))
        with tempfile.TemporaryDirectory() as directory:
            manifest = Path(directory) / "manifest.jsonl"
            manifest.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
            selected = select_first_mutants(manifest, 5)
        self.assertEqual(6, len(selected[("p", "C", "m")]))
        self.assertNotIn("six.class", [row["file_path"] for row in selected[("p", "C", "m")]])


if __name__ == "__main__":
    unittest.main()
