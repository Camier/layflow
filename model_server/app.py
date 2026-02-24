# pyright: reportMissingImports=false

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any

import torch
import uvicorn
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from colpali_engine.models.qwen2_5.colqwen2_5 import ColQwen2_5, ColQwen2_5_Processor


class EmbedTextRequest(BaseModel):
    queries: list[str] = Field(default_factory=list)


class EmbedTextResponse(BaseModel):
    embeddings: list[list[list[float]]]


class EmbedSparseRequest(BaseModel):
    texts: list[str] = Field(default_factory=list)


class EmbedSparseResponse(BaseModel):
    embeddings: list[dict[int, float]]


@dataclass
class RuntimeState:
    model: Any | None = None
    processor: Any | None = None
    model_path: str = ""
    device: str = "cpu"
    dtype: str = "float32"


state = RuntimeState()
app = FastAPI(title="Layflow GPU Embedding Server", version="1.0.0")


def _resolve_model_path() -> str:
    candidates = [
        os.getenv("COLBERT_MODEL_PATH", "").strip(),
        os.getenv("COLQWEN_MODEL_PATH", "").strip(),
        "model_weights/colqwen2.5-v0.2",
    ]
    for c in candidates:
        if c and os.path.isdir(c):
            return c
    raise RuntimeError(
        "Could not find model weights directory. Set COLBERT_MODEL_PATH to model_weights/colqwen2.5-v0.2"
    )


def _ensure_loaded() -> None:
    if state.model is not None and state.processor is not None:
        return

    model_path = _resolve_model_path()
    has_cuda = torch.cuda.is_available()
    device = "cuda:0" if has_cuda else "cpu"
    dtype = torch.float16 if has_cuda else torch.float32

    processor = ColQwen2_5_Processor.from_pretrained(model_path)
    model = ColQwen2_5.from_pretrained(model_path, dtype=dtype, device_map=device)
    model.eval()

    state.model = model
    state.processor = processor
    state.model_path = model_path
    state.device = device
    state.dtype = str(dtype).replace("torch.", "")


def _embed_queries(queries: list[str]) -> list[list[list[float]]]:
    if not queries:
        return []
    _ensure_loaded()
    assert state.processor is not None
    assert state.model is not None

    batch = state.processor.process_queries(queries)
    for k, v in list(batch.items()):
        if torch.is_tensor(v):
            batch[k] = v.to(state.device)

    with torch.inference_mode():
        outputs = state.model(**batch)

    out = outputs.detach().float().cpu()
    mask = batch.get("attention_mask")

    result: list[list[list[float]]] = []
    if torch.is_tensor(mask):
        mask_cpu = mask.detach().cpu()
        for i in range(out.shape[0]):
            seq_len = int(mask_cpu[i].sum().item())
            seq_len = max(seq_len, 1)
            result.append(out[i, :seq_len, :].tolist())
    else:
        for i in range(out.shape[0]):
            result.append(out[i].tolist())
    return result


@app.on_event("startup")
def _startup() -> None:
    if os.getenv("MODEL_SERVER_EAGER_LOAD", "1").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }:
        _ensure_loaded()


@app.get("/health")
def health() -> dict[str, Any]:
    loaded = state.model is not None and state.processor is not None
    return {
        "status": "ok",
        "loaded": loaded,
        "device": state.device,
        "dtype": state.dtype,
        "model_path": state.model_path,
    }


@app.post("/embed_text", response_model=EmbedTextResponse)
def embed_text(req: EmbedTextRequest) -> EmbedTextResponse:
    try:
        embeddings = _embed_queries(req.queries)
        return EmbedTextResponse(embeddings=embeddings)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/embed_sparse", response_model=EmbedSparseResponse)
def embed_sparse(req: EmbedSparseRequest) -> EmbedSparseResponse:
    return EmbedSparseResponse(embeddings=[{} for _ in req.texts])


def main() -> None:
    host = os.getenv("MODEL_SERVER_HOST", "127.0.0.1")
    port = int(os.getenv("MODEL_SERVER_PORT", "8005"))
    uvicorn.run("model_server.app:app", host=host, port=port, workers=1)


if __name__ == "__main__":
    main()
