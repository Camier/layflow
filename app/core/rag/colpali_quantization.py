"""ColPali binary quantization utilities.

Implements sign-based binary quantization for ColPali patch vectors and
Hamming-distance MaxSim scoring, following the Vespa scaling approach:
  - 128-dim float32 -> 128-bit binary (packed as 16 int8 bytes)
  - 32x storage reduction
  - 3.5x speedup via Hamming vs dot-product
  - Accuracy drop: ~52.4 -> 51.6 nDCG@5 (negligible for thesis use)

References:
  - Vespa: https://blog.vespa.ai/scaling-colpali-to-billions/
  - ColPali paper: https://arxiv.org/abs/2407.01449
"""

from __future__ import annotations

import numpy as np

from app.core.logging import logger


class ColPaliBinaryQuantizer:
    """Sign-based binary quantization for ColPali patch vectors.

    Converts float32 patch embeddings to packed binary (int8) vectors for
    efficient storage and Hamming-distance MaxSim scoring.

    Usage::

        q_float = np.random.randn(20, 128).astype(np.float32)   # query tokens
        d_float = np.random.randn(627, 128).astype(np.float32)  # page patches

        d_binary = ColPaliBinaryQuantizer.float_to_binary(d_float)  # (627, 16)
        score = ColPaliBinaryQuantizer.max_sim_hamming(q_float, d_binary)
    """

    # Expected vector dimension for ColPali/ColQwen models.
    VECTOR_DIM: int = 128
    # Packed binary bytes per vector (128 bits / 8 bits per byte).
    BINARY_BYTES: int = 16

    @staticmethod
    def float_to_binary(vectors: np.ndarray) -> np.ndarray:
        """Convert float32 vectors to packed binary (int8) representation.

        Args:
            vectors: ``(n, 128)`` float32 array of L2-normalised patch vectors.

        Returns:
            ``(n, 16)`` int8 array -- 128 bits packed into 16 bytes per row.

        Notes:
            Sign binarisation: positive values -> bit 1, non-positive -> bit 0.
        """
        if vectors.ndim == 1:
            vectors = vectors.reshape(1, -1)
        if vectors.shape[-1] != ColPaliBinaryQuantizer.VECTOR_DIM:
            logger.warning(
                f"ColPaliBinaryQuantizer: expected dim={ColPaliBinaryQuantizer.VECTOR_DIM}, "
                f"got {vectors.shape[-1]}. Proceeding anyway."
            )
        arr = np.asarray(vectors, dtype=np.float32)
        bits = (arr > 0).astype(np.uint8)  # (n, dim)
        packed = np.packbits(bits, axis=-1)  # (n, dim//8) uint8
        return packed.view(np.int8)  # reinterpret as int8

    @staticmethod
    def binary_to_float(binary: np.ndarray) -> np.ndarray:
        """Unpack binary vectors back to float32 (0.0 or 1.0 values).

        Args:
            binary: ``(n, 16)`` int8 packed binary array.

        Returns:
            ``(n, 128)`` float32 array with values in {0.0, 1.0}.
        """
        arr = np.asarray(binary, dtype=np.uint8)
        unpacked = np.unpackbits(arr, axis=-1)  # (n, 128) uint8
        return unpacked.astype(np.float32)

    @staticmethod
    def hamming_distance_matrix(
        query_binary: np.ndarray,
        doc_binary: np.ndarray,
    ) -> np.ndarray:
        """Pairwise Hamming distances between query and doc binary vectors.

        Args:
            query_binary: ``(nq, 16)`` int8 packed binary query tokens.
            doc_binary:   ``(nd, 16)`` int8 packed binary doc patches.

        Returns:
            ``(nq, nd)`` float32 matrix of Hamming distances.
        """
        q = np.asarray(query_binary, dtype=np.uint8)  # (nq, 16)
        d = np.asarray(doc_binary, dtype=np.uint8)  # (nd, 16)
        # XOR then popcount via unpackbits.
        xor = q[:, np.newaxis, :] ^ d[np.newaxis, :, :]  # (nq, nd, 16)
        bit_counts = np.unpackbits(xor, axis=-1).sum(axis=-1)  # (nq, nd)
        return bit_counts.astype(np.float32)

    @staticmethod
    def max_sim_hamming(
        query_float: np.ndarray,
        page_binary: np.ndarray,
    ) -> float:
        """MaxSim score using Hamming distance (binary doc, float query).

        Similarity = 1 / (1 + hamming_distance).
        Aggregates per-query-token maxima via *mean* for a bounded score in
        (0, 1] comparable across queries of different lengths.

        Args:
            query_float: ``(nq, 128)`` float32 query token vectors.
            page_binary: ``(nd, 16)`` int8 packed binary page patch vectors.

        Returns:
            Scalar MaxSim score in (0, 1].
        """
        if query_float.size == 0 or page_binary.size == 0:
            return 0.0
        q_bin = ColPaliBinaryQuantizer.float_to_binary(query_float)  # (nq, 16)
        distances = ColPaliBinaryQuantizer.hamming_distance_matrix(q_bin, page_binary)
        similarities = 1.0 / (1.0 + distances)  # (nq, nd)
        per_token_max = similarities.max(axis=1)  # (nq,)
        return float(per_token_max.mean())

    @staticmethod
    def max_sim_float(
        query: np.ndarray,
        doc: np.ndarray,
    ) -> float:
        """Standard float MaxSim via inner product, mean-aggregated.

        Uses *mean* (not sum) for a score comparable across query lengths.

        Args:
            query: ``(nq, dim)`` float32 query token vectors.
            doc:   ``(nd, dim)`` float32 doc patch vectors.

        Returns:
            Scalar MaxSim score.
        """
        if query.size == 0 or doc.size == 0:
            return 0.0
        q = np.asarray(query, dtype=np.float32)
        d = np.asarray(doc, dtype=np.float32)
        sim = q @ d.T  # (nq, nd)
        return float(np.max(sim, axis=1).mean())

    @staticmethod
    def max_sim_float_sum(
        query: np.ndarray,
        doc: np.ndarray,
    ) -> float:
        """Standard float MaxSim with *sum* aggregation (original ColPali paper).

        Kept for backward-compatibility with the existing provider which uses
        ``np.max(sim, axis=1).sum()``.
        """
        if query.size == 0 or doc.size == 0:
            return float("-inf")
        q = np.asarray(query, dtype=np.float32)
        d = np.asarray(doc, dtype=np.float32)
        sim = q @ d.T  # (nq, nd)
        return float(np.max(sim, axis=1).sum())
