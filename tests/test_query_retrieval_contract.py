from __future__ import annotations

import numpy as np
import pytest


class TestColPaliBinaryQuantizer:
    def test_float_to_binary_shape(self) -> None:
        from app.core.rag.colpali_quantization import ColPaliBinaryQuantizer

        vecs = np.random.randn(10, 128).astype(np.float32)
        binary = ColPaliBinaryQuantizer.float_to_binary(vecs)
        assert binary.shape == (10, 16)
        assert binary.dtype == np.int8

    def test_float_to_binary_1d_input_promoted(self) -> None:
        from app.core.rag.colpali_quantization import ColPaliBinaryQuantizer

        vec = np.random.randn(128).astype(np.float32)
        binary = ColPaliBinaryQuantizer.float_to_binary(vec)
        assert binary.shape == (1, 16)

    def test_binary_to_float_roundtrip_shape(self) -> None:
        from app.core.rag.colpali_quantization import ColPaliBinaryQuantizer

        vecs = np.ones((5, 128), dtype=np.float32)
        binary = ColPaliBinaryQuantizer.float_to_binary(vecs)
        restored = ColPaliBinaryQuantizer.binary_to_float(binary)
        assert restored.shape == (5, 128)
        assert restored.dtype == np.float32

    def test_positive_vectors_yield_all_ones_bits(self) -> None:
        from app.core.rag.colpali_quantization import ColPaliBinaryQuantizer

        all_pos = np.ones((1, 128), dtype=np.float32)
        binary = ColPaliBinaryQuantizer.float_to_binary(all_pos)
        restored = ColPaliBinaryQuantizer.binary_to_float(binary)
        assert np.all(restored == 1.0)

    def test_negative_vectors_yield_all_zero_bits(self) -> None:
        from app.core.rag.colpali_quantization import ColPaliBinaryQuantizer

        all_neg = -np.ones((1, 128), dtype=np.float32)
        binary = ColPaliBinaryQuantizer.float_to_binary(all_neg)
        restored = ColPaliBinaryQuantizer.binary_to_float(binary)
        assert np.all(restored == 0.0)

    def test_hamming_distance_matrix_shape(self) -> None:
        from app.core.rag.colpali_quantization import ColPaliBinaryQuantizer

        q = ColPaliBinaryQuantizer.float_to_binary(np.random.randn(4, 128).astype(np.float32))
        d = ColPaliBinaryQuantizer.float_to_binary(np.random.randn(7, 128).astype(np.float32))
        dist = ColPaliBinaryQuantizer.hamming_distance_matrix(q, d)
        assert dist.shape == (4, 7)

    def test_hamming_distance_self_is_zero(self) -> None:
        from app.core.rag.colpali_quantization import ColPaliBinaryQuantizer

        vecs = np.random.randn(5, 128).astype(np.float32)
        binary = ColPaliBinaryQuantizer.float_to_binary(vecs)
        dist = ColPaliBinaryQuantizer.hamming_distance_matrix(binary, binary)
        assert np.all(np.diag(dist) == 0.0)

    def test_max_sim_hamming_scalar_in_unit_range(self) -> None:
        from app.core.rag.colpali_quantization import ColPaliBinaryQuantizer

        q = np.random.randn(20, 128).astype(np.float32)
        d_binary = ColPaliBinaryQuantizer.float_to_binary(
            np.random.randn(627, 128).astype(np.float32)
        )
        score = ColPaliBinaryQuantizer.max_sim_hamming(q, d_binary)
        assert isinstance(score, float)
        assert 0.0 < score <= 1.0

    def test_max_sim_hamming_empty_query_returns_zero(self) -> None:
        from app.core.rag.colpali_quantization import ColPaliBinaryQuantizer

        q = np.empty((0, 128), dtype=np.float32)
        d_binary = ColPaliBinaryQuantizer.float_to_binary(
            np.random.randn(10, 128).astype(np.float32)
        )
        assert ColPaliBinaryQuantizer.max_sim_hamming(q, d_binary) == 0.0

    def test_max_sim_hamming_empty_doc_returns_zero(self) -> None:
        from app.core.rag.colpali_quantization import ColPaliBinaryQuantizer

        q = np.random.randn(5, 128).astype(np.float32)
        d_binary = np.empty((0, 16), dtype=np.int8)
        assert ColPaliBinaryQuantizer.max_sim_hamming(q, d_binary) == 0.0

    def test_max_sim_float_identical_vectors_positive(self) -> None:
        from app.core.rag.colpali_quantization import ColPaliBinaryQuantizer

        v = np.ones((10, 128), dtype=np.float32)
        score = ColPaliBinaryQuantizer.max_sim_float(v, v)
        assert score > 0.0

    def test_max_sim_float_sum_empty_returns_neg_inf(self) -> None:
        from app.core.rag.colpali_quantization import ColPaliBinaryQuantizer

        q = np.empty((0, 128), dtype=np.float32)
        d = np.random.randn(5, 128).astype(np.float32)
        assert ColPaliBinaryQuantizer.max_sim_float_sum(q, d) == float("-inf")

    def test_similar_doc_scores_higher_than_random_doc(self) -> None:
        from app.core.rag.colpali_quantization import ColPaliBinaryQuantizer

        rng = np.random.default_rng(42)
        query = rng.standard_normal((8, 128)).astype(np.float32)
        similar_doc = query + rng.standard_normal((8, 128)).astype(np.float32) * 0.05
        random_doc = rng.standard_normal((50, 128)).astype(np.float32)

        sim_bin = ColPaliBinaryQuantizer.float_to_binary(similar_doc)
        rand_bin = ColPaliBinaryQuantizer.float_to_binary(random_doc)

        score_similar = ColPaliBinaryQuantizer.max_sim_hamming(query, sim_bin)
        score_random = ColPaliBinaryQuantizer.max_sim_hamming(query, rand_bin)
        assert score_similar > score_random


