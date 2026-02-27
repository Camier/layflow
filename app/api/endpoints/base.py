from collections.abc import Awaitable
from typing import List, TypeVar, cast
import asyncio
import os
import uuid
from datetime import datetime
from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException, UploadFile
from pydantic import BaseModel, Field
from bson.objectid import ObjectId
from app.db.redis import redis
from app.db.milvus import milvus_client
from app.models.knowledge_base import (
    KnowledgeBaseCreate,
    KnowledgeBaseRenameInput,
    KnowledgeBaseSummary,
)
from app.db.repositories.repository_manager import (
    RepositoryManager,
    get_repository_manager,
)
from app.core.config import settings
from app.common.task_queue import task_queue_manager
from app.core.logging import logger
from app.common.ids import to_milvus_collection_name

router = APIRouter()

_TValue = TypeVar("_TValue")


async def _await_if_needed(result: _TValue | Awaitable[_TValue]) -> _TValue:
    if isinstance(result, Awaitable):
        return await cast(Awaitable[_TValue], result)
    return result


# Use settings.default_username instead of hardcoded string
USERNAME = settings.default_username


async def save_file_to_filesystem(
    username: str, uploadfile: UploadFile
) -> tuple[str, str]:
    """Save uploaded file to local filesystem under EXTERNAL_DATA_ROOT/pdfs/.

    Returns:
        Tuple of (filename, file_path) where file_path is relative to EXTERNAL_DATA_ROOT.
    """
    if uploadfile.filename is None:
        raise ValueError("Upload file has no filename")

    # Generate unique filename
    ext = os.path.splitext(uploadfile.filename)[1]
    unique_name = (
        f"{username}_{os.path.splitext(uploadfile.filename)[0]}_{ObjectId()}{ext}"
    )

    # Determine target directory
    data_root = settings.external_data_root or ""
    if not data_root:
        raise RuntimeError(
            "EXTERNAL_DATA_ROOT is not configured and no default backend/data directory was discovered. "
            "Set EXTERNAL_DATA_ROOT to a directory containing pdfs/."
        )
    pdfs_dir = Path(data_root) / "pdfs"
    pdfs_dir.mkdir(parents=True, exist_ok=True)

    # Save file
    file_path = pdfs_dir / unique_name
    content = await uploadfile.read()
    with open(file_path, "wb") as f:
        f.write(content)

    # Return relative path for storage (consistent with Layra stack conventions)
    relative_path = f"pdfs/{unique_name}"
    return unique_name, relative_path


class KnowledgeBaseBulkDeleteRequestItem(BaseModel):
    knowledge_base_id: str = Field(..., description="Knowledge base id")


# 查询所有知识库
@router.get("/knowledge_bases", response_model=List[KnowledgeBaseSummary])
async def get_knowledge_bases(
    repo_manager: RepositoryManager = Depends(get_repository_manager),
):
    knowledge_bases = await repo_manager.knowledge_base.get_knowledge_bases_by_user(
        USERNAME
    )
    if not knowledge_bases:
        return []

    return [
        {
            "knowledge_base_id": kb["knowledge_base_id"],
            "knowledge_base_name": kb["knowledge_base_name"],
            "description": kb.get("description", ""),
            "created_at": kb["created_at"].isoformat(),
            "last_modify_at": kb["last_modify_at"].isoformat(),
            "file_number": len(kb.get("files", [])),
            "is_delete": kb.get("is_delete", False),
        }
        for kb in knowledge_bases
    ]


# 创建知识库
@router.post("/knowledge_bases", status_code=201)
async def create_knowledge_base(
    knowledge_base: KnowledgeBaseCreate,
    repo_manager: RepositoryManager = Depends(get_repository_manager),
):
    knowledge_base_id = f"{USERNAME}_{uuid.uuid4()}"
    result = await repo_manager.knowledge_base.create_knowledge_base(
        username=USERNAME,
        knowledge_base_name=knowledge_base.knowledge_base_name,
        knowledge_base_id=knowledge_base_id,
        is_delete=False,
    )
    return result


@router.post("/knowledge_bases/rename")
async def rename_knowledge_base(
    renameInput: KnowledgeBaseRenameInput,
    repo_manager: RepositoryManager = Depends(get_repository_manager),
):
    result = await repo_manager.knowledge_base.update_knowledge_base_name(
        renameInput.knowledge_base_id, renameInput.knowledge_base_new_name
    )
    if result["status"] == "failed":
        raise HTTPException(status_code=404, detail="Knowledge base not found")
    return result


# 删除知识库
@router.delete("/knowledge_bases/{kb_id}")
async def delete_knowledge_base(
    kb_id: str,
    repo_manager: RepositoryManager = Depends(get_repository_manager),
):
    result = await repo_manager.knowledge_base.delete_knowledge_base(kb_id)
    if result["status"] == "failed":
        raise HTTPException(status_code=404, detail=result.get("message"))

    # Drop associated Milvus collection
    collection_name = to_milvus_collection_name(kb_id)
    try:
        milvus_client.delete_collection(collection_name)
    except Exception as e:
        logger.warning(f"Failed to drop Milvus collection {collection_name}: {e}")

    return result


