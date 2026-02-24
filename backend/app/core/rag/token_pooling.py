"""Hierarchical token pooling for ColPali patch embeddings.

Reduces the number of patch vectors per page by clustering similar patches
and averaging within each cluster.  This trades a small accuracy loss for
significant storage and compute savings:

  pool_factor=2  -> ~50% vector reduction, ~99% accuracy retained
  pool_factor=3  -> ~67% vector reduction, ~97.8% accuracy retained

References:
  - Answer.AI pooling blog: https://www.answer.ai/posts/colbert-pooling.html
  - ColPali Engine: https://github.com/illuin-tech/colpali
"""

from __future__ import annotations

import numpy as np

from app.core.logging import logger


def _agglomerative_pool(embeddings: np.ndarray, n_clusters: int) -> np.ndarray:
    """Pool embeddings using scipy agglomerative clustering.

    Falls back to fixed-window mean-pooling if scipy is unavailable.

    Args:
        embeddings: ``(n, dim)`` float32 array.
        n_clusters: Target number of output vectors.

    Returns:
        ``(n_clusters, dim)`` float32 array, L2-normalised.
    """
    try:
        from scipy.cluster.hierarchy import fclusterdata  # type: ignore[import]

        labels = fclusterdata(
            embeddings.astype(np.float64),
            t=n_clusters,
            criterion="maxclust",
            metric="cosine",
            method="average",
        )  # labels in [1, n_clusters]

        pooled = np.array(
            [embeddings[labels == i].mean(axis=0) for i in range(1, n_clusters + 1)],
            dtype=np.float32,
        )
    except Exception as exc:
        logger.debug(
            f"token_pooling: scipy unavailable or failed ({exc}), using window pooling"
        )
        pooled = _window_pool(embeddings, n_clusters)

    norms = np.linalg.norm(pooled, axis=1, keepdims=True)
    norms = np.where(norms == 0, 1.0, norms)
    return (pooled / norms).astype(np.float32)


def _window_pool(embeddings: np.ndarray, n_clusters: int) -> np.ndarray:
    """Simple fixed-window mean-pooling fallback."""
    n = len(embeddings)
    indices = np.array_split(np.arange(n), n_clusters)
    return np.array(
        [embeddings[idx].mean(axis=0) for idx in indices if len(idx) > 0],
        dtype=np.float32,
    )


class HierarchicalTokenPooler:
    """Reduce ColPali patch token count via hierarchical clustering.

    Example::

        pooler = HierarchicalTokenPooler(pool_factor=2)
        patches = np.random.randn(627, 128).astype(np.float32)
        reduced = pooler.pool_embeddings(patches)  # (313, 128)

    Args:
        pool_factor: Default reduction factor.  ``pool_factor=2`` halves the
            token count; ``pool_factor=3`` reduces by two-thirds.
        min_tokens: Never pool below this many tokens (safety floor).
    """

    def __init__(self, pool_factor: int = 2, min_tokens: int = 32) -> None:
        if pool_factor < 1:
            raise ValueError(f"pool_factor must be >= 1, got {pool_factor}")
        self.pool_factor = pool_factor
        self.min_tokens = max(1, min_tokens)

    def pool_embeddings(
        self,
        embeddings: np.ndarray,
        pool_factor: int | None = None,
    ) -> np.ndarray:
        """Pool a single page's patch embeddings.

        Args:
            embeddings: ``(n_tokens, dim)`` float32 array.
            pool_factor: Override the instance default.

        Returns:
            ``(n_clusters, dim)`` float32 array, L2-normalised.
            Returns ``embeddings`` unchanged if already at or below
            ``min_tokens`` or if ``pool_factor == 1``.
        """
        arr = np.asarray(embeddings, dtype=np.float32)
        if arr.ndim == 1:
            arr = arr.reshape(1, -1)

        n_tokens = len(arr)
        factor = pool_factor if pool_factor is not None else self.pool_factor

        if factor <= 1 or n_tokens <= self.min_tokens:
            return arr

        n_clusters = max(self.min_tokens, n_tokens // factor)
        if n_clusters >= n_tokens:
            return arr

        logger.debug(
            f"token_pooling: {n_tokens} tokens -> {n_clusters} clusters "
            f"(factor={factor})"
        )
        return _agglomerative_pool(arr, n_clusters)

    def pool_batch(
        self,
        batch: list[np.ndarray],
        pool_factor: int | None = None,
    ) -> list[np.ndarray]:
        """Pool a list of per-page embedding arrays.

        Args:
            batch: List of ``(n_tokens_i, dim)`` arrays (one per page).
            pool_factor: Override the instance default.

        Returns:
            List of pooled arrays, same length as ``batch``.
        """
        return [self.pool_embeddings(emb, pool_factor=pool_factor) for emb in batch]

    def estimate_reduction(
        self,
        n_tokens: int,
        pool_factor: int | None = None,
    ) -> dict[str, int | float]:
        """Estimate the reduction for a given token count.

        Returns a dict with ``original``, ``reduced``, and ``ratio`` keys.
        """
        factor = pool_factor if pool_factor is not None else self.pool_factor
        reduced = max(self.min_tokens, n_tokens // factor)
        return {
            "original": n_tokens,
            "reduced": reduced,
            "ratio": round(reduced / n_tokens, 3) if n_tokens > 0 else 1.0,
        }
