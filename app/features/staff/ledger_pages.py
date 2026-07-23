"""Read-only staff ledger and security inventory pages."""

from dataclasses import dataclass
from datetime import datetime
from typing import Annotated, Final

from fastapi import APIRouter, HTTPException, Query, Request, status
from fastapi.responses import HTMLResponse
from sqlalchemy import String, cast, or_, select

from app.auth.dependencies import SessionDependency
from app.features.accounts.forms import csrf_token
from app.models import LoginThrottle, StaffAudit, Transfer
from app.templates import templates
from app.types import TransferId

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


def _text(value: datetime | None) -> str:
    return "" if value is None else value.isoformat()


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


@router.get("/transfers", response_class=HTMLResponse)
async def transfers(
    request: Request,
    session: SessionDependency,
    q: Annotated[str, Query(max_length=100)] = "",
    page: Annotated[int, Query(ge=1)] = 1,
) -> HTMLResponse:
    """Search and paginate immutable transfers."""
    statement = select(Transfer).order_by(Transfer.id.desc())
    if q:
        statement = statement.where(
            or_(Transfer.memo.contains(q), cast(Transfer.id, String).contains(q)),
        )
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
                str(item.recipient_id),
                str(item.amount),
                item.memo,
            ),
            (_Action("상세", f"/staff/transfers/{item.id}", post=False),),
        )
        for item in items[:PAGE_SIZE]
    )
    return _render(
        request,
        _Page(
            "송금 원장",
            "transfers",
            ("ID", "보낸 사용자", "받은 사용자", "포인트", "메모"),
            rows,
            q,
            page,
            len(items) > PAGE_SIZE,
        ),
    )


@router.get("/transfers/{transfer_id}", response_class=HTMLResponse)
async def transfer_detail(
    request: Request,
    session: SessionDependency,
    transfer_id: int,
) -> HTMLResponse:
    """Show one immutable transfer without mutation controls."""
    item = await session.get(Transfer, TransferId(transfer_id))
    if item is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND)
    return templates.TemplateResponse(
        request,
        "staff/transfer.html",
        {"active_section": "transfers", "transfer": item},
    )


@router.get("/login-throttles", response_class=HTMLResponse)
async def login_throttles(
    request: Request,
    session: SessionDependency,
    q: Annotated[str, Query(max_length=100)] = "",
    page: Annotated[int, Query(ge=1)] = 1,
) -> HTMLResponse:
    """Search opaque throttles without rendering their hashes."""
    statement = select(LoginThrottle).order_by(LoginThrottle.window_started_at.desc())
    if q:
        statement = statement.where(
            cast(LoginThrottle.failure_count, String).contains(q),
        )
    items = (
        await session.scalars(
            statement.offset((page - 1) * PAGE_SIZE).limit(PAGE_SIZE + 1),
        )
    ).all()
    rows = tuple(
        _Row((str(item.failure_count), _text(item.window_started_at)))
        for item in items[:PAGE_SIZE]
    )
    return _render(
        request,
        _Page(
            "로그인 제한",
            "login-throttles",
            ("실패 횟수", "시작 시각"),
            rows,
            q,
            page,
            len(items) > PAGE_SIZE,
            _Action(
                "모든 제한 초기화",
                "/staff/login-throttles/reset",
                danger=True,
            ),
        ),
    )


@router.get("/audits", response_class=HTMLResponse)
async def audits(
    request: Request,
    session: SessionDependency,
    q: Annotated[str, Query(max_length=100)] = "",
    page: Annotated[int, Query(ge=1)] = 1,
) -> HTMLResponse:
    """Search and paginate staff audit history."""
    statement = select(StaffAudit).order_by(StaffAudit.id.desc())
    if q:
        statement = statement.where(
            or_(
                StaffAudit.action.contains(q),
                StaffAudit.target_type.contains(q),
                StaffAudit.reason.contains(q),
            ),
        )
    items = (
        await session.scalars(
            statement.offset((page - 1) * PAGE_SIZE).limit(PAGE_SIZE + 1),
        )
    ).all()
    rows = tuple(
        _Row(
            (
                str(item.actor_id),
                item.action,
                f"{item.target_type} {item.target_id}",
                item.reason,
                _text(item.created_at),
            ),
        )
        for item in items[:PAGE_SIZE]
    )
    return _render(
        request,
        _Page(
            "감사 기록",
            "audits",
            ("담당자", "조치", "대상", "사유", "시각"),
            rows,
            q,
            page,
            len(items) > PAGE_SIZE,
        ),
    )
