"""Build the focal-method inference context for the TestCTRL adaptation."""

from __future__ import print_function


def build_testctrl_context(target_context):
    """Keep the native focal-method input separate from harness coordinates.

    TestCTRL's released inference script sends only ``src_fm`` to the trained
    policy.  Package and class names below are retained solely so the common
    Java harness can request and compile a complete source file.
    """
    focal_method = str(target_context.get("method_body") or "").strip()
    if not focal_method:
        raise ValueError("TestCTRL target context contains no focal method body")
    return {
        "schema_version": 1,
        "class_name": target_context["class_name"],
        "simple_class_name": target_context["simple_class_name"],
        "method_name": target_context["method_name"],
        "method_signature": target_context["method_signature"],
        "package_name": target_context.get("package_name") or "",
        "focal_method": focal_method,
        "native_inference_input": "Focal method: {0}\n\nTest case: ".format(
            focal_method
        ),
        "context_encoding": "focal_method_only_plus_harness_coordinates",
    }
