"""Read-only staff inventory pages."""

from dataclasses import dataclass
from typing import Annotated, Final

from fastapi import APIRouter, Query, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import select

from app.auth.dependencies import SessionDependency
from app.features.accounts.forms import csrf_token
from app.models import (
    Message,
    Product,
    Report,
    User,
)
from app.templates import templates

PAGE_SIZE: Final = 20
router = APIRouter()


@dataclass(frozen=True, slots=True)
class _Action:
    label: str
    path: str
    danger: bool = False
    post: bool = True


@dataclass(frozen=True, slots=True)
class _Row:
    cells: tuple[str, ...]
    actions: tuple[_Action, ...] = ()


@dataclass(frozen=True, slots=True)
class _Page:
    title: str
    section: str
    headers: tuple[str, ...]
    rows: tuple[_Row, ...]
    query: str
    number: int
    has_next: bool
    bulk_action: _Action | None = None


def _render(request: Request, page: _Page) -> HTMLResponse:
    return templates.TemplateResponse(
        request,
        "staff/list.html",
        {
            "page": page,
            "active_section": page.section,
            "csrf_token": csrf_token(request),
        },
    )


@router.get("/users", response_class=HTMLResponse)
async def users(
    request: Request,
    session: SessionDependency,
    q: Annotated[str, Query(max_length=100)] = "",
    page: Annotated[int, Query(ge=1)] = 1,
) -> HTMLResponse:
    """Search and paginate safe user fields."""
    statement = select(User).order_by(User.id)
    if q:
        statement = statement.where(User.username.contains(q))
    items = (
        await session.scalars(
            statement.offset((page - 1) * PAGE_SIZE).limit(PAGE_SIZE + 1),
        )
    ).all()
    rows = tuple(
        _Row(
            (
                str(item.id),
                item.username,
                "활성" if item.is_active else "비활성",
                "스태프" if item.is_staff else "일반",
            ),
            ()
            if item.is_staff
            else (
                _Action(
                    "비활성화" if item.is_active else "활성화",
                    f"/staff/users/{item.id}/"
                    + ("deactivate" if item.is_active else "activate"),
                    danger=item.is_active,
                ),
            ),
        )
        for item in items[:PAGE_SIZE]
    )
    return _render(
        request,
        _Page(
            "사용자 관리",
            "users",
            ("ID", "아이디", "상태", "역할"),
            rows,
            q,
            page,
            len(items) > PAGE_SIZE,
        ),
    )


@router.get("/products", response_class=HTMLResponse)
async def products(
    request: Request,
    session: SessionDependency,
    q: Annotated[str, Query(max_length=100)] = "",
    page: Annotated[int, Query(ge=1)] = 1,
) -> HTMLResponse:
    """Search and paginate products."""
    statement = select(Product).order_by(Product.id)
    if q:
        statement = statement.where(Product.name.contains(q))
    items = (
        await session.scalars(
            statement.offset((page - 1) * PAGE_SIZE).limit(PAGE_SIZE + 1),
        )
    ).all()
    rows = tuple(
        _Row(
            (
                str(item.id),
                item.name,
                str(item.seller_id),
                "차단" if item.is_blocked else "공개",
            ),
            (
                _Action(
                    "차단 해제" if item.is_blocked else "차단",
                    f"/staff/products/{item.id}/"
                    + ("unblock" if item.is_blocked else "block"),
                    danger=not item.is_blocked,
                ),
                _Action(
                    "삭제",
                    f"/staff/products/{item.id}/delete",
                    danger=True,
                ),
            ),
        )
        for item in items[:PAGE_SIZE]
    )
    return _render(
        request,
        _Page(
            "상품 관리",
            "products",
            ("ID", "상품명", "판매자 ID", "상태"),
            rows,
            q,
            page,
            len(items) > PAGE_SIZE,
        ),
    )


@router.get("/messages", response_class=HTMLResponse)
async def messages(
    request: Request,
    session: SessionDependency,
    q: Annotated[str, Query(max_length=100)] = "",
    page: Annotated[int, Query(ge=1)] = 1,
) -> HTMLResponse:
    """Search and paginate messages."""
    statement = select(Message).order_by(Message.id.desc())
    if q:
        statement = statement.where(Message.content.contains(q))
    items = (
        await session.scalars(
            statement.offset((page - 1) * PAGE_SIZE).limit(PAGE_SIZE + 1),
        )
    ).all()
    rows = tuple(
        _Row(
            (
                str(item.id),
                str(item.sender_id),
                "전체" if item.recipient_id is None else str(item.recipient_id),
                item.content,
            ),
            (
                _Action(
                    "삭제",
                    f"/staff/messages/{item.id}/delete",
                    danger=True,
                ),
            ),
        )
        for item in items[:PAGE_SIZE]
    )
    return _render(
        request,
        _Page(
            "메시지 관리",
            "messages",
            ("ID", "발신자", "수신자", "내용"),
            rows,
            q,
            page,
            len(items) > PAGE_SIZE,
        ),
    )


@router.get("/reports", response_class=HTMLResponse)
async def reports(
    request: Request,
    session: SessionDependency,
    q: Annotated[str, Query(max_length=100)] = "",
    page: Annotated[int, Query(ge=1)] = 1,
) -> HTMLResponse:
    """Search and paginate reports."""
    statement = select(Report).order_by(Report.id.desc())
    if q:
        statement = statement.where(Report.reason.contains(q))
    items = (
        await session.scalars(
            statement.offset((page - 1) * PAGE_SIZE).limit(PAGE_SIZE + 1),
        )
    ).all()
    rows = tuple(
        _Row(
            (
                str(item.id),
                str(item.reporter_id),
                f"사용자 {item.user_id}"
                if item.user_id is not None
                else f"상품 {item.product_id}",
                item.reason,
            ),
            (
                _Action(
                    "삭제",
                    f"/staff/reports/{item.id}/delete",
                    danger=True,
                ),
            ),
        )
        for item in items[:PAGE_SIZE]
    )
    return _render(
        request,
        _Page(
            "신고 관리",
            "reports",
            ("ID", "신고자", "대상", "사유"),
            rows,
            q,
            page,
            len(items) > PAGE_SIZE,
        ),
    )
