"""Public catalog and owner-managed product routes."""

from typing import Annotated, Final

from anyio.to_thread import run_sync as run_sync_in_worker_thread
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import joinedload

from app.auth.dependencies import SessionDependency, active_user
from app.features.accounts.forms import csrf_token
from app.features.products.forms import form_error, parse_product_form, required_photo
from app.features.products.schemas import CatalogQuery
from app.features.products.service import (
    ProductCommitError,
    ProductPromotionError,
    create_product,
    delete_product,
    update_product,
)
from app.features.products.storage import InvalidImageError, ProductStorage
from app.models import Product, User
from app.security.csrf import verify_csrf
from app.settings import Settings
from app.templates import templates
from app.types import ProductId

PAGE_SIZE: Final = 20
router = APIRouter()
ActiveUserDependency = Annotated[User, Depends(active_user)]


def storage() -> ProductStorage:
    """Build storage from the current validated environment."""
    return ProductStorage(Settings().media_directory)


async def visible_product(
    session: SessionDependency,
    product_id: int,
) -> Product:
    """Load one unblocked product with its seller eager-loaded."""
    product = await session.scalar(
        select(Product)
        .options(joinedload(Product.seller))
        .where(Product.id == ProductId(product_id), Product.is_blocked.is_(False)),
    )
    if product is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND)
    return product


async def owned_product(
    session: SessionDependency,
    product_id: int,
    user: User,
) -> Product:
    """Load one owner-visible product without leaking ID existence."""
    product = await session.scalar(
        select(Product)
        .options(joinedload(Product.seller))
        .where(
            Product.id == ProductId(product_id),
            Product.seller_id == user.id,
            Product.is_blocked.is_(False),
        ),
    )
    if product is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND)
    return product


@router.get("/", response_class=HTMLResponse)
@router.get("/products/", response_class=HTMLResponse)
async def catalog(
    request: Request,
    session: SessionDependency,
    q: Annotated[str, Query(max_length=100)] = "",
    page: Annotated[int, Query(ge=1)] = 1,
) -> HTMLResponse:
    """Render twenty public name-only links."""
    query = CatalogQuery(q=q, page=page)
    statement = select(Product).where(Product.is_blocked.is_(False))
    if query.q:
        statement = statement.where(
            func.lower(Product.name).contains(query.q.lower(), autoescape=True),
        )
    products = list(
        (
            await session.scalars(
                statement.order_by(Product.id.desc())
                .offset((query.page - 1) * PAGE_SIZE)
                .limit(PAGE_SIZE + 1),
            )
        ).all(),
    )
    return templates.TemplateResponse(
        request,
        "products/catalog.html",
        {
            "products": products[:PAGE_SIZE],
            "q": query.q,
            "page": query.page,
            "has_next": len(products) > PAGE_SIZE,
        },
    )


@router.get("/products/new", response_class=HTMLResponse)
async def new_page(request: Request, _user: ActiveUserDependency) -> HTMLResponse:
    """Render the required-photo create form."""
    return templates.TemplateResponse(
        request,
        "products/form.html",
        {"csrf_token": csrf_token(request), "product": None, "error": None},
    )


@router.post(
    "/products/new",
    dependencies=[Depends(verify_csrf)],
    response_class=HTMLResponse,
)
async def create(
    request: Request,
    user: ActiveUserDependency,
    session: SessionDependency,
) -> Response:
    """Validate, stage, commit, and promote a seller-owned product."""
    store = storage()
    try:
        form = await parse_product_form(request)
        staged = await store.stage(required_photo(form.photo))
        product = await create_product(session, user, form.values, staged, store)
    except (ValidationError, InvalidImageError) as error:
        return templates.TemplateResponse(
            request,
            "products/form.html",
            {
                "csrf_token": csrf_token(request),
                "product": None,
                "error": form_error(error)
                if isinstance(error, ValidationError)
                else "올바른 사진을 선택해 주세요.",
            },
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )
    except (ProductCommitError, ProductPromotionError) as error:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE) from error
    return RedirectResponse(f"/products/{product.id}", status.HTTP_303_SEE_OTHER)


@router.get("/products/mine", response_class=HTMLResponse)
async def mine(
    request: Request,
    user: ActiveUserDependency,
    session: SessionDependency,
) -> HTMLResponse:
    """Render only the current seller's unblocked product names."""
    products = list(
        (
            await session.scalars(
                select(Product)
                .where(
                    Product.seller_id == user.id,
                    Product.is_blocked.is_(False),
                )
                .order_by(Product.id.desc()),
            )
        ).all(),
    )
    return templates.TemplateResponse(
        request,
        "products/mine.html",
        {"products": products, "csrf_token": csrf_token(request)},
    )


@router.get("/products/{product_id}", response_class=HTMLResponse)
async def detail(
    request: Request,
    product_id: int,
    session: SessionDependency,
) -> HTMLResponse:
    """Render public product details."""
    product = await visible_product(session, product_id)
    store = storage()
    dimensions = await run_sync_in_worker_thread(store.dimensions, product.photo_key)
    return templates.TemplateResponse(
        request,
        "products/detail.html",
        {"product": product, "photo_dimensions": dimensions},
    )


@router.get("/products/{product_id}/edit", response_class=HTMLResponse)
async def edit_page(
    request: Request,
    product_id: int,
    user: ActiveUserDependency,
    session: SessionDependency,
) -> HTMLResponse:
    """Render the owner-only editor."""
    product = await owned_product(session, product_id, user)
    return templates.TemplateResponse(
        request,
        "products/form.html",
        {"csrf_token": csrf_token(request), "product": product, "error": None},
    )


@router.post(
    "/products/{product_id}/edit",
    dependencies=[Depends(verify_csrf)],
    response_class=HTMLResponse,
)
async def edit(
    request: Request,
    product_id: int,
    user: ActiveUserDependency,
    session: SessionDependency,
) -> Response:
    """Commit owner changes with optional-photo compensation."""
    product = await owned_product(session, product_id, user)
    store = storage()
    try:
        form = await parse_product_form(request)
        staged = await store.stage(form.photo) if form.photo is not None else None
        product = await update_product(session, product, form.values, staged, store)
    except (ValidationError, InvalidImageError):
        return templates.TemplateResponse(
            request,
            "products/form.html",
            {
                "csrf_token": csrf_token(request),
                "product": product,
                "error": "입력값과 사진을 다시 확인해 주세요.",
            },
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )
    except (ProductCommitError, ProductPromotionError) as error:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE) from error
    return RedirectResponse(f"/products/{product.id}", status.HTTP_303_SEE_OTHER)


@router.post(
    "/products/{product_id}/delete",
    dependencies=[Depends(verify_csrf)],
)
async def remove(
    product_id: int,
    user: ActiveUserDependency,
    session: SessionDependency,
) -> RedirectResponse:
    """Delete an owner row before unlinking its file."""
    product = await owned_product(session, product_id, user)
    await delete_product(session, product, storage())
    return RedirectResponse("/products/mine", status.HTTP_303_SEE_OTHER)


@router.get("/product-images/{product_id}")
async def image(
    product_id: int,
    session: SessionDependency,
) -> FileResponse:
    """Resolve a private image only after a visible database lookup."""
    product = await visible_product(session, product_id)
    store = storage()
    path = store.path(product.photo_key)
    if not path.is_file():
        raise HTTPException(status.HTTP_404_NOT_FOUND)
    return FileResponse(
        path,
        media_type=store.media_type(product.photo_key),
    )
