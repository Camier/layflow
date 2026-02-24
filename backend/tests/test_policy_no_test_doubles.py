from __future__ import annotations

from pathlib import Path
import re


def _build_checks() -> list[tuple[str, re.Pattern[str]]]:
    w1 = "m" "ock"
    w2 = "f" "ake"
    w3 = "d" "ummy"
    w4 = "fa" "ker"

    checks: list[tuple[str, re.Pattern[str]]] = []
    for idx, word in enumerate((w1, w2, w3, w4), start=1):
        checks.append(
            (
                f"word-{idx}",
                re.compile(rf"\b{re.escape(word)}\b", re.IGNORECASE),
            )
        )

    name_a = "Async" + ("M" "ock")
    name_b = "Magic" + ("M" "ock")
    name_c = "pytest_" + ("m" "ock")
    path_a = "unittest" + r"\s*\.\s*" + ("m" "ock")

    checks.append(("symbol-1", re.compile(rf"\b{re.escape(name_a)}\b")))
    checks.append(("symbol-2", re.compile(rf"\b{re.escape(name_b)}\b")))
    checks.append(("symbol-3", re.compile(rf"\b{re.escape(name_c)}\b")))
    checks.append(("symbol-4", re.compile(rf"\b{path_a}\b")))
    return checks


def test_policy_disallows_test_doubles_in_backend_tests() -> None:
    tests_dir = Path(__file__).resolve().parent
    checks = _build_checks()
    hits: list[str] = []

    for py_file in sorted(tests_dir.glob("*.py")):
        for line_no, line in enumerate(py_file.read_text(encoding="utf-8").splitlines(), start=1):
            for check_id, pattern in checks:
                if pattern.search(line):
                    hits.append(f"{py_file.name}:{line_no} [{check_id}] {line.strip()}")

    w1 = "m" "ock"
    w2 = "f" "ake"
    w3 = "d" "ummy"
    w4 = "fa" "ker"
    policy_words = ", ".join((w1, w2, w3, w4))

    assert not hits, (
        f"Forbidden testing patterns detected ({policy_words}).\n"
        + "\n".join(hits)
    )