# 删除用户的所有临时知识库 (temp KBs created during chat file uploads)
@router.delete("/temp_knowledge_base/{username}")
async def delete_temp_knowledge_bases(
    username: str,
    repo_manager: RepositoryManager = Depends(get_repository_manager),
):
    """Delete all temporary knowledge bases for a user.

    Temp KBs are created during chat file uploads with IDs starting with 'temp_'.
    The frontend calls this on ChatBox/FlowEditor mount to clean up stale collections.
    """
    all_kbs = await repo_manager.knowledge_base.get_all_knowledge_bases_by_user(
        username
    )
    temp_kbs = [
        kb for kb in all_kbs if kb.get("knowledge_base_id", "").startswith("temp_")
    ]

    if not temp_kbs:
        return {"status": "success", "deleted_count": 0}

    deleted_count = 0
    errors = []
    for kb in temp_kbs:
        kb_id = kb["knowledge_base_id"]
        try:
            result = await repo_manager.knowledge_base.delete_knowledge_base(kb_id)

            collection_name = to_milvus_collection_name(kb_id)
            try:
                milvus_client.delete_collection(collection_name)
            except Exception as e:
                logger.warning(
                    f"Failed to drop Milvus collection {collection_name}: {e}"
                )

            if result.get("status") != "failed":
                deleted_count += 1
            else:
                errors.append({"kb_id": kb_id, "error": result.get("message")})
        except Exception as e:
            logger.error(f"Failed to delete temp KB {kb_id}: {e}")
            errors.append({"kb_id": kb_id, "error": str(e)})

    response = {"status": "success", "deleted_count": deleted_count}
    if errors:
        response["status"] = "partial_success"
        response["errors"] = errors
    return response


# 批量删除知识库
@router.post("/knowledge_bases/bulk-delete")
async def bulk_delete_knowledge_bases(
    items: List[KnowledgeBaseBulkDeleteRequestItem],
    repo_manager: RepositoryManager = Depends(get_repository_manager),
):
    results = []
    for item in items:
        result = await repo_manager.knowledge_base.delete_knowledge_base(
            item.knowledge_base_id
        )
        results.append(
            {
                "knowledge_base_id": item.knowledge_base_id,
                "status": result["status"],
                "message": result.get("message"),
            }
        )
    return {"results": results}


# 查询知识库详情
@router.get("/knowledge_bases/{kb_id}")
async def get_knowledge_base(
    kb_id: str,
    repo_manager: RepositoryManager = Depends(get_repository_manager),
):
    kb = await repo_manager.knowledge_base.get_knowledge_base_by_id(kb_id)
    if not kb:
        raise HTTPException(status_code=404, detail="Knowledge base not found")

    return {
        "knowledge_base_id": kb["knowledge_base_id"],
        "knowledge_base_name": kb["knowledge_base_name"],
        "description": kb.get("description", ""),
        "created_at": kb["created_at"].isoformat(),
        "last_modify_at": kb["last_modify_at"].isoformat(),
        "file_count": kb.get("file_count", 0),
        "files": kb.get("files", []),
    }


@router.post("/knowledge_bases/{kb_id}/files")
async def upload_file_to_kb(
    kb_id: str,
    files: List[UploadFile],
    repo_manager: RepositoryManager = Depends(get_repository_manager),
):
    knowledge_base = await repo_manager.knowledge_base.get_knowledge_base_by_id(kb_id)
    if not knowledge_base:
        raise HTTPException(status_code=404, detail="Knowledge base not found")

    task_id = USERNAME + "_" + str(uuid.uuid4())
    total_files = len(files)
    redis_connection = await redis.get_task_connection()
    await _await_if_needed(
        redis_connection.hset(
            f"task:{task_id}",
            mapping={
                "status": "processing",
                "total": total_files,
                "processed": 0,
                "message": "Initializing file processing...",
            },
        )
    )
    await redis_connection.expire(f"task:{task_id}", 3600)

    upload_tasks = [save_file_to_filesystem(USERNAME, file) for file in files]
    upload_results = await asyncio.gather(*upload_tasks, return_exceptions=True)

    file_meta_list = []
    return_files = []

    for file, upload_result in zip(files, upload_results):
        if isinstance(upload_result, BaseException):
            logger.error(f"Failed to upload {file.filename}: {upload_result}")
            raise upload_result

        file_filename, file_path = upload_result

        file_id = f"{USERNAME}_{uuid.uuid4()}"
        file_data = {
            "file_id": file_id,
            "filename": file.filename,
            "file_path": file_path,
            "uploaded_at": datetime.now().isoformat(),
        }

        await repo_manager.knowledge_base.knowledge_base_add_file(
            knowledge_base_id=kb_id,
            file_id=file_id,
            original_filename=str(file.filename or ""),
            minio_filename=file_filename,
            minio_url=file_path,
        )

        file_meta_list.append(
            {
                "file_id": file_id,
                "minio_filename": file_filename,
                "original_filename": file.filename,
                "minio_url": file_path,
            }
        )
        return_files.append(file_data)

    for meta in file_meta_list:
        logger.info(
            f"send {task_id} to task queue, file name {meta['original_filename']}, knowledge id {kb_id}."
        )
        await task_queue_manager.send_embedding_task(
            task_id=task_id,
            username=USERNAME,
            knowledge_db_id=kb_id,
            file_meta=meta,
        )

    return {"task_id": task_id, "files": return_files}


@router.get("/knowledge_bases/{kb_id}/files")
async def get_kb_files(
    kb_id: str,
    repo_manager: RepositoryManager = Depends(get_repository_manager),
):
    files = await repo_manager.knowledge_base.get_files_by_knowledge_base_id(kb_id)
    return {"files": files}


@router.delete("/knowledge_bases/{kb_id}/files/{file_id}")
async def delete_file_from_kb(
    kb_id: str,
    file_id: str,
    repo_manager: RepositoryManager = Depends(get_repository_manager),
):
    result = await repo_manager.knowledge_base.delete_file_from_knowledge_base(
        kb_id, file_id
    )
    if result["status"] == "failed":
        raise HTTPException(status_code=404, detail=result.get("message"))
    return result
