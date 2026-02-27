# workflow/sandbox.py
"""
Simple subprocess-based code executor for workflow nodes.

Runs Python code directly on the host via subprocess with timeout support.
Includes utilities for normalizing workflow template code.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
import uuid
from typing import List, Optional, Dict

from ..core.config import settings
from ..core.logging import logger

# Legacy env var names kept for compatibility
SANDBOX_MEMORY_LIMIT = os.getenv("SANDBOX_MEMORY_LIMIT", "256m")

VALID_PACKAGE_NAME = re.compile(r"^[a-zA-Z0-9]([a-zA-Z0-9._-]*[a-zA-Z0-9])?$")
VALID_VERSION = re.compile(r"^[a-zA-Z0-9._+-]*$")
VALID_PIP_INDEX_URL = re.compile(r"^https?://[a-zA-Z0-9.-]+(:[0-9]+)?(/.*)?$")


def _fix_dedent_helpers_in_main(code: str) -> str:
    """Fix a common workflow-template bug where helper defs are dedented out of `main`.

    Several workflow_v5 templates contain code like:

        def main(inputs):
            import json
        def _parse_struct(...):
            ...
            return default

            kb_map = _parse_struct(...)
            ...

    Because `_parse_struct` is at column 0, the following 4-space-indented block
    is parsed as part of `_parse_struct` (often after a `return`), making `main`
    a silent no-op. We fix this by indenting `_parse_struct` (and its body) into
    `main`, while leaving the subsequent `main` body at 4 spaces.
    """
    if not isinstance(code, str) or "def main(inputs):" not in code:
        return code

    lines = code.splitlines()
    try:
        main_i = next(
            i for i, ln in enumerate(lines) if ln.strip() == "def main(inputs):"
        )
    except StopIteration:
        return code

    # Find a dedented helper right after main. We only handle the known pattern.
    helper_i = None
    for i in range(main_i + 1, min(len(lines), main_i + 20)):
        if lines[i].startswith("def _parse_struct("):
            helper_i = i
            break
        # Stop scanning once we hit obvious main-body code.
        if lines[i].startswith("    ") and " = " in lines[i]:
            break
    if helper_i is None:
        return code

    # The helper in these templates ends with a line exactly "    return default".
    end_i = None
    for i in range(helper_i + 1, len(lines)):
        if lines[i] == "    return default":
            end_i = i
    if end_i is None:
        return code

    # If there's nothing after the helper, nothing to fix.
    if end_i >= len(lines) - 1:
        return code

    # Apply the indentation fix.
    fixed = list(lines)
    fixed[helper_i] = "    " + fixed[helper_i]
    for i in range(helper_i + 1, end_i + 1):
        fixed[i] = "    " + fixed[i]
    return "\n".join(fixed)


def _normalize_code_text(code: str) -> str:
    """Normalize code node payloads that were serialized with escaped newlines.

    Some workflow JSON exports store code as a single line containing literal
    backslash sequences (e.g. '\\n', '\\"'). Writing that verbatim into a .py
    file turns most of it into a comment (because it typically starts with '#'),
    making the node a silent no-op.
    """
    if not isinstance(code, str):
        return ""

    out = code
    if "\n" not in out:
        # Heuristic: only try to decode when it looks like an escaped blob.
        if "\\n" in out or "\\t" in out or '\\"' in out:
            try:
                out = out.encode("utf-8").decode("unicode_escape")
            except Exception:
                out = out.replace("\\n", "\n").replace('\\"', '"')

    # Even when the code already has newlines, it may contain the v5 dedent bug.
    out = _fix_dedent_helpers_in_main(out)
    return out


def _node_utils_py() -> str:
    """Generate node_utils.py content for import in workflow code nodes."""
    return (
        "from __future__ import annotations\n"
        "\n"
        "from typing import Any\n"
        "\n"
        "\n"
        "def safe_parse(v: Any) -> Any:\n"
        "    import ast\n"
        "    import json\n"
        "\n"
        "    if not isinstance(v, str):\n"
        "        return v\n"
        "\n"
        "    try:\n"
        "        return json.loads(v)\n"
        "    except (json.JSONDecodeError, TypeError):\n"
        "        pass\n"
        "\n"
        "    try:\n"
        "        return ast.literal_eval(v)\n"
        "    except (ValueError, SyntaxError, TypeError):\n"
        "        return v\n"
        "\n"
        "\n"
        "def get_val(inputs: dict[str, Any], key: str, default: Any) -> Any:\n"
        "    v = inputs.get(key, default)\n"
        "    if isinstance(v, str) and v != '':\n"
        "        return safe_parse(v)\n"
        "    return v\n"
    )


def _write_script(
    script_path: str,
    code: str,
    inputs: Optional[Dict[str, str]] = None,
) -> None:
    """Write a Python script file with inputs and code."""
    workspace_dir = os.path.dirname(script_path)

    # If the code references node_utils, materialize it next to the script
    if isinstance(code, str) and "node_utils" in code:
        node_utils_path = os.path.join(workspace_dir, "node_utils.py")
        try:
            with open(node_utils_path, "w", encoding="utf-8") as f_utils:
                f_utils.write(_node_utils_py())
        except Exception:
            pass  # Non-fatal; the script execution will surface the import error

    with open(script_path, "w", encoding="utf-8") as f:
        if inputs:
            for k, v in inputs.items():
                if isinstance(v, str):
                    f.write(f"{k} = {v!r}\n")
                else:
                    f.write(f"{k} = {v}\n")
        f.write("inputs = locals().copy()\n")
        f.write(_normalize_code_text(code) + "\n")
        f.write("\nif 'main' in globals() and callable(main):\n    main(inputs)\n")


class CodeSandbox:
    """Execute workflow code nodes via subprocess.

    This is a simple executor that runs Python code directly on the host.
    No containerization or isolation is provided - use only with trusted code.

    Attributes:
        workspace_dir: Directory where scripts are written
        failed: Whether the last execution failed
    """

    def __init__(self, image: str = "python-sandbox:latest"):
        """Initialize the sandbox.

        Args:
            image: Ignored (kept for API compatibility with legacy Docker sandbox)
        """
        del image  # Unused, kept for API compatibility
        self.container = None  # Legacy attribute, always None
        self.workspace_dir: Optional[str] = None
        self.failed = False

        # Use configured shared volume or temp directory
        shared = str(getattr(settings, "sandbox_shared_volume", "") or "").strip()
        self.shared_volume = shared if shared else tempfile.gettempdir()
        os.makedirs(self.shared_volume, exist_ok=True)

    @classmethod
    async def get_all_images(cls) -> List[str]:
        """Return empty list (Docker image management removed).

        Kept for API compatibility with legacy code.
        """
        return []

    @classmethod
    async def delete_image(
        cls, image_ref: str, force: bool = False, noprune: bool = False
    ) -> dict:
        """Return error (Docker image management removed).

        Kept for API compatibility with legacy code.
        """
        return {
            "status": "error",
            "message": "Docker image management is no longer supported",
            "error_type": "DockerRemoved",
        }

    async def __aenter__(self):
        session_id = uuid.uuid4().hex
        self.workspace_dir = os.path.join(self.shared_volume, f"sandbox_{session_id}")
        os.makedirs(self.workspace_dir, exist_ok=True)
        return self

    async def __aexit__(self, exc_type, exc, tb):
        if self.workspace_dir:
            try:
                await asyncio.to_thread(
                    shutil.rmtree, self.workspace_dir, ignore_errors=True
                )
            except Exception:
                logger.warning("CodeSandbox cleanup failed", exc_info=True)
            self.workspace_dir = None

    async def start(self):
        """No-op (kept for API compatibility)."""
        pass

    async def commit(self, repository: str, tag: str = "latest") -> str:
        """Raise error (Docker commit removed)."""
        raise RuntimeError("Docker commit is no longer supported")

    async def execute(
        self,
        code: str,
        inputs: Optional[Dict[str, str]] = None,
        pip: Optional[Dict[str, str]] = None,
        image_url: str = "",
        remove: bool = False,
        timeout: int = 3600,
    ) -> dict:
        """Execute Python code and return the output.

        Args:
            code: Python code to execute
            inputs: Variables to inject before code execution
            pip: Ignored (per-node pip install not supported)
            image_url: Ignored
            remove: Ignored
            timeout: Maximum execution time in seconds

        Returns:
            dict with 'result' key containing stdout+stderr

        Raises:
            RuntimeError: If workspace not initialized or execution fails
            ValueError: If execution times out
        """
        if not self.workspace_dir:
            self.failed = True
            raise RuntimeError("CodeSandbox workspace_dir not set (not entered).")

        script_name = f"script_{uuid.uuid4().hex}.py"
        script_path = os.path.join(self.workspace_dir, script_name)

        # Write script file
        await asyncio.to_thread(_write_script, script_path, code, inputs)

        # Execute script
        try:
            proc = await asyncio.to_thread(
                subprocess.run,
                ["python", script_path],
                capture_output=True,
                text=True,
                timeout=timeout,
                env={**os.environ, "PYTHONNOUSERSITE": "1"},
            )
        except subprocess.TimeoutExpired as e:
            self.failed = True
            raise ValueError("Run timed out") from e

        combined = (proc.stdout or "") + (proc.stderr or "")
        if proc.returncode != 0:
            self.failed = True
            raise RuntimeError(
                combined.strip() or f"CodeSandbox exit_code={proc.returncode}"
            )

        return {"result": combined.strip()}


# Import asyncio at the end to avoid circular import issues with the async methods
import asyncio  # noqa: E402

# Legacy alias (HostCodeSandbox was the old name for host-based execution)
HostCodeSandbox = CodeSandbox
