from typing import List, Optional

from pydantic import BaseModel, field_validator


class ModelConfigBase(BaseModel):
    model_name: str
    model_url: str = ""
    api_key: str = ""
    base_used: List[dict] = []
    system_prompt: str = ""
    temperature: float = 0.7
    max_length: int = 4096
    top_P: float = 0.9
    # Thesis-friendly defaults: allow the runtime (settings) to decide sensible
    # retrieval breadth, instead of accidentally capping recall to a tiny value.
    top_K: int = -1
    # -1 sentinel means "use environment default" (typically no filter for thesis).
    score_threshold: int = -1
    # VLM capability flag: True if model accepts image inputs.
    # Required for full visual RAG (page images sent to LLM).
    # Heuristic auto-detection is done frontend-side; this persists the user's choice.
    vision_capable: bool = False

    @field_validator("model_name")
    @classmethod
    def validate_model_name(cls, v: str) -> str:
        if not v or len(v.strip()) < 2:
            raise ValueError("model_name must be at least 2 characters")
        return v.strip()

    @field_validator("api_key")
    @classmethod
    def validate_api_key(cls, v: str) -> str:
        # Allow empty/short keys for local models (Ollama, vLLM, LM Studio).
        # The AsyncOpenAI client falls back to "unused" when api_key is empty.
        if not v:
            return ""
        return v.strip()

    @field_validator("temperature")
    @classmethod
    def validate_temperature(cls, v: float) -> float:
        # -1 is a sentinel value meaning "use provider default"
        if v == -1:
            return v
        if v < 0:
            return 0.0
        if v > 2:
            return 2.0
        return v

    @field_validator("max_length")
    @classmethod
    def validate_max_length(cls, v: int) -> int:
        # -1 is a sentinel value meaning "use provider default"
        if v == -1:
            return v
        # Align with ChatService normalizer: min 1024, max 1048576
        if v < 1024:
            return 1024
        if v > 1048576:
            return 1048576
        return v

    @field_validator("top_P")
    @classmethod
    def validate_top_p(cls, v: float) -> float:
        if v == -1:
            return v
        if v < 0:
            return 0.0
        if v > 1:
            return 1.0
        return v

    @field_validator("top_K")
    @classmethod
    def validate_top_k(cls, v: int) -> int:
        if v == -1:
            return v
        if v < 1:
            return 1
        # Align with ChatService normalizer: higher caps are required for thesis (diversification).
        if v > 120:
            return 120
        return v

    @field_validator("score_threshold")
    @classmethod
    def validate_score_threshold(cls, v: int) -> int:
        if v == -1:
            return v
        if v < 0:
            return 0
        # Align with ChatService normalizer: max 20
        if v > 20:
            return 20
        return v


class ModelCreate(ModelConfigBase):
    pass


class ModelUpdate(BaseModel):
    model_name: Optional[str] = None
    model_url: Optional[str] = None
    api_key: Optional[str] = None
    base_used: Optional[List[dict]] = None
    system_prompt: Optional[str] = None
    temperature: Optional[float] = None
    max_length: Optional[int] = None
    top_P: Optional[float] = None
    top_K: Optional[int] = None
    score_threshold: Optional[int] = None
    vision_capable: Optional[bool] = None

    @field_validator("model_name")
    @classmethod
    def validate_model_name(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return v
        if len(v.strip()) < 2:
            raise ValueError("model_name must be at least 2 characters")
        return v.strip()

    @field_validator("api_key")
    @classmethod
    def validate_api_key(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return v
        return v.strip()


class SelectedModelResponse(BaseModel):
    status: str
    select_model_config: Optional[dict] = None
    message: Optional[str] = None


class UpdateSelectedModelRequest(BaseModel):
    model_id: str
