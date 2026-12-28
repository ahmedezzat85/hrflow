"""What the request bodies of every module's browser API share."""
from pydantic import BaseModel, Field, field_validator


class Storable(BaseModel):
    """Refuses text the database cannot hold."""

    @field_validator("*")
    @classmethod
    def _storable(cls, value):
        if isinstance(value, str) and "\0" in value:
            raise ValueError("this character cannot be stored")
        return value


class SeenVersion(Storable):
    version: int = Field(ge=1, lt=2**31)  # as read