class TestHierarchicalTokenPooler:
    def test_pool_factor_1_returns_unchanged(self) -> None:
        from app.core.rag.token_pooling import HierarchicalTokenPooler

        pooler = HierarchicalTokenPooler(pool_factor=1)
        arr = np.random.randn(100, 128).astype(np.float32)
        result = pooler.pool_embeddings(arr)
        assert result.shape == arr.shape

    def test_pool_factor_2_reduces_token_count(self) -> None:
        from app.core.rag.token_pooling import HierarchicalTokenPooler

        pooler = HierarchicalTokenPooler(pool_factor=2, min_tokens=1)
        arr = np.random.randn(100, 128).astype(np.float32)
        result = pooler.pool_embeddings(arr)
        assert result.shape[0] < arr.shape[0]
        assert result.shape[1] == 128

    def test_pool_factor_3_reduces_more_than_factor_2(self) -> None:
        from app.core.rag.token_pooling import HierarchicalTokenPooler

        arr = np.random.randn(120, 128).astype(np.float32)
        result2 = HierarchicalTokenPooler(pool_factor=2, min_tokens=1).pool_embeddings(arr)
        result3 = HierarchicalTokenPooler(pool_factor=3, min_tokens=1).pool_embeddings(arr)
        assert result3.shape[0] <= result2.shape[0]

    def test_output_is_l2_normalised(self) -> None:
        from app.core.rag.token_pooling import HierarchicalTokenPooler

        pooler = HierarchicalTokenPooler(pool_factor=2, min_tokens=1)
        arr = np.random.randn(50, 128).astype(np.float32)
        result = pooler.pool_embeddings(arr)
        norms = np.linalg.norm(result, axis=1)
        np.testing.assert_allclose(norms, np.ones(len(result)), atol=1e-5)

    def test_min_tokens_floor_respected(self) -> None:
        from app.core.rag.token_pooling import HierarchicalTokenPooler

        pooler = HierarchicalTokenPooler(pool_factor=10, min_tokens=32)
        arr = np.random.randn(64, 128).astype(np.float32)
        result = pooler.pool_embeddings(arr)
        assert result.shape[0] >= 32

    def test_already_at_min_tokens_no_pool(self) -> None:
        from app.core.rag.token_pooling import HierarchicalTokenPooler

        pooler = HierarchicalTokenPooler(pool_factor=2, min_tokens=32)
        arr = np.random.randn(32, 128).astype(np.float32)
        result = pooler.pool_embeddings(arr)
        assert result.shape == arr.shape

    def test_invalid_pool_factor_raises(self) -> None:
        from app.core.rag.token_pooling import HierarchicalTokenPooler

        with pytest.raises(ValueError, match="pool_factor"):
            HierarchicalTokenPooler(pool_factor=0)

    def test_1d_input_promoted_to_2d(self) -> None:
        from app.core.rag.token_pooling import HierarchicalTokenPooler

        pooler = HierarchicalTokenPooler(pool_factor=1)
        arr = np.random.randn(128).astype(np.float32)
        result = pooler.pool_embeddings(arr)
        assert result.ndim == 2

    def test_pool_batch_returns_same_length_as_input(self) -> None:
        from app.core.rag.token_pooling import HierarchicalTokenPooler

        pooler = HierarchicalTokenPooler(pool_factor=2, min_tokens=1)
        batch = [np.random.randn(n, 128).astype(np.float32) for n in (50, 80, 120)]
        results = pooler.pool_batch(batch)
        assert len(results) == 3
        for orig, res in zip(batch, results):
            assert res.shape[0] <= orig.shape[0]
            assert res.shape[1] == 128

    def test_estimate_reduction_ratio(self) -> None:
        from app.core.rag.token_pooling import HierarchicalTokenPooler

        pooler = HierarchicalTokenPooler(pool_factor=2, min_tokens=1)
        est = pooler.estimate_reduction(100)
        assert est["original"] == 100
        assert est["reduced"] == 50
        assert abs(est["ratio"] - 0.5) < 0.01


