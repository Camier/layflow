"""RAG (Retrieval-Augmented Generation) configuration settings."""

import pydantic
from .base import _discover_external_data_root
Field = pydantic.Field


class RAGSettings:
    """RAG pipeline configuration settings."""

    # Model settings
    colbert_model_path: str = "/model_weights/colqwen2.5-v0.2"
    model_server_url: str = Field(
        default="http://model-server:8005",
        description="Model server URL for embeddings and inference",
    )
    embedding_model: str = "local_colqwen"
    embedding_image_dpi: int = 200

    # Jina API
    jina_api_key: str = ""
    jina_embeddings_v4_url: str = "https://api.jina.ai/v1/embeddings"

    # Retrieval limits
    rag_max_query_vecs: int = 48
    rag_search_limit_cap: int = 120
    rag_candidate_images_cap: int = 120
    rag_vector_fetch_max_workers: int = 5
    rag_search_limit_min: int = 50
    rag_ef_min: int = 100
    rag_load_collection_once: bool = True

    # Debug
    rag_debug_retrieval: bool = Field(
        default=False,
        description="If true, log retrieval candidate counts and distinct file_id stats.",
    )

    # Retrieval mode
    rag_retrieval_mode: str = Field(
        default="dual_then_rerank",
        description="RAG retrieval mode: dense|hybrid|sparse_then_rerank|dual_then_rerank|maxsim_embeddinglist",
    )
    rag_pages_sparse_suffix: str = Field(
        default="_pages_sparse",
        description="Suffix for the page-level sparse collection.",
    )

    # EmbeddingList (Milvus 2.6)
    rag_embeddinglist_collection: str = Field(
        default="",
        description="EmbeddingList collection name.",
    )
    rag_embeddinglist_metric: str = Field(
        default="MAX_SIM_IP",
        description="Metric type for EmbeddingList search: MAX_SIM_IP or MAX_SIM_COSINE",
    )

    # Evidence blocks
    rag_evidence_blocks_enabled: bool = Field(default=True)
    rag_evidence_blocks_provider: str = Field(default="milvus_embeddinglist")
    rag_evidence_blocks_collection: str = Field(
        default="colpali_kanna_128_evidence_blocks_el"
    )
    rag_evidence_blocks_metric: str = Field(default="MAX_SIM_IP")
    rag_evidence_blocks_prefilter_level: str = Field(default="doc")
    rag_evidence_blocks_max_file_ids: int = Field(default=24, ge=1, le=200)
    rag_evidence_blocks_top_k: int = Field(default=24, ge=1, le=200)
    rag_evidence_blocks_datalab_root: str = Field(
        default="/LAB/@thesis/layflow/datalab_extraction",
    )
    rag_evidence_blocks_hydrate: bool = Field(default=True)
    rag_evidence_blocks_pair_captions: bool = Field(default=True)
    rag_evidence_blocks_prompt_max_items: int = Field(default=20, ge=1, le=200)
    rag_evidence_blocks_prompt_max_text_chars: int = Field(default=600, ge=50, le=5000)
    rag_evidence_blocks_citation_style: str = Field(default="apa")
    rag_evidence_blocks_attach_images: bool = Field(default=True)
    rag_evidence_blocks_max_images: int = Field(default=6, ge=0, le=50)
    rag_evidence_blocks_max_image_bytes: int = Field(
        default=1_800_000, ge=10_000, le=20_000_000
    )

    # Caching
    rag_cache_enabled: bool = Field(default=False)
    rag_cache_ttl: int = Field(default=3600, ge=60, le=86400)
    rag_cache_similarity: float = Field(default=0.95, ge=0.5, le=1.0)

    # Reranking
    rag_rerank_enabled: bool = Field(default=False)
    rag_rerank_type: str = Field(default="identity")
    rag_rerank_initial_top_k: int = Field(default=150, ge=10, le=1000)
    rag_rerank_final_top_k: int = Field(default=20, ge=1, le=200)
    rag_rerank_cross_encoder_model: str = Field(
        default="cross-encoder/ms-marco-MiniLM-L-6-v2"
    )

    # Citation integrity
    rag_citation_integrity_gate_enabled: bool = Field(default=True)
    rag_citation_integrity_gate_max_repairs: int = Field(default=1, ge=0, le=5)

    # Top-k settings
    rag_default_top_k: int = Field(default=50, ge=1, le=500)
    rag_top_k_cap: int = Field(default=120, ge=1, le=500)
    rag_default_score_threshold: float = Field(default=0.0, ge=-1e9, le=1e9)

    # Diversification
    rag_diverse_file_limit: int = Field(default=20, ge=1, le=200)
    rag_diverse_pages_per_file_cap: int = Field(default=3, ge=1, le=10)
    rag_fallback_text_cap: int = Field(default=20, ge=0, le=100)

    # Hybrid search
    rag_hybrid_enabled: bool = False
    rag_hybrid_ranker: str = "rrf"
    rag_hybrid_rrf_k: int = 60
    rag_hybrid_dense_weight: float = 0.7
    rag_hybrid_sparse_weight: float = 0.3

    # Provider settings
    rag_embedding_provider: str = Field(default="httpx")
    rag_vector_search_provider: str = Field(default="milvus")
    rag_metadata_provider: str = Field(default="layra_stack")
    rag_asset_provider: str = Field(default="filesystem")
    rag_base_id_map_json: str = Field(default="")

    # External stores
    external_vectors_manifest_jsonl: str = Field(default="")
    external_extractions_jsonl: str = Field(default="")
    external_assets_root: str = Field(default="")
    external_data_root: str = Field(
        default_factory=_discover_external_data_root,
    )
    external_neo4j_uri: str = Field(default="")
    external_neo4j_db: str = Field(default="")
    external_milvus_pages_sparse_collection: str = Field(default="")
    external_milvus_colpali_patch_collection: str = Field(default="")
    external_milvus_colpali_vector_field: str = Field(default="vector")
    external_milvus_colpali_candidate_patches: int = Field(default=200, ge=10, le=2000)
    external_milvus_colpali_max_pages: int = Field(default=50, ge=1, le=500)
    external_milvus_colpali_max_patches_per_page: int = Field(
        default=4096, ge=128, le=20000
    )
