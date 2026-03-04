from __future__ import annotations

import ast
import json
import re
from pathlib import Path

import pytest

from app.engine.sandbox import _normalize_code_text
from tools import run_workflow_headless as headless


RUNTIME_GATED_TEMPLATE_FILES = (
    "workflow_v5_CONFIGURED_FIXED_SANITIZED.json",
    "workflow_THESIS_BLUEPRINT_PLUS_EVAL_AUTOREPAIR_MERGED_v1_SANITIZED.json",
    "workflow_THESIS_OUTLINE_ACADEMIC_GENERIC_v2_COHERENCE_HUMAN_SMART.json",
)
OUTLINE_TEMPLATE = "workflow_THESIS_OUTLINE_ACADEMIC_GENERIC_v2_COHERENCE_HUMAN_SMART.json"
WORKFLOW_OUTPUT_ACTIVE_KEEP_LIST = (
    "workflow_output/README.md",
    "workflow_output/WORKFLOWS.md",
    "workflow_output/sceletium_thesis_data.json",
    "workflow_output/sceletium_thesis_full.md",
    "workflow_output/sceletium_thesis_outline.md",
)

TEMPLATES_DIR = (
    Path(__file__).resolve().parents[1] / "app" / "workflow_assets" / "templates"
)
REPO_ROOT = Path(__file__).resolve().parents[1]
TEMPLATE_README = TEMPLATES_DIR / "README.md"
WORKFLOW_OUTPUT_README = REPO_ROOT / "workflow_output" / "README.md"
OWNERSHIP_FILE = REPO_ROOT / "OWNERSHIP.md"
GITIGNORE_FILE = REPO_ROOT / ".gitignore"


def _load_template(template_name: str) -> dict:
    workflow_path = TEMPLATES_DIR / template_name
    assert workflow_path.is_file(), f"Missing template: {workflow_path}"
    return json.loads(workflow_path.read_text(encoding="utf-8"))


@pytest.mark.parametrize("template_name", RUNTIME_GATED_TEMPLATE_FILES)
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


def _extract_bullets_from_h2(markdown_path: Path, heading: str) -> list[str]:
    text = markdown_path.read_text(encoding="utf-8")
    capture = False
    bullets: list[str] = []

    for line in text.splitlines():
        if line.strip() == f"## {heading}":
            capture = True
            continue
        if capture and line.startswith("## "):
            break
        if capture:
            match = re.match(r"^\s*-\s+`([^`]+)`\s*$", line)
            if match:
                bullets.append(match.group(1))

    return bullets


def test_template_readme_runtime_gated_section_matches_validate_gate() -> None:
    documented = _extract_bullets_from_h2(
        TEMPLATE_README, "Runtime-Gated Canonical Templates"
    )
    assert tuple(documented) == RUNTIME_GATED_TEMPLATE_FILES


def test_workflow_output_active_keep_list_matches_docs_and_gitignore() -> None:
    readme_keep_list = _extract_bullets_from_h2(
        WORKFLOW_OUTPUT_README, "Tracked Keep-List (Active Policy)"
    )
    assert tuple(readme_keep_list) == WORKFLOW_OUTPUT_ACTIVE_KEEP_LIST

    ownership_text = OWNERSHIP_FILE.read_text(encoding="utf-8")
    for path in WORKFLOW_OUTPUT_ACTIVE_KEEP_LIST:
        assert f"`{path}`" in ownership_text, f"Missing keep-list path in OWNERSHIP.md: {path}"

    gitignore_lines = GITIGNORE_FILE.read_text(encoding="utf-8").splitlines()
    unignored_workflow_output_paths = tuple(
        line[1:]
        for line in gitignore_lines
        if line.startswith("!workflow_output/")
    )
    assert unignored_workflow_output_paths == WORKFLOW_OUTPUT_ACTIVE_KEEP_LIST