class TestNormalizeTopK:
    def _call(self, top_k, *, mode="dense", default=20, cap=120, sparse_min=50):
        from app.core.rag.retrieval_params import normalize_top_k

        return normalize_top_k(
            top_k,
            retrieval_mode=mode,
            default_top_k=default,
            top_k_cap=cap,
            sparse_min_k=sparse_min,
        )

    def test_sentinel_minus_one_uses_default(self) -> None:
        assert self._call(-1, default=30) == 30

    def test_value_below_one_clamped_to_one(self) -> None:
        assert self._call(0) == 1

    def test_negative_non_sentinel_clamped_to_one(self) -> None:
        assert self._call(-5) == 1

    def test_value_above_cap_clamped(self) -> None:
        assert self._call(200, cap=120) == 120

    def test_normal_value_passes_through(self) -> None:
        assert self._call(40) == 40

    def test_sparse_mode_enforces_min_k(self) -> None:
        assert self._call(10, mode="sparse_then_rerank", sparse_min=50) == 50

    def test_dual_mode_enforces_min_k(self) -> None:
        assert self._call(5, mode="dual_then_rerank", sparse_min=50) == 50

    def test_dense_mode_does_not_enforce_min_k(self) -> None:
        assert self._call(5, mode="dense", sparse_min=50) == 5

    def test_non_parseable_top_k_uses_default(self) -> None:
        assert self._call("not-a-number", default=25) == 25

    def test_sparse_min_already_satisfied_passes_through(self) -> None:
        assert self._call(80, mode="dual_then_rerank", sparse_min=50) == 80


