from pydantic import BaseModel, ValidationError
from typing import Dict, Any, Type, TypeVar
from fastapi import HTTPException


TModel = TypeVar("TModel", bound=BaseModel)


# 用于校验和解析请求体
def validate_json(schema: Type[TModel], data: Dict[str, Any]) -> TModel:
    try:
        return schema.model_validate(data)
    except ValidationError as e:
        raise HTTPException(status_code=422, detail=e.errors())
