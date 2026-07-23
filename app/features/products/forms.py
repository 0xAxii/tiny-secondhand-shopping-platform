"""Product multipart form parsing."""

from dataclasses import dataclass

from fastapi import Request
from pydantic import ValidationError
from starlette.datastructures import UploadFile

from app.features.products.schemas import ProductInput
from app.features.products.storage import InvalidImageError

PHOTO_REQUIRED = "photo required"


@dataclass(frozen=True, slots=True)
class ProductForm:
    """Parsed product fields and optional uploaded photo."""

    values: ProductInput
    photo: UploadFile | None


async def parse_product_form(request: Request) -> ProductForm:
    """Parse one multipart request without trusting upload metadata."""
    form = await request.form()
    photo_value = form.get("photo")
    photo = (
        photo_value
        if isinstance(photo_value, UploadFile) and photo_value.filename
        else None
    )
    return ProductForm(
        values=ProductInput.model_validate(
            {
                "name": form.get("name"),
                "description": form.get("description"),
                "point_price": form.get("point_price"),
            },
        ),
        photo=photo,
    )


def required_photo(photo: UploadFile | None) -> UploadFile:
    """Reject a missing required create photo."""
    if photo is None:
        raise InvalidImageError(PHOTO_REQUIRED)
    return photo


def form_error(error: ValidationError) -> str:
    """Return one stable user-facing validation message."""
    _ = error
    return "입력값을 다시 확인해 주세요."