class TestProviderTypeResolution:
    def test_embedding_provider_aliases(self) -> None:
        from app.core.rag.provider_types import EmbeddingProviderType

        for alias in ("http", "httpx", "model_server", "model-server"):
            assert EmbeddingProviderType.from_string(alias) == EmbeddingProviderType.HTTPX

    def test_embedding_provider_unknown_raises(self) -> None:
        from app.core.rag.provider_types import EmbeddingProviderType

        with pytest.raises(ValueError, match="Unknown embedding provider"):
            EmbeddingProviderType.from_string("bogus")

    def test_vector_search_milvus_aliases(self) -> None:
        from app.core.rag.provider_types import VectorSearchProviderType

        for alias in ("milvus", "layra", "layra_stack", "layra-stack"):
            assert VectorSearchProviderType.from_string(alias) == VectorSearchProviderType.MILVUS

    def test_vector_search_colpali_aliases(self) -> None:
        from app.core.rag.provider_types import VectorSearchProviderType

        for alias in ("milvus_colpali_patch_maxsim", "colpali_milvus", "colpali-maxsim"):
            assert (
                VectorSearchProviderType.from_string(alias)
                == VectorSearchProviderType.MILVUS_COLPALI_PATCH_MAXSIM
            )

    def test_vector_search_local_npz_aliases(self) -> None:
        from app.core.rag.provider_types import VectorSearchProviderType

        for alias in ("local_npz", "npz", "external_npz", "external-local-npz"):
            assert VectorSearchProviderType.from_string(alias) == VectorSearchProviderType.LOCAL_NPZ

    def test_vector_search_unknown_raises(self) -> None:
        from app.core.rag.provider_types import VectorSearchProviderType

        with pytest.raises(ValueError, match="Unknown vector search provider"):
            VectorSearchProviderType.from_string("neo4j")

    def test_metadata_provider_aliases(self) -> None:
        from app.core.rag.provider_types import MetadataProviderType

        cases: dict[MetadataProviderType, tuple[str, ...]] = {
            MetadataProviderType.LAYRA_STACK: ("layra", "layra_stack", "mongo", "mongodb"),
            MetadataProviderType.LAYFLOW_DATA_DIR: ("layflow_data_dir", "layflow-data-dir", "data_dir", "filesystem_data_dir"),
            MetadataProviderType.MILVUS_PAGES_SPARSE: ("milvus_pages_sparse", "pages_sparse", "external_pages_sparse"),
            MetadataProviderType.JSONL: ("jsonl", "external_jsonl", "external-extractions-jsonl"),
        }
        for expected, aliases in cases.items():
            for alias in aliases:
                assert MetadataProviderType.from_string(alias) == expected

    def test_evidence_blocks_provider_aliases(self) -> None:
        from app.core.rag.provider_types import EvidenceBlocksProviderType

        for alias in ("milvus_embeddinglist", "milvus-embeddinglist", "milvus", "embeddinglist"):
            assert (
                EvidenceBlocksProviderType.from_string(alias)
                == EvidenceBlocksProviderType.MILVUS_EMBEDDINGLIST
            )


class TestExtractEvidenceIds:
    def test_basic_extraction(self) -> None:
        from app.retrieval.citation_integrity import extract_evidence_ids

        ids = extract_evidence_ids("See [E01] and [E12] for details.")
        assert ids == ["E01", "E12"]

    def test_deduplication_preserves_order(self) -> None:
        from app.retrieval.citation_integrity import extract_evidence_ids

        ids = extract_evidence_ids("[E03] foo [E01] bar [E03] baz [E01]")
        assert ids == ["E03", "E01"]

    def test_single_digit_padded_to_two(self) -> None:
        from app.retrieval.citation_integrity import extract_evidence_ids

        ids = extract_evidence_ids("[E1] and [E9]")
        assert ids == ["E01", "E09"]

    def test_triple_digit_not_padded(self) -> None:
        from app.retrieval.citation_integrity import extract_evidence_ids

        ids = extract_evidence_ids("[E100] and [E200]")
        assert ids == ["E100", "E200"]

    def test_case_insensitive(self) -> None:
        from app.retrieval.citation_integrity import extract_evidence_ids

        ids = extract_evidence_ids("[e01] [E02] [e03]")
        assert ids == ["E01", "E02", "E03"]

    def test_empty_string_returns_empty(self) -> None:
        from app.retrieval.citation_integrity import extract_evidence_ids

        assert extract_evidence_ids("") == []

    def test_no_refs_returns_empty(self) -> None:
        from app.retrieval.citation_integrity import extract_evidence_ids

        assert extract_evidence_ids("No citations here.") == []

    def test_mixed_noise_text(self) -> None:
        from app.retrieval.citation_integrity import extract_evidence_ids

        ids = extract_evidence_ids("foo [E01] bar [ENOT] baz [E02]")
        assert ids == ["E01", "E02"]


