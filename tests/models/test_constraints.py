from datetime import UTC, datetime

import pytest
from sqlalchemy import update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import LoginThrottle, Message, Product, Report, Transfer, User
from tests.conftest import UserFactory


async def _reject(session: AsyncSession, constraint: str) -> None:
    with pytest.raises(IntegrityError, match=constraint):
        await session.commit()
    await session.rollback()


@pytest.mark.anyio
async def test_user_balance_and_username_invariants(db_session: AsyncSession) -> None:
    db_session.add(
        User(
            username="alice",
            password_hash="$argon2id$v=19$m=65536,t=3,p=4$test$hash",
            balance=-1,
        ),
    )
    await _reject(db_session, "ck_user_balance_nonnegative")

    db_session.add_all(
        [
            User(username="Alice", password_hash="$argon2id$first"),
            User(username="alice", password_hash="$argon2id$second"),
        ],
    )
    await _reject(db_session, "uq_user_username_normalized")

    db_session.add(
        User(
            username="mallory",
            password_hash="plaintext",
        ),
    )
    await _reject(db_session, "ck_user_password_hash_argon2")

    db_session.add(
        User(
            username="mallory",
            password_hash="$argon2id$valid",
            report_count=-1,
        ),
    )
    await _reject(db_session, "ck_user_report_count_nonnegative")


@pytest.mark.anyio
async def test_product_price_and_report_count_invariants(
    db_session: AsyncSession,
    user_factory: UserFactory,
) -> None:
    seller = await user_factory.create()
    seller_id = seller.id
    await db_session.commit()
    db_session.add(
        Product(
            seller_id=seller_id,
            name="camera",
            description="used camera",
            point_price=0,
            photo_key="products/camera.webp",
        ),
    )
    await _reject(db_session, "ck_product_price_positive")

    db_session.add(
        Product(
            seller_id=seller_id,
            name="camera",
            description="used camera",
            point_price=100,
            photo_key="products/camera.webp",
            report_count=-1,
        ),
    )
    await _reject(db_session, "ck_product_report_count_nonnegative")

    db_session.add(
        Product(
            seller_id=seller_id,
            name="camera",
            description="used camera",
            point_price=100,
            photo_key="../outside.webp",
        ),
    )
    await _reject(db_session, "ck_product_photo_key_relative")


@pytest.mark.anyio
async def test_message_rejects_self_recipient(
    db_session: AsyncSession,
    user_factory: UserFactory,
) -> None:
    sender = await user_factory.create()
    db_session.add(
        Message(sender_id=sender.id, recipient_id=sender.id, content="hello"),
    )
    await _reject(db_session, "ck_message_recipient_differs_from_sender")


@pytest.mark.anyio
async def test_transfer_is_positive_and_immutable(
    db_session: AsyncSession,
    user_factory: UserFactory,
) -> None:
    sender = await user_factory.create()
    recipient = await user_factory.create("bob")
    sender_id = sender.id
    recipient_id = recipient.id
    await db_session.commit()
    db_session.add(
        Transfer(
            sender_id=sender_id,
            recipient_id=recipient_id,
            amount=0,
            memo="invalid",
        ),
    )
    await _reject(db_session, "ck_transfer_amount_positive")

    transfer = Transfer(
        sender_id=sender_id,
        recipient_id=recipient_id,
        amount=1,
        memo="valid",
    )
    db_session.add(transfer)
    await db_session.commit()
    transfer_id = transfer.id
    transfer.memo = "changed"
    with pytest.raises(TypeError, match="immutable"):
        await db_session.commit()
    await db_session.rollback()

    with pytest.raises(TypeError, match="immutable"):
        _ = await db_session.execute(
            update(Transfer)
            .where(Transfer.id == transfer_id)
            .values(memo="bulk changed"),
        )


@pytest.mark.anyio
async def test_report_requires_exactly_one_target_and_is_unique(
    db_session: AsyncSession,
    user_factory: UserFactory,
) -> None:
    reporter = await user_factory.create()
    target = await user_factory.create("bob")
    product = Product(
        seller_id=target.id,
        name="lamp",
        description="desk lamp",
        point_price=50,
        photo_key="products/lamp.webp",
    )
    db_session.add(product)
    await db_session.flush()
    reporter_id = reporter.id
    target_id = target.id
    product_id = product.id
    await db_session.commit()

    for user_id, selected_product_id in ((None, None), (target_id, product_id)):
        db_session.add(
            Report(
                reporter_id=reporter_id,
                user_id=user_id,
                product_id=selected_product_id,
                reason="valid report reason",
            ),
        )
        await _reject(db_session, "ck_report_exactly_one_target")

    db_session.add_all(
        [
            Report(
                reporter_id=reporter_id,
                user_id=target_id,
                reason="first valid report",
            ),
            Report(
                reporter_id=reporter_id,
                user_id=target_id,
                reason="duplicate report",
            ),
        ],
    )
    await _reject(db_session, "report.reporter_id, report.user_id")

    db_session.add_all(
        [
            Report(
                reporter_id=reporter_id,
                product_id=product_id,
                reason="first product report",
            ),
            Report(
                reporter_id=reporter_id,
                product_id=product_id,
                reason="duplicate product report",
            ),
        ],
    )
    await _reject(db_session, "report.reporter_id, report.product_id")


@pytest.mark.anyio
async def test_login_throttle_stores_only_hashed_key(
    db_session: AsyncSession,
) -> None:
    throttle = LoginThrottle(
        key_hash="a" * 64,
        failure_count=1,
        window_started_at=datetime.now(UTC),
    )
    db_session.add(throttle)
    await db_session.commit()

    assert len(LoginThrottle.__table__.columns) == 3
    for column_name in ("key_hash", "failure_count", "window_started_at"):
        assert column_name in LoginThrottle.__table__.columns
    for table in User.metadata.tables.values():
        assert "password" not in table.columns
        assert "token" not in table.columns

    db_session.add(
        LoginThrottle(
            key_hash="raw-username-and-address",
            failure_count=0,
            window_started_at=datetime.now(UTC),
        ),
    )
    await _reject(db_session, "ck_login_throttle_key_hash_sha256_length")

    db_session.add(
        LoginThrottle(
            key_hash="b" * 64,
            failure_count=-1,
            window_started_at=datetime.now(UTC),
        ),
    )
    await _reject(db_session, "ck_login_throttle_failure_count_nonnegative")
