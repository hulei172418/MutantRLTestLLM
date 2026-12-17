"""TestCTRL inference prompt and deterministic Java response normalization."""

from __future__ import print_function

import re


BASELINE = "TestCTRL-DS-Adapted"
UPSTREAM_ARTIFACT = "10.6084/m9.figshare.28235750.v1"
GENERATION_STAGE = "testctrl_generation"

SYSTEM_PROMPT = """You are the inference policy for TestCTRL-style Java unit-test generation.
Internally infer the focal method's intention and diverse possible inputs,
including normal, boundary, abnormal, and rare values. Use those intermediate
steps to generate a coverage-oriented test suite. Return only one complete Java
8/JUnit 4 source file; do not reveal the intermediate reasoning and do not use
mutation information."""


def build_generation_prompt(context, test_class_name):
    return """Focal method:
```java
{focal_method}
```

Generate the TestCTRL inference result for this focal method. Before writing
code, reason internally in the paper's order:
1. Determine the precise intention of the method and each relevant operation.
2. Identify at least five diverse scenario categories and concrete inputs,
   including typical, boundary, null/empty when type-correct, invalid or
   exception-triggering, and rare/unexpected cases.
3. Select deterministic tests that maximize feasible focal-method line and
   branch coverage while checking behavior with meaningful assertions.

The reasoning is internal. Return code only, using this compilation contract:
- one complete Java 8/JUnit 4 source file in a fenced `java` block;
- package `{package_name}` and public class `{test_class_name}`;
- target class `{class_name}` and method `{method_signature}`;
- one or more independent `@Test public void test...()` methods;
- `org.junit.Test` and `org.junit.Assert`, never JUnit Jupiter;
- no placeholders, nondeterminism, production-code changes, or mutation logic;
- use reflection only when required by the production API, and Mockito only if
  it is already present on the subject project's classpath.

As in the released TestCTRL inference script, the focal method above is the
only semantic program input. Package/class values are harness coordinates, not
additional behavioral evidence.
""".format(
        focal_method=context["focal_method"],
        package_name=context.get("package_name") or "",
        test_class_name=test_class_name,
        class_name=context["class_name"],
        method_signature=context["method_signature"],
    )


def extract_java(content):
    text = str(content or "").strip()
    fenced = re.findall(r"```(?:java)?\s*([\s\S]*?)```", text, re.IGNORECASE)
    return (max(fenced, key=len) if fenced else text).strip()


def _brace_end(source, opening):
    depth = 0
    quote = None
    escaped = False
    line_comment = False
    block_comment = False
    index = opening
    while index < len(source):
        char = source[index]
        nxt = source[index + 1] if index + 1 < len(source) else ""
        if line_comment:
            if char in "\r\n":
                line_comment = False
        elif block_comment:
            if char == "*" and nxt == "/":
                block_comment = False
                index += 1
        elif quote:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == quote:
                quote = None
        elif char == "/" and nxt == "/":
            line_comment = True
            index += 1
        elif char == "/" and nxt == "*":
            block_comment = True
            index += 1
        elif char in ('"', "'"):
            quote = char
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return index + 1
        index += 1
    return None


def _insert_imports(source, values):
    missing = [value for value in values if value not in source]
    if not missing:
        return source, []
    package = re.search(r"(?m)^\s*package\s+[^;]+;\s*", source)
    at = package.end() if package else 0
    return source[:at] + "\n" + "\n".join(missing) + "\n" + source[at:], missing


def normalize_test_source(content, package_name, test_class_name):
    source = extract_java(content)
    if not source:
        raise ValueError("TestCTRL response is empty")
    junit5_rewritten = "org.junit.jupiter" in source or "@BeforeEach" in source or "@AfterEach" in source
    source = source.replace("org.junit.jupiter.api.Test", "org.junit.Test")
    source = source.replace("org.junit.jupiter.api.Assertions", "org.junit.Assert")
    source = source.replace("org.junit.jupiter.api.BeforeEach", "org.junit.Before")
    source = source.replace("org.junit.jupiter.api.AfterEach", "org.junit.After")
    source = source.replace("@BeforeEach", "@Before").replace("@AfterEach", "@After")

    package_match = re.search(r"(?m)^\s*package\s+[^;]+;", source)
    desired_package = "package {0};".format(package_name) if package_name else ""
    original_package = package_match.group(0).strip() if package_match else ""
    if package_match:
        source = source[: package_match.start()] + desired_package + source[package_match.end() :]
    elif desired_package:
        source = desired_package + "\n\n" + source

    class_match = re.search(r"\bpublic\s+(?:final\s+)?class\s+([A-Za-z_$][\w$]*)", source)
    if not class_match:
        raise ValueError("TestCTRL response has no public test class")
    old_name = class_match.group(1)
    source = re.sub(r"\b{0}\b".format(re.escape(old_name)), test_class_name, source)
    source, imports_added = _insert_imports(
        source, ("import org.junit.Test;", "import static org.junit.Assert.*;")
    )
    if not re.search(r"@(?:org\.junit\.)?Test\b", source):
        raise ValueError("TestCTRL response contains no JUnit test method")

    class_match = re.search(
        r"\bpublic\s+(?:final\s+)?class\s+{0}\b".format(re.escape(test_class_name)),
        source,
    )
    opening = source.find("{", class_match.end())
    if opening < 0:
        raise ValueError("TestCTRL response has no test-class body")
    closing = _brace_end(source, opening)
    braces_added = 0
    if closing is None:
        braces_added = max(0, source.count("{") - source.count("}"))
        if braces_added:
            source = source.rstrip() + "\n" + ("}\n" * braces_added)
            closing = _brace_end(source, opening)
    if closing is None:
        raise ValueError("TestCTRL response has unbalanced test-class braces")
    source = source[:closing].strip() + "\n"
    audit = {
        "schema_version": 1,
        "policy": "deterministic harness normalization only; no LLM repair",
        "junit5_rewritten_to_junit4": junit5_rewritten,
        "original_package_declaration": original_package,
        "package_rewritten": original_package != desired_package,
        "original_class_name": old_name,
        "class_name_rewritten": old_name != test_class_name,
        "imports_added": imports_added,
        "closing_braces_added": braces_added,
        "test_count": test_count(source),
        "assertion_count": len(
            re.findall(
                r"\b(?:Assert\.)?assert(?:ArrayEquals|Equals|False|NotEquals|NotNull|NotSame|Null|Same|That|Throws|True)\s*\(",
                source,
            )
        ),
    }
    return source, audit


def test_count(source):
    return len(re.findall(r"@(?:org\.junit\.)?Test\b", source or ""))
