from __future__ import annotations

import hashlib

import pytest

from app.core.rag.contextual_retrieval import ContextualRetrievalGenerator


class MemoryCache:
    def __init__(self) -> None:
        self.store: dict[str, str] = {}

    async def get(self, key: str) -> str | None:
        return self.store.get(key)

    async def set(self, key: str, value: str, ttl: int) -> None:
        _ = ttl
        self.store[key] = value


class SequenceLLM:
    def __init__(self) -> None:
        self.calls = 0

    async def generate(
        self, prompt: str, max_tokens: int, temperature: float
    ) -> str:
        _ = prompt, max_tokens, temperature
        self.calls += 1
        return f"context-{self.calls}"


@pytest.mark.asyncio
async def test_contextual_retrieval_cache_is_document_aware() -> None:
    cache = MemoryCache()
    llm = SequenceLLM()
    generator = ContextualRetrievalGenerator(llm, cache=cache, max_doc_chars=8000)

    first = await generator.generate_context(
        chunk="Introduction",
        full_document="Document A body with unique references.",
        doc_metadata={"title": "Doc A", "source": "a.pdf"},
    )
    second = await generator.generate_context(
        chunk="Introduction",
        full_document="Document B body with different references.",
        doc_metadata={"title": "Doc B", "source": "b.pdf"},
    )

    assert first != second
    assert llm.calls == 2


@pytest.mark.asyncio
async def test_contextual_retrieval_reads_legacy_chunk_only_cache_key() -> None:
    cache = MemoryCache()
    llm = SequenceLLM()
    generator = ContextualRetrievalGenerator(llm, cache=cache, max_doc_chars=8000)
    chunk = "Shared heading"
    legacy_key = f"ctx:{hashlib.md5(chunk.encode()).hexdigest()}"
    cache.store[legacy_key] = "legacy-context"

    value = await generator.generate_context(
        chunk=chunk,
        full_document="Any document body",
        doc_metadata={"title": "Legacy"},
    )

    assert value == "legacy-context"
    assert llm.calls == 0


@pytest.mark.asyncio
async def test_contextual_retrieval_rejects_non_positive_concurrency() -> None:
    generator = ContextualRetrievalGenerator(SequenceLLM(), cache=None)

    with pytest.raises(ValueError, match="concurrency must be >= 1"):
        await generator.contextualize_chunks_batch(
            chunks=["x"],
            full_document="doc",
            concurrency=0,
        )

    with pytest.raises(ValueError, match="concurrency must be >= 1"):
        await generator.contextualize_chunks_batch(
            chunks=["x"],
            full_document="doc",
            concurrency=-1,
        )
