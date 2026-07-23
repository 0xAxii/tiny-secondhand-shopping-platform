"""Validated product form and catalog boundaries."""

from typing import Annotated, ClassVar

from pydantic import BaseModel, ConfigDict, Field


class ProductInput(BaseModel):
    """Normalized values accepted for a product mutation."""

    model_config: ClassVar[ConfigDict] = ConfigDict(str_strip_whitespace=True)

    name: Annotated[str, Field(min_length=1, max_length=100)]
    description: Annotated[str, Field(min_length=1, max_length=2_000)]
    point_price: Annotated[int, Field(strict=False, gt=0, le=2_147_483_647)]


class CatalogQuery(BaseModel):
    """Bounded public catalog controls."""

    model_config: ClassVar[ConfigDict] = ConfigDict(str_strip_whitespace=True)

    q: Annotated[str, Field(max_length=100)] = ""
    page: Annotated[int, Field(ge=1)] = 1
