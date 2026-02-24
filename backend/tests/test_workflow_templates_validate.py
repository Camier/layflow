from __future__ import annotations

import json
from pathlib import Path

import pytest

from scripts import run_workflow_headless as headless


CANONICAL_TEMPLATE_FILES = (
    "workflow_v5_CONFIGURED_FIXED_SANITIZED.json",
    "workflow_THESIS_BLUEPRINT_PLUS_EVAL_AUTOREPAIR_MERGED_v1_SANITIZED.json",
)

TEMPLATES_DIR = (
    Path(__file__).resolve().parents[1] / "app" / "engine" / "templates"
)


@pytest.mark.parametrize("template_name", CANONICAL_TEMPLATE_FILES)
def test_canonical_template_validate_only_gate(template_name: str, capsys: pytest.CaptureFixture[str]) -> None:
    workflow_path = TEMPLATES_DIR / template_name
    assert workflow_path.is_file(), f"Missing canonical template: {workflow_path}"

    exit_code = headless.main(
        ["--workflow", str(workflow_path), "--validate-only", "--username", "pytest"]
    )
    assert exit_code == 0, f"validate-only failed for {template_name}"

    out = capsys.readouterr().out.strip()
    payload = json.loads(out)
    assert payload["ok"] is True
