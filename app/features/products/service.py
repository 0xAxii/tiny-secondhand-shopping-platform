"""Product persistence with explicit filesystem compensation."""

import logging
from dataclasses import dataclass
from typing import Final, override

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.products.schemas import ProductInput
from app.features.products.storage import ProductStorage, StagedPhoto
from app.models import Product, User

LOGGER = logging.getLogger(__name__)
CREATE: Final = "create"
UPDATE: Final = "update"


@dataclass(frozen=True, slots=True)
class ProductCommitError(Exception):
    """A database commit failed and staged media was removed."""

    operation: str

    @override
    def __str__(self) -> str:
        """Describe the failed commit operation."""
        return f"product {self.operation} commit failed"


@dataclass(frozen=True, slots=True)
class ProductPromotionError(Exception):
    """A staged image could not be atomically promoted."""

    operation: str

    @override
    def __str__(self) -> str:
        """Describe the failed promotion operation."""
        return f"product {self.operation} promotion failed"


async def create_product(
    session: AsyncSession,
    seller: User,
    values: ProductInput,
    photo: StagedPhoto,
    storage: ProductStorage,
) -> Product:
    """Commit a row, promote its image, or remove both."""
    product = Product(
        seller=seller,
        name=values.name,
        description=values.description,
        point_price=values.point_price,
        photo_key=photo.final_key,
    )
    session.add(product)
    try:
        await session.commit()
    except SQLAlchemyError as error:
        await session.rollback()
        storage.cleanup(photo.stage_key, photo.final_key)
        raise ProductCommitError(CREATE) from error
    try:
        storage.promote(photo)
    except OSError as error:
        await session.delete(product)
        await session.commit()
        storage.cleanup(photo.stage_key, photo.final_key)
        raise ProductPromotionError(CREATE) from error
    return product


async def update_product(
    session: AsyncSession,
    product: Product,
    values: ProductInput,
    photo: StagedPhoto | None,
    storage: ProductStorage,
) -> Product:
    """Commit changes, preserving and restoring the old state on failure."""
    old = ProductInput(
        name=product.name,
        description=product.description,
        point_price=product.point_price,
    )
    old_key = product.photo_key
    product.name = values.name
    product.description = values.description
    product.point_price = values.point_price
    if photo is not None:
        product.photo_key = photo.final_key
    try:
        await session.commit()
    except SQLAlchemyError as error:
        await session.rollback()
        if photo is not None:
            storage.cleanup(photo.stage_key, photo.final_key)
        raise ProductCommitError(UPDATE) from error
    if photo is None:
        return product
    try:
        storage.promote(photo)
    except OSError as error:
        product.name = old.name
        product.description = old.description
        product.point_price = old.point_price
        product.photo_key = old_key
        await session.commit()
        storage.cleanup(photo.stage_key, photo.final_key)
        raise ProductPromotionError(UPDATE) from error
    try:
        storage.unlink(old_key)
    except OSError:
        LOGGER.warning(
            "product.file_orphaned",
            extra={"product_id": product.id, "photo_key": old_key},
        )
    return product


async def delete_product(
    session: AsyncSession,
    product: Product,
    storage: ProductStorage,
) -> None:
    """Commit row deletion before attempting media cleanup."""
    product_id = product.id
    photo_key = product.photo_key
    await session.delete(product)
    await session.commit()
    try:
        storage.unlink(photo_key)
    except OSError:
        LOGGER.warning(
            "product.file_orphaned",
            extra={"product_id": product_id, "photo_key": photo_key},
        )
