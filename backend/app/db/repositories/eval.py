from typing import Dict, Any, List, Optional
from datetime import datetime
from pydantic import BaseModel, Field
from app.common.timezone import beijing_time_now
from .base import BaseRepository


class EvalQuery(BaseModel):
    query_text: str
    relevant_docs: List[Dict[str, Any]]


class EvalDataset(BaseModel):
    id: str
    name: str
    kb_id: str
    queries: List[EvalQuery]
    created_at: datetime = Field(default_factory=beijing_time_now)


class EvalRun(BaseModel):
    id: str
    dataset_id: str
    config: Dict[str, Any]
    results: List[Dict[str, Any]]
    metrics: Dict[str, Any]
    created_at: datetime = Field(default_factory=beijing_time_now)


class EvalRepository(BaseRepository):
    def __init__(self, db):
        super().__init__(db)
        self.datasets_collection = self.db.eval_datasets
        self.runs_collection = self.db.eval_runs

    async def create_dataset(self, dataset_data: Dict[str, Any]) -> str:
        if "created_at" not in dataset_data:
            dataset_data["created_at"] = beijing_time_now()

        # Ensure 'id' is mapped to '_id' for MongoDB
        if "id" in dataset_data and "_id" not in dataset_data:
            dataset_data["_id"] = dataset_data.pop("id")

        result = await self.datasets_collection.insert_one(dataset_data)
        return str(result.inserted_id)

    async def get_dataset(self, dataset_id: str) -> Optional[Dict[str, Any]]:
        return await self.datasets_collection.find_one({"_id": dataset_id})

    async def create_run(self, run_data: Dict[str, Any]) -> str:
        if "created_at" not in run_data:
            run_data["created_at"] = beijing_time_now()

        # Ensure 'id' is mapped to '_id' for MongoDB
        if "id" in run_data and "_id" not in run_data:
            run_data["_id"] = run_data.pop("id")

        result = await self.runs_collection.insert_one(run_data)
        return str(result.inserted_id)

    async def get_run(self, run_id: str) -> Optional[Dict[str, Any]]:
        return await self.runs_collection.find_one({"_id": run_id})

    async def list_runs(self, dataset_id: str) -> List[Dict[str, Any]]:
        """List all evaluation runs for a dataset, newest first."""
        cursor = self.runs_collection.find({"dataset_id": dataset_id}).sort(
            "created_at", -1
        )
        runs: List[Dict[str, Any]] = []
        async for run_dict in cursor:
            runs.append(run_dict)
        return runs

    async def list_datasets(self, kb_id: str) -> List[Dict[str, Any]]:
        """List all evaluation datasets for a knowledge base, newest first."""
        cursor = self.datasets_collection.find({"kb_id": kb_id}).sort("created_at", -1)
        datasets: List[Dict[str, Any]] = []
        async for dataset_dict in cursor:
            datasets.append(dataset_dict)
        return datasets

    async def find_dataset_by_name(
        self, kb_id: str, name: str
    ) -> Optional[Dict[str, Any]]:
        """Find a dataset by KB ID and name (uniqueness check)."""
        return await self.datasets_collection.find_one({"kb_id": kb_id, "name": name})
