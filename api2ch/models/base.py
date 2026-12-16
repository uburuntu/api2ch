from typing import Annotated, TypeVar

from pydantic import BaseModel, BeforeValidator, ConfigDict

T = TypeVar("T")

# The API sometimes serializes empty slices as null. Reject other wrong shapes.
Items = Annotated[list[T], BeforeValidator(lambda v: [] if v is None else v)]
Text = Annotated[str, BeforeValidator(lambda v: "" if v is None else v)]


class Base(BaseModel):
    """Unknown wire fields survive validation and model_dump()."""

    model_config = ConfigDict(extra="allow")
