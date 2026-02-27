from __future__ import annotations

import ast
import json
from pathlib import Path

import pytest

from app.engine.sandbox import _normalize_code_text
from tools import run_workflow_headless as headless


CANONICAL_TEMPLATE_FILES = (
    "workflow_v5_CONFIGURED_FIXED_SANITIZED.json",
    "workflow_THESIS_BLUEPRINT_PLUS_EVAL_AUTOREPAIR_MERGED_v1_SANITIZED.json",
    "workflow_THESIS_OUTLINE_ACADEMIC_GENERIC_v2_COHERENCE_HUMAN_SMART.json",
)
OUTLINE_TEMPLATE = "workflow_THESIS_OUTLINE_ACADEMIC_GENERIC_v2_COHERENCE_HUMAN_SMART.json"

TEMPLATES_DIR = (
    Path(__file__).resolve().parents[1] / "app" / "workflow_assets" / "templates"
)


def _load_template(template_name: str) -> dict:
    workflow_path = TEMPLATES_DIR / template_name
    assert workflow_path.is_file(), f"Missing template: {workflow_path}"
    return json.loads(workflow_path.read_text(encoding="utf-8"))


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


def test_outline_template_code_nodes_define_main() -> None:
    workflow = _load_template(OUTLINE_TEMPLATE)

    for node in workflow.get("nodes", []):
        if node.get("type") != "code":
            continue

        code = _normalize_code_text(node.get("data", {}).get("code", ""))
        tree = ast.parse(code)
        has_main = any(
            isinstance(body_node, ast.FunctionDef) and body_node.name == "main"
            for body_node in tree.body
        )
        assert has_main, f"Code node {node.get('id')} missing top-level main(inputs)"


def test_template_directory_has_no_backup_snapshots() -> None:
    backup_files = sorted(p.name for p in TEMPLATES_DIR.glob("*.bak*"))
    assert backup_files == [], (
        "Move template backup snapshots to artifacts/workflow_template_archives/: "
        f"{backup_files}"
    )
