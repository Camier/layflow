import base64
from io import BytesIO
import json
import httpx
from typing import Literal, Optional, List, Union, Tuple, Dict, cast
from app.core.config import settings
from app.core.logging import logger
from app.core.circuit_breaker import embedding_service_circuit


# Module-level singleton HTTP clients for connection pooling
# These are lazily initialized and reused across requests
_local_embedding_client: Optional[httpx.AsyncClient] = None
_jina_client: Optional[httpx.AsyncClient] = None
_sparse_client: Optional[httpx.AsyncClient] = None

# Connection pool limits
_HTTP_LIMITS = httpx.Limits(max_keepalive_connections=5, max_connections=10)

EmbeddingData = Union[
    List[str],
    List[BytesIO],
    List[Tuple[str, Tuple[str, BytesIO, str]]],
]


async def _get_local_client() -> httpx.AsyncClient:
    """Get or create the singleton HTTP client for local embedding service."""
    global _local_embedding_client
    if _local_embedding_client is None:
        _local_embedding_client = httpx.AsyncClient(
            timeout=httpx.Timeout(connect=10.0, read=120.0, write=60.0, pool=10.0),
            limits=_HTTP_LIMITS,
        )
    return _local_embedding_client


async def _get_jina_client() -> httpx.AsyncClient:
    """Get or create the singleton HTTP client for Jina API."""
    global _jina_client
    if _jina_client is None:
        _jina_client = httpx.AsyncClient(
            timeout=httpx.Timeout(connect=10.0, read=120.0, write=60.0, pool=10.0),
            limits=_HTTP_LIMITS,
        )
    return _jina_client


async def _get_sparse_client() -> httpx.AsyncClient:
    """Get or create the singleton HTTP client for sparse embeddings."""
    global _sparse_client
    if _sparse_client is None:
        _sparse_client = httpx.AsyncClient(
            timeout=httpx.Timeout(connect=5.0, read=60.0, write=30.0, pool=5.0),
            limits=_HTTP_LIMITS,
        )
    return _sparse_client


async def close_embedding_clients() -> None:
    """Close all singleton HTTP clients. Call during app shutdown."""
    global _local_embedding_client, _jina_client, _sparse_client
    for name, client in [
        ("local", _local_embedding_client),
        ("jina", _jina_client),
        ("sparse", _sparse_client),
    ]:
        if client is not None:
            try:
                await client.aclose()
                logger.info(f"Closed {name} embedding HTTP client")
            except Exception as e:
                logger.warning(f"Error closing {name} embedding client: {e}")
    _local_embedding_client = None
    _jina_client = None
    _sparse_client = None


# from tenacity import retry, stop_after_attempt, wait_exponential
# @retry(
#     stop=stop_after_attempt(3),
#     wait=wait_exponential(multiplier=1, min=4, max=10)
# )
@embedding_service_circuit
async def get_embeddings_from_httpx(
    data: EmbeddingData,
    endpoint: Literal["embed_text", "embed_image"],
    embedding_model: str = settings.embedding_model,
    jina_api_key: Optional[str] = settings.jina_api_key,
    jina_task: Optional[str] = None,
) -> List[List[float]]:
    """
    获取嵌入向量，支持本地模型服务和Jina Embeddings V4 API

    Args:
        data: 输入数据 - 文本时为list[str]，图片时为list[BytesIO]或本地请求格式
        endpoint: 端点类型（embed_text/embed_image）
        embedding_method: 嵌入方法（local_colqwen/jina_embeddings_v4）
        jina_api_key: Jina API密钥（使用Jina时必需）
        jina_task: 覆盖默认的Jina任务类型（可选）
    """
    # Guard: callers sometimes pass an empty list (e.g., optional retrieval paths).
    # Downstream helpers access data[0], so we short-circuit here.
    if not data:
        logger.info(f"Embedding request skipped (0 items) | Endpoint: {endpoint}")
        return []

    normalized_embedding_model: Literal["local_colqwen", "jina_embeddings_v4"]
    if embedding_model in ("local_colqwen", "jina_embeddings_v4"):
        normalized_embedding_model = embedding_model
    else:
        logger.warning(
            "Unsupported embedding model configured: %s; falling back to local_colqwen",
            embedding_model,
        )
        normalized_embedding_model = "local_colqwen"

    try:
        if normalized_embedding_model == "jina_embeddings_v4":
            if not jina_api_key:
                raise ValueError("API key is required for Jina embeddings")
            resolved_jina_api_key = cast(str, jina_api_key)
            return await _get_jina_embeddings(
                data=data,
                endpoint=endpoint,
                api_key=resolved_jina_api_key,
                task_override=jina_task,
            )
        else:
            return await _get_local_embeddings(data=data, endpoint=endpoint)
    except Exception as e:
        logger.error(f"Embedding request failed: {str(e)}")
        raise


