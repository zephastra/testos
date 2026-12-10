from pydantic import BaseModel, ConfigDict, Field


class VersionRef(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    id: str = Field(min_length=1, max_length=128, pattern=r"^[a-zA-Z0-9_-]+$")
    version: int = Field(ge=1)
