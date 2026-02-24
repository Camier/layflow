"""Tests for ColPali binary quantization.

Refactored from test_query_retrieval_contract.py for better maintainability.
Tests the binary quantization of ColPali embeddings for efficient MaxSim computation.
"""
from __future__ import annotations

import numpy as np
import pytest

from app.core.rag.colpali_quantization import ColPaliBinaryQuantizer


class TestFloatToBinary:
    """Tests for float_to_binary conversion."""

    def test_shape_reduction_128_to_16(self) -> None:
        """128-dim float vector compresses to 16-byte binary."""
        vecs = np.random.randn(10, 128).astype(np.float32)
        binary = ColPaliBinaryQuantizer.float_to_binary(vecs)
        assert binary.shape == (10, 16)
        assert binary.dtype == np.int8

    def test_1d_input_promoted_to_2d(self) -> None:
        """Single 1D vector is promoted to 2D (1, 16)."""
        vec = np.random.randn(128).astype(np.float32)
        binary = ColPaliBinaryQuantizer.float_to_binary(vec)
        assert binary.shape == (1, 16)

    def test_positive_values_yield_all_ones_bits(self) -> None:
        """All-positive vector yields all 1.0 after roundtrip."""
        all_pos = np.ones((1, 128), dtype=np.float32)
        binary = ColPaliBinaryQuantizer.float_to_binary(all_pos)
        restored = ColPaliBinaryQuantizer.binary_to_float(binary)
        assert np.all(restored == 1.0)

    def test_negative_values_yield_all_zero_bits(self) -> None:
        """All-negative vector yields all 0.0 after roundtrip."""
        all_neg = -np.ones((1, 128), dtype=np.float32)
        binary = ColPaliBinaryQuantizer.float_to_binary(all_neg)
        restored = ColPaliBinaryQuantizer.binary_to_float(binary)
        assert np.all(restored == 0.0)


class TestBinaryToFloatRoundtrip:
    """Tests for binary_to_float conversion and roundtrip fidelity."""

    def test_roundtrip_preserves_shape(self) -> None:
        """Roundtrip preserves original shape."""
        vecs = np.ones((5, 128), dtype=np.float32)
        binary = ColPaliBinaryQuantizer.float_to_binary(vecs)
        restored = ColPaliBinaryQuantizer.binary_to_float(binary)
        assert restored.shape == (5, 128)
        assert restored.dtype == np.float32


class TestHammingDistance:
    """Tests for Hamming distance matrix computation."""

    def test_matrix_shape(self) -> None:
        """Distance matrix shape matches query x doc counts."""
        q = ColPaliBinaryQuantizer.float_to_binary(
            np.random.randn(4, 128).astype(np.float32)
        )
        d = ColPaliBinaryQuantizer.float_to_binary(
            np.random.randn(7, 128).astype(np.float32)
        )
        dist = ColPaliBinaryQuantizer.hamming_distance_matrix(q, d)
        assert dist.shape == (4, 7)

    def test_self_distance_is_zero(self) -> None:
        """Distance from a vector to itself is zero."""
        vecs = np.random.randn(5, 128).astype(np.float32)
        binary = ColPaliBinaryQuantizer.float_to_binary(vecs)
        dist = ColPaliBinaryQuantizer.hamming_distance_matrix(binary, binary)
        assert np.all(np.diag(dist) == 0.0)


class TestMaxSimHamming:
    """Tests for MaxSim scoring with Hamming distance."""

    def test_score_in_unit_range(self) -> None:
        """MaxSim Hamming score is normalized to (0, 1]."""
        q = np.random.randn(20, 128).astype(np.float32)
        d_binary = ColPaliBinaryQuantizer.float_to_binary(
            np.random.randn(627, 128).astype(np.float32)
        )
        score = ColPaliBinaryQuantizer.max_sim_hamming(q, d_binary)
        assert isinstance(score, float)
        assert 0.0 < score <= 1.0

    def test_empty_query_returns_zero(self) -> None:
        """Empty query returns zero score."""
        q = np.empty((0, 128), dtype=np.float32)
        d_binary = ColPaliBinaryQuantizer.float_to_binary(
            np.random.randn(10, 128).astype(np.float32)
        )
        assert ColPaliBinaryQuantizer.max_sim_hamming(q, d_binary) == 0.0

    def test_empty_doc_returns_zero(self) -> None:
        """Empty document returns zero score."""
        q = np.random.randn(5, 128).astype(np.float32)
        d_binary = np.empty((0, 16), dtype=np.int8)
        assert ColPaliBinaryQuantizer.max_sim_hamming(q, d_binary) == 0.0

    def test_similar_doc_scores_higher_than_random(self) -> None:
        """A doc similar to query scores higher than random docs."""
        rng = np.random.default_rng(42)
        query = rng.standard_normal((8, 128)).astype(np.float32)
        similar_doc = query + rng.standard_normal((8, 128)).astype(np.float32) * 0.05
        random_doc = rng.standard_normal((50, 128)).astype(np.float32)

        sim_bin = ColPaliBinaryQuantizer.float_to_binary(similar_doc)
        rand_bin = ColPaliBinaryQuantizer.float_to_binary(random_doc)

        score_similar = ColPaliBinaryQuantizer.max_sim_hamming(query, sim_bin)
        score_random = ColPaliBinaryQuantizer.max_sim_hamming(query, rand_bin)
        assert score_similar > score_random


class TestMaxSimFloat:
    """Tests for full-precision MaxSim (for comparison)."""

    def test_identical_vectors_positive_score(self) -> None:
        """Identical vectors produce positive MaxSim."""
        v = np.ones((10, 128), dtype=np.float32)
        score = ColPaliBinaryQuantizer.max_sim_float(v, v)
        assert score > 0.0

    def test_empty_query_sum_returns_neg_inf(self) -> None:
        """Empty query in sum mode returns -inf."""
        q = np.empty((0, 128), dtype=np.float32)
        d = np.random.randn(5, 128).astype(np.float32)
        assert ColPaliBinaryQuantizer.max_sim_float_sum(q, d) == float("-inf")