class TestValidateCitations:
    def _make_ledger(self, evidence_ids: list[str]):
        from app.retrieval.evidence_ledger import EvidenceLedger, EvidenceItem

        items = [
            EvidenceItem(
                evidence_id=eid,
                anchor_id=eid,
                file_id="f1",
                page_number=1,
                block_id="b1",
                block_type="paragraph",
            )
            for eid in evidence_ids
        ]
        return EvidenceLedger(query="test query", items=items)

    def test_all_cited_known_ok(self) -> None:
        from app.retrieval.citation_integrity import validate_citations

        ledger = self._make_ledger(["E01", "E02"])
        report = validate_citations(text="See [E01] and [E02].", ledger=ledger)
        assert report.ok
        assert report.unknown_ids == []

    def test_unknown_cited_id_flagged(self) -> None:
        from app.retrieval.citation_integrity import validate_citations

        ledger = self._make_ledger(["E01"])
        report = validate_citations(text="See [E01] and [E99].", ledger=ledger)
        assert not report.ok
        assert "E99" in report.unknown_ids

    def test_uncited_ids_listed(self) -> None:
        from app.retrieval.citation_integrity import validate_citations

        ledger = self._make_ledger(["E01", "E02", "E03"])
        report = validate_citations(text="See [E01].", ledger=ledger)
        assert report.ok
        assert "E02" in report.uncited_ids
        assert "E03" in report.uncited_ids

    def test_require_valid_raises_on_unknown(self) -> None:
        from app.retrieval.citation_integrity import require_valid_citations

        ledger = self._make_ledger(["E01"])
        with pytest.raises(ValueError, match="Unknown evidence ids"):
            require_valid_citations(text="[E01] [E55]", ledger=ledger)

    def test_require_valid_passes_on_clean_text(self) -> None:
        from app.retrieval.citation_integrity import require_valid_citations

        ledger = self._make_ledger(["E01", "E02"])
        require_valid_citations(text="[E01] and [E02]", ledger=ledger)


@pytest.mark.asyncio
class TestIdentityReranker:
    async def test_sorts_by_initial_score_descending(self) -> None:
        from app.core.rag.reranking_pipeline import IdentityReranker, RerankCandidate

        candidates = [
            RerankCandidate(doc_id="a", content="A", initial_score=0.3),
            RerankCandidate(doc_id="b", content="B", initial_score=0.9),
            RerankCandidate(doc_id="c", content="C", initial_score=0.1),
        ]
        result = await IdentityReranker().rerank("q", candidates, top_k=3)
        assert [r.doc_id for r in result] == ["b", "a", "c"]

    async def test_top_k_truncates(self) -> None:
        from app.core.rag.reranking_pipeline import IdentityReranker, RerankCandidate

        candidates = [
            RerankCandidate(doc_id=str(i), content="x", initial_score=float(i))
            for i in range(10)
        ]
        result = await IdentityReranker().rerank("q", candidates, top_k=3)
        assert len(result) == 3

    async def test_rerank_score_set_to_initial(self) -> None:
        from app.core.rag.reranking_pipeline import IdentityReranker, RerankCandidate

        c = RerankCandidate(doc_id="x", content="y", initial_score=0.75)
        result = await IdentityReranker().rerank("q", [c], top_k=1)
        assert result[0].rerank_score == 0.75

    async def test_empty_candidates_returns_empty(self) -> None:
        from app.core.rag.reranking_pipeline import IdentityReranker

        result = await IdentityReranker().rerank("q", [], top_k=5)
        assert result == []
