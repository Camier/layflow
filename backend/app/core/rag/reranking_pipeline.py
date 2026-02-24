"""Two-stage retrieve-then-rerank pipeline for RAG.

Implements a pluggable reranking layer that sits between initial vector
retrieval and final result delivery.  Supports:

  - Cross-encoder reranking (local, via sentence-transformers if available)
  - Cohere reranker API (cloud, high quality)
  - ColPali MaxSim reranking (already built into the patch provider)
  - Identity reranker (no-op, for A/B testing)

Typical usage::

    pipeline = RerankingPipeline(
        reranker=CrossEncoderReranker(),
        initial_top_k=150,
        final_top_k=20,
    )
    reranked = await pipeline.rerank(query, candidates)

References:
  - Cohere reranker: https://docs.cohere.com/reference/rerank
  - Cross-encoder: https://www.sbert.net/docs/cross_encoder/usage/usage.html
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable


from app.core.logging import logger


@dataclass
class RerankCandidate:
    """A retrieval candidate to be reranked.

    Attributes:
        doc_id: Unique document/page identifier.
        content: Text content used for reranking.
        initial_score: Score from the first-stage retriever.
        metadata: Arbitrary metadata (file_id, page_number, etc.).
        rerank_score: Score assigned by the reranker (set after reranking).
    """

    doc_id: str
    content: str
    initial_score: float = 0.0
    metadata: dict[str, Any] = field(default_factory=dict)
    rerank_score: float | None = None


@runtime_checkable
class Reranker(Protocol):
    """Protocol for reranker implementations."""

    async def rerank(
        self,
        query: str,
        candidates: list[RerankCandidate],
        top_k: int,
    ) -> list[RerankCandidate]:
        """Return top_k candidates sorted by rerank score (descending)."""
        ...


# ------------------------------------------------------------------ #
# Reranker implementations                                            #
# ------------------------------------------------------------------ #


class IdentityReranker:
    """No-op reranker: returns candidates sorted by initial_score."""

    async def rerank(
        self,
        query: str,
        candidates: list[RerankCandidate],
        top_k: int,
    ) -> list[RerankCandidate]:
        sorted_candidates = sorted(
            candidates, key=lambda c: c.initial_score, reverse=True
        )
        for c in sorted_candidates:
            c.rerank_score = c.initial_score
        return sorted_candidates[:top_k]


class CrossEncoderReranker:
    """Local cross-encoder reranker using sentence-transformers.

    Falls back to :class:`IdentityReranker` if sentence-transformers is not
    installed, so the pipeline degrades gracefully.

    Args:
        model_name: HuggingFace model identifier.
        batch_size: Inference batch size.
    """

    DEFAULT_MODEL = "cross-encoder/ms-marco-MiniLM-L-6-v2"

    def __init__(
        self,
        model_name: str = DEFAULT_MODEL,
        batch_size: int = 32,
    ) -> None:
        self._model_name = model_name
        self._batch_size = batch_size
        self._model: Any = None

    def _load_model(self) -> Any:
        if self._model is not None:
            return self._model
        try:
            from sentence_transformers import CrossEncoder  # type: ignore[import]

            self._model = CrossEncoder(self._model_name)
            logger.info(f"CrossEncoderReranker: loaded {self._model_name}")
        except ImportError:
            logger.warning(
                "CrossEncoderReranker: sentence-transformers not installed. "
                "Falling back to identity reranking."
            )
            self._model = None
        return self._model

    async def rerank(
        self,
        query: str,
        candidates: list[RerankCandidate],
        top_k: int,
    ) -> list[RerankCandidate]:
        if not candidates:
            return []

        model = self._load_model()
        if model is None:
            return await IdentityReranker().rerank(query, candidates, top_k)

        pairs = [[query, c.content] for c in candidates]
        loop = asyncio.get_running_loop()

        def _predict() -> list[float]:
            return model.predict(pairs, batch_size=self._batch_size).tolist()

        scores: list[float] = await loop.run_in_executor(None, _predict)

        for candidate, score in zip(candidates, scores):
            candidate.rerank_score = float(score)

        sorted_candidates = sorted(
            candidates, key=lambda c: c.rerank_score or 0.0, reverse=True
        )
        return sorted_candidates[:top_k]


class CohereReranker:
    """Cloud reranker using the Cohere Rerank API.

    Args:
        api_key: Cohere API key (from env, not hardcoded).
        model: Cohere rerank model name.
    """

    DEFAULT_MODEL = "rerank-english-v2.0"

    def __init__(
        self,
        api_key: str,
        model: str = DEFAULT_MODEL,
    ) -> None:
        self._api_key = api_key
        self._model = model

    async def rerank(
        self,
        query: str,
        candidates: list[RerankCandidate],
        top_k: int,
    ) -> list[RerankCandidate]:
        if not candidates:
            return []
        try:
            import cohere  # type: ignore[import]
        except ImportError:
            logger.warning(
                "CohereReranker: cohere package not installed. Falling back to identity."
            )
            return await IdentityReranker().rerank(query, candidates, top_k)

        co = cohere.AsyncClient(self._api_key)
        try:
            response = await co.rerank(
                model=self._model,
                query=query,
                documents=[c.content for c in candidates],
                top_n=top_k,
            )
        except Exception as exc:
            logger.warning(
                f"CohereReranker: API call failed ({exc}), falling back to identity."
            )
            return await IdentityReranker().rerank(query, candidates, top_k)

        reranked: list[RerankCandidate] = []
        for result in response.results:
            candidate = candidates[result.index]
            candidate.rerank_score = float(result.relevance_score)
            reranked.append(candidate)

        return reranked


# ------------------------------------------------------------------ #
# Pipeline                                                            #
# ------------------------------------------------------------------ #


class RerankingPipeline:
    """Two-stage retrieve-then-rerank pipeline.

    Wraps any :class:`Reranker` implementation and enforces the
    retrieve-150 / rerank-to-20 pattern recommended by the literature.

    Args:
        reranker: The reranker to use.
        initial_top_k: Number of candidates from first-stage retrieval.
        final_top_k: Number of results after reranking.
    """

    def __init__(
        self,
        reranker: Reranker | None = None,
        initial_top_k: int = 150,
        final_top_k: int = 20,
    ) -> None:
        self._reranker: Reranker = reranker or IdentityReranker()
        self.initial_top_k = initial_top_k
        self.final_top_k = final_top_k

    async def rerank(
        self,
        query: str,
        candidates: list[RerankCandidate],
        top_k: int | None = None,
    ) -> list[RerankCandidate]:
        """Rerank ``candidates`` for ``query``.

        Args:
            query: The user query string.
            candidates: Candidates from first-stage retrieval.
            top_k: Override ``final_top_k`` for this call.

        Returns:
            Reranked list of at most ``top_k`` candidates.
        """
        k = top_k if top_k is not None else self.final_top_k
        if not candidates:
            return []

        logger.debug(
            f"reranking_pipeline: reranking {len(candidates)} candidates -> top {k} "
            f"using {type(self._reranker).__name__}"
        )
        return await self._reranker.rerank(query, candidates, k)

    @staticmethod
    def hits_to_candidates(hits: list[dict[str, Any]]) -> list[RerankCandidate]:
        """Convert VectorSearchHit dicts to RerankCandidate objects."""
        candidates = []
        for h in hits:
            content = (
                h.get("text_preview")
                or h.get("content")
                or h.get("filename")
                or str(h.get("file_id", ""))
            )
            candidates.append(
                RerankCandidate(
                    doc_id=f"{h.get('file_id', '')}:{h.get('page_number', 0)}",
                    content=content,
                    initial_score=float(h.get("score", 0.0)),
                    metadata={k: v for k, v in h.items() if k not in ("score",)},
                )
            )
        return candidates

    @staticmethod
    def candidates_to_hits(candidates: list[RerankCandidate]) -> list[dict[str, Any]]:
        """Convert reranked candidates back to VectorSearchHit dicts."""
        hits = []
        for c in candidates:
            hit = dict(c.metadata)
            hit["score"] = (
                c.rerank_score if c.rerank_score is not None else c.initial_score
            )
            hits.append(hit)
        return hits
