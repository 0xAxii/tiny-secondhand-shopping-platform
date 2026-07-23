import pytest
from httpx2 import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Product, User
from tests.moderation.conftest import csrf, signup_login


@pytest.mark.anyio
async def test_separate_routes_enforce_csrf_and_rejections(
    moderation_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    # Given
    await signup_login(moderation_client, "reporter")
    reporter = await db_session.scalar(
        select(User).where(User.username == "reporter"),
    )
    assert reporter is not None
    target = User(username="target", password_hash="$argon2id$target")
    staff = User(
        username="staff_target",
        password_hash="$argon2id$staff",
        is_staff=True,
    )
    db_session.add_all([target, staff])
    await db_session.flush()
    own_product = Product(
        seller_id=reporter.id,
        name="own",
        description="own",
        point_price=1,
        photo_key="own-route.jpg",
    )
    db_session.add(own_product)
    await db_session.commit()

    # When
    user_token = await csrf(moderation_client, "/users/target/report")
    product_token = await csrf(
        moderation_client,
        f"/products/{own_product.id}/report",
    )
    short = await moderation_client.post(
        "/users/target/report",
        data={"csrf_token": user_token, "reason": "짧음"},
    )
    no_csrf = await moderation_client.post(
        "/users/target/report",
        data={"reason": "CSRF 없는 충분한 길이의 신고 사유입니다."},
    )
    self_report = await moderation_client.post(
        "/users/reporter/report",
        data={"csrf_token": user_token, "reason": "자기 자신을 신고하는 사유입니다."},
    )
    staff_report = await moderation_client.post(
        "/users/staff_target/report",
        data={"csrf_token": user_token, "reason": "운영진을 신고하려는 사유입니다."},
    )
    own_report = await moderation_client.post(
        f"/products/{own_product.id}/report",
        data={
            "csrf_token": product_token,
            "reason": "본인 상품을 신고하려는 사유입니다.",
        },
    )

    # Then
    assert short.status_code == 422
    assert no_csrf.status_code == 403
    assert self_report.status_code == 400
    assert staff_report.status_code == 400
    assert own_report.status_code == 400
