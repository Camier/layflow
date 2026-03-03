#!/usr/bin/env python3
"""
Test script to validate graceful handling when pymilvus is unavailable.

This script tests the optional dependency patterns documented in:
  .sisyphus/evidence/repo-cleanup/optional-deps-policy.md

Run this script when pymilvus is NOT installed to verify graceful degradation.
"""

import sys
from pathlib import Path

# Add project root to path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))


def test_type_checking_pattern():
    """Test that TYPE_CHECKING pattern works correctly."""
    from typing import TYPE_CHECKING

    # This import is only evaluated by type checkers, not at runtime
    if TYPE_CHECKING:
        # This block is NEVER executed at runtime
        from pymilvus import MilvusClient  # noqa: F401

    print("✓ TYPE_CHECKING pattern: Import statement did not execute at runtime")
    return True


def test_deferred_import():
    """Test that deferred import raises clear error."""

    def get_milvus_client():
        try:
            from pymilvus import MilvusClient

            return MilvusClient(uri="http://localhost:19530")
        except ImportError as e:
            raise RuntimeError(
                "pymilvus is required for Milvus operations. "
                "Install with: pip install pymilvus>=2.3.0"
            ) from e

    try:
        get_milvus_client()
        print("✗ Deferred import: Should have raised RuntimeError")
        return False
    except RuntimeError as e:
        if "pymilvus is required" in str(e):
            print("✓ Deferred import: Raised clear error message")
            return True
        else:
            print(f"✗ Deferred import: Wrong error message: {e}")
            return False


def test_feature_detection():
    """Test feature detection pattern."""

    def has_milvus() -> bool:
        try:
            import pymilvus  # noqa: F401

            return True
        except ImportError:
            return False

    available = has_milvus()
    if not available:
        print("✓ Feature detection: Correctly detected pymilvus is unavailable")
        return True
    else:
        print("✗ Feature detection: Should have returned False")
        return False


def test_lazy_singleton():
    """Test lazy singleton pattern."""

    class _LazyClient:
        _inner = None

        def _get_inner(self):
            if self._inner is None:
                try:
                    from pymilvus import MilvusClient

                    self._inner = MilvusClient(uri="http://localhost:19530")
                except ImportError as e:
                    raise RuntimeError("pymilvus required") from e
            return self._inner

        def __getattr__(self, name):
            return getattr(self._get_inner(), name)

    client = _LazyClient()
    try:
        # Accessing any attribute triggers lazy load
        _ = client.some_method
        print("✗ Lazy singleton: Should have raised RuntimeError")
        return False
    except RuntimeError:
        print("✓ Lazy singleton: Deferred error until first use")
        return True


def test_current_milvus_module():
    """Test importing the current milvus module (expected to fail)."""
    try:
        # This SHOULD fail because of module-level imports
        import importlib.util

        spec = importlib.util.find_spec("app.db.milvus")
        if spec:
            # Try to load the module
            import app.db.milvus  # noqa: F401

            print(
                "✗ Current module: Imported successfully (unexpected - pymilvus may be installed)"
            )
            return False
        else:
            print("? Current module: Could not find spec")
            return None
    except ImportError as e:
        if "pymilvus" in str(e):
            print(f"✗ Current module: Fails at import time due to hard import: {e}")
            print("  → This is the problem that needs to be fixed")
            return False
        else:
            print(f"? Current module: Different import error: {e}")
            return None


def main():
    """Run all tests."""
    print("=" * 60)
    print("Testing Optional Dependency Patterns")
    print("=" * 60)
    print()

    results = []

    # Test patterns
    print("Pattern Tests:")
    print("-" * 40)
    results.append(("TYPE_CHECKING", test_type_checking_pattern()))
    results.append(("Deferred Import", test_deferred_import()))
    results.append(("Feature Detection", test_feature_detection()))
    results.append(("Lazy Singleton", test_lazy_singleton()))
    print()

    # Test current module state
    print("Current Module State:")
    print("-" * 40)
    results.append(("Current milvus.py", test_current_milvus_module()))
    print()

    # Summary
    print("=" * 60)
    print("Summary:")
    print("-" * 40)
    passed = sum(1 for _, r in results if r is True)
    failed = sum(1 for _, r in results if r is False)
    unknown = sum(1 for _, r in results if r is None)

    for name, result in results:
        status = (
            "✓ PASS" if result is True else ("✗ FAIL" if result is False else "? N/A")
        )
        print(f"  {status}: {name}")

    print()
    print(f"Passed: {passed}, Failed: {failed}, N/A: {unknown}")
    print()

    if failed > 0:
        print("Action Required:")
        print("  - Apply TYPE_CHECKING pattern to app/db/milvus.py")
        print("  - Apply TYPE_CHECKING pattern to app/db/milvus_strategies.py")
        print("  - See: .sisyphus/evidence/repo-cleanup/optional-deps-policy.md")
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