async def _get_local_embeddings(
    data: EmbeddingData,
    endpoint: Literal["embed_text", "embed_image"],
) -> List[List[float]]:
    """从本地模型服务获取嵌入向量"""
    logger.info(
        f"Requesting local embeddings | Endpoint: {endpoint} | Items: {len(data)}"
    )

    client = await _get_local_client()
    try:
        if endpoint == "embed_text":
            # 确保输入是文本列表
            if not all(isinstance(item, str) for item in data):
                error_msg = "All data items must be strings for text embedding"
                logger.error(error_msg)
                raise TypeError(error_msg)

            response = await client.post(
                f"{settings.model_server_url}/{endpoint}",
                json={"queries": data},
            )
        else:
            # 处理不同的图片输入格式
            first_item = data[0]
            if isinstance(first_item, tuple):
                local_request_data = cast(
                    List[Tuple[str, Tuple[str, BytesIO, str]]],
                    data,
                )
                files: List[Tuple[str, Tuple[str, BytesIO, str]]]
                files = local_request_data
            elif isinstance(first_item, BytesIO):
                image_data = cast(List[BytesIO], data)
                files = []
                for i, img_io in enumerate(image_data):
                    img_io.seek(0)  # 重置读取位置
                    files.append(("images", (f"image_{i}.png", img_io, "image/png")))
            else:
                error_msg = "Image data must be BytesIO objects or request tuples"
                logger.error(error_msg)
                raise TypeError(error_msg)

            response = await client.post(
                f"{settings.model_server_url}/{endpoint}",
                files=files,
            )

        response.raise_for_status()
        logger.info("Successfully processed embeddings from local embedding model")
        return response.json()["embeddings"]

    except httpx.HTTPStatusError as e:
        error_detail = f"Local embedding model request failed: {e.response.text}"
        logger.error(f"{error_detail} | Status: {e.response.status_code}")
        raise Exception(error_detail)
    except json.JSONDecodeError as e:
        error_detail = f"Local embedding model response parsing failed: {e}"
        logger.error(error_detail)
        raise Exception(error_detail)
    except Exception as e:
        logger.error(f"Unexpected error in local embedding embeddings: {str(e)}")
        raise


async def _get_jina_embeddings(
    data: EmbeddingData,
    endpoint: Literal["embed_text", "embed_image"],
    api_key: str,
    task_override: Optional[str] = None,
) -> List[List[float]]:
    """从Jina Embeddings V4 API获取嵌入向量"""

    if not api_key:
        error_msg = "API key is required for Jina embeddings"
        logger.error(error_msg)
        raise ValueError(error_msg)

    # 设置默认任务类型
    task_mapping = {"embed_text": "retrieval.query", "embed_image": "retrieval.passage"}
    task = task_override or task_mapping[endpoint]

    # 准备请求头
    headers = {"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"}

    # 构建请求体
    payload = {"model": "jina-embeddings-v4", "task": task, "return_multivector": True}

    # 根据端点类型处理输入数据
    if endpoint == "embed_text":
        # 验证文本输入
        if not all(isinstance(item, str) for item in data):
            error_msg = "All data items must be strings for text embedding"
            raise TypeError(error_msg)
        payload["input"] = [{"text": text} for text in data]

    elif endpoint == "embed_image":
        # 处理不同的图片输入格式
        image_data: List[Dict[str, str]] = []
        first_item = data[0]

        if isinstance(first_item, tuple):
            image_request_data = cast(
                List[Tuple[str, Tuple[str, BytesIO, str]]],
                data,
            )
            # 从本地请求格式中提取BytesIO对象
            for _field_name, (_filename, img_io, _content_type) in image_request_data:
                img_io.seek(0)  # 重置读取位置
                base64_image = base64.b64encode(img_io.read()).decode("utf-8")
                image_data.append({"image": base64_image})

        elif isinstance(first_item, BytesIO):
            image_binary_data = cast(List[BytesIO], data)
            # 直接处理BytesIO对象
            for img_io in image_binary_data:
                img_io.seek(0)  # 重置读取位置
                base64_image = base64.b64encode(img_io.read()).decode("utf-8")
                image_data.append({"image": base64_image})
        else:
            error_msg = "Image data must be BytesIO objects or request tuples"
            logger.error(error_msg)
            raise TypeError(error_msg)

        payload["input"] = image_data

    else:
        error_msg = f"Unsupported embedding endpoint: {endpoint}"
        logger.error(error_msg)
        raise ValueError(error_msg)

    # 发送API请求
    client = await _get_jina_client()
    try:
        logger.info(
            f"Sending request to Jina API | URL: {settings.jina_embeddings_v4_url} | Embedding Type: {endpoint}"
        )
        response = await client.post(
            settings.jina_embeddings_v4_url,
            headers=headers,
            json=payload,
        )
        response.raise_for_status()
        result = response.json()

        # 合并多向量结果
        embeddings = []
        for item in result["data"]:
            embeddings.append(item["embeddings"])

        logger.info(
            f"Successfully processed {len(embeddings)} embeddings from Jina ｜ total_tokens usage: {result['usage']['total_tokens']},"
        )
        return embeddings

    except httpx.HTTPStatusError as e:
        error_detail = e.response.text if e.response else str(e)
        logger.error(
            f"Jina API request failed | Status: {e.response.status_code} | Error: {error_detail}"
        )
        raise Exception(f"Jina API request failed: {error_detail}")
    except json.JSONDecodeError as e:
        logger.error(f"Jina API response parsing failed: {e}")
        raise Exception(f"Jina API response parsing failed: {e}")
    except Exception as e:
        logger.error(f"Unexpected error in Jina embeddings: {str(e)}")
        raise


async def get_sparse_embeddings(texts: List[str]) -> List[Dict[int, float]]:
    """Get sparse embeddings from BGE-M3 model for hybrid search.

    Args:
        texts: List of text strings to embed

    Returns:
        List of sparse vectors as {token_id: weight} dicts.
        Returns empty list on failure (graceful degradation).
    """
    if not texts:
        return []
    try:
        client = await _get_sparse_client()
        response = await client.post(
            f"{settings.model_server_url}/embed_sparse",
            json={"texts": texts},
        )
        response.raise_for_status()
        payload = response.json()
        embeddings = payload.get("embeddings", [])
        if not isinstance(embeddings, list):
            logger.warning("Sparse embedding response missing embeddings list")
            return []
        return embeddings
    except (httpx.TimeoutException, httpx.HTTPError, ValueError) as exc:
        logger.warning(f"Sparse embedding request failed: {exc}")
        return []
    except Exception as exc:
        logger.warning(f"Unexpected sparse embedding failure: {exc}")
        return []
