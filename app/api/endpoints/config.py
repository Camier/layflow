import uuid
from typing import Any, Optional

import httpx
from fastapi import APIRouter, Depends, HTTPException  # type: ignore[reportMissingImports]
from app.models.model_config import (
    ModelCreate,
    ModelUpdate,
    SelectedModelResponse,
    UpdateSelectedModelRequest,
)
from app.core.config import settings
from app.core.logging import logger
from app.db.repositories.repository_manager import (
    RepositoryManager,
    get_repository_manager,
)

router = APIRouter()


async def _fetch_openai_compat_model_ids(
    model_url: str,
    api_key: Optional[str],
) -> Optional[set[str]]:
    """Best-effort fetch of provider /models for OpenAI-compatible base URLs.

    Returns:
        set[str]: model ids if request succeeds and response matches OpenAI schema.
        None: if endpoint not reachable / unsupported / unauthorized.
    """

    url = str(model_url or "").strip()
    if not url.startswith("http"):
        return None

    # Only validate cliproxyapi entries for now (avoid surprising filtering for other providers).
    if "cliproxy" not in url.lower():
        return None

    models_url = url.rstrip("/") + "/models"
    headers: dict[str, str] = {}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.get(models_url, headers=headers)
            resp.raise_for_status()
            payload: Any = resp.json()
    except Exception:
        logger.debug(f"Failed to fetch model list from {models_url}", exc_info=True)
        return None

    data = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(data, list):
        return None

    ids: set[str] = set()
    for item in data:
        if isinstance(item, dict):
            model_id = item.get("id")
            if isinstance(model_id, str) and model_id:
                ids.add(model_id)
    return ids or None


@router.post("/", status_code=201)
async def add_model_config(
    model_data: ModelCreate,
    repo_manager: RepositoryManager = Depends(get_repository_manager),
):
    username = settings.default_username
    model_id = username + "_" + str(uuid.uuid4())
    result = await repo_manager.model_config.add_model_config(
        username=username, model_id=model_id, **model_data.model_dump()
    )

    if result["status"] == "error":
        if "already exists" in result["message"]:
            raise HTTPException(status_code=409, detail=result["message"])
        elif "User not found" in result["message"]:
            raise HTTPException(status_code=404, detail=result["message"])
        else:
            raise HTTPException(status_code=400, detail=result["message"])

    return {"message": "Model added successfully", "model_id": result["model_id"]}


@router.delete("/{model_id}")
async def delete_model_config(
    model_id: str,
    repo_manager: RepositoryManager = Depends(get_repository_manager),
):
    username = settings.default_username
    result = await repo_manager.model_config.delete_model_config(username, model_id)

    if result["status"] == "error":
        if "User not found" in result["message"]:
            raise HTTPException(status_code=404, detail=result["message"])
        elif "Model ID not found" in result["message"]:
            raise HTTPException(status_code=404, detail=result["message"])

    return {"message": "Model deleted successfully"}


@router.patch("/{model_id}")
async def update_model_config(
    model_id: str,
    update_data: ModelUpdate,
    repo_manager: RepositoryManager = Depends(get_repository_manager),
):
    username = settings.default_username
    result = await repo_manager.model_config.update_model_config(
        username=username,
        model_id=model_id,
        **update_data.model_dump(exclude_unset=True),
    )
    await repo_manager.model_config.update_selected_model(
        username=username, model_id=model_id
    )
    if result["status"] == "error":
        if "User not found" in result["message"]:
            raise HTTPException(status_code=404, detail=result["message"])
        else:
            raise HTTPException(status_code=400, detail=result["message"])

    return {"message": "Model updated successfully"}


@router.get("/selected", response_model=SelectedModelResponse)
async def get_selected_model(
    repo_manager: RepositoryManager = Depends(get_repository_manager),
):
    username = settings.default_username
    result = await repo_manager.model_config.get_selected_model_config(username)

    if result["status"] == "error":
        if "User not found" in result["message"]:
            raise HTTPException(status_code=404, detail=result["message"])
        elif "No selected model" in result["message"]:
            return {"status": "error", "message": result["message"]}

    return result


@router.get("/all", response_model=dict)
async def get_all_models(
    repo_manager: RepositoryManager = Depends(get_repository_manager),
):
    username = settings.default_username
    result = await repo_manager.model_config.get_all_models_config(username)

    if result["status"] == "error":
        raise HTTPException(status_code=404, detail=result["message"])

    # Best-effort: filter out broken / deprecated cliproxyapi entries.
    # This prevents configs that cannot be served by cliproxyapi (e.g. codex-5.3)
    # and system-level deprecated aliases from lingering in the UI.
    models = result.get("models")
    if isinstance(models, list) and models:
        deprecated_system_model_names = {
            # Deprecated in our UI defaults; remove from the system list.
            "claude-opus-4-5-thinking",
        }

        models = [
            m
            for m in models
            if not (
                isinstance(m, dict)
                and isinstance(m.get("model_id"), str)
                and m["model_id"].startswith("system_")
                and isinstance(m.get("model_name"), str)
                and m["model_name"] in deprecated_system_model_names
            )
        ]
        result["models"] = models

        available_ids: Optional[set[str]] = None
        for m in models:
            if not isinstance(m, dict):
                continue
            model_url = m.get("model_url")
            api_key = m.get("api_key")
            if isinstance(model_url, str):
                available_ids = await _fetch_openai_compat_model_ids(
                    model_url=model_url,
                    api_key=api_key if isinstance(api_key, str) else None,
                )
                if available_ids is not None:
                    break

        if available_ids is not None:
            filtered_models = [
                m
                for m in models
                if isinstance(m, dict)
                and isinstance(m.get("model_name"), str)
                and m["model_name"] in available_ids
            ]
            if filtered_models and len(filtered_models) != len(models):
                result["models"] = filtered_models

                filtered_ids = {
                    str(m.get("model_id"))
                    for m in filtered_models
                    if m.get("model_id") is not None
                }
                selected_model = str(result.get("selected_model") or "")
                if selected_model and selected_model not in filtered_ids:
                    new_selected = str(filtered_models[0].get("model_id") or "")
                    if new_selected:
                        await repo_manager.model_config.update_selected_model(
                            username=username, model_id=new_selected
                        )
                        result["selected_model"] = new_selected

    return result


@router.put("/select-model", status_code=200)
async def update_selected_model(
    request: UpdateSelectedModelRequest,
    repo_manager: RepositoryManager = Depends(get_repository_manager),
):
    username = settings.default_username
    result = await repo_manager.model_config.update_selected_model(
        username=username, model_id=request.model_id
    )

    if result["status"] == "error":
        if "User not found" in result["message"]:
            raise HTTPException(status_code=404, detail=result["message"])
        elif "not found" in result["message"]:
            raise HTTPException(status_code=400, detail=result["message"])

    return {
        "message": "Selected model updated successfully",
        "selected_model": result["selected_model"],
    }
