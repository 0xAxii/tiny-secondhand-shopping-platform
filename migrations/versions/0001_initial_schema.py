"""Create the six initial marketplace tables."""

from collections.abc import Sequence
from typing import Final

import sqlalchemy as sa
from alembic import op

revision: str = "0001_initial_schema"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None
SHA256_HEX_LENGTH: Final = 64


def upgrade() -> None:
    """Create constrained marketplace persistence."""
    _ = op.create_table(
        "user",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("username", sa.String(length=50), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("bio", sa.Text(), server_default="", nullable=False),
        sa.Column("balance", sa.Integer(), server_default="10000", nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("is_staff", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("session_version", sa.Integer(), server_default="0", nullable=False),
        sa.Column("report_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("moderation_enforced_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint(
            sa.column("balance", sa.Integer()) >= 0,
            name="ck_user_balance_nonnegative",
        ),
        sa.CheckConstraint(
            sa.column("report_count", sa.Integer()) >= 0,
            name="ck_user_report_count_nonnegative",
        ),
        sa.CheckConstraint(
            sa.column("session_version", sa.Integer()) >= 0,
            name="ck_user_session_version_nonnegative",
        ),
        sa.CheckConstraint(
            sa.column("password_hash").like("$argon2%"),
            name="ck_user_password_hash_argon2",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_user"),
        sa.UniqueConstraint("username", name="uq_user_username"),
    )
    op.create_index(
        "uq_user_username_normalized",
        "user",
        [sa.func.lower(sa.column("username"))],
        unique=True,
    )
    _ = op.create_table(
        "login_throttle",
        sa.Column("key_hash", sa.String(length=64), nullable=False),
        sa.Column("failure_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("window_started_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            sa.column("failure_count", sa.Integer()) >= 0,
            name="ck_login_throttle_failure_count_nonnegative",
        ),
        sa.CheckConstraint(
            sa.func.length(sa.column("key_hash")) == SHA256_HEX_LENGTH,
            name="ck_login_throttle_key_hash_sha256_length",
        ),
        sa.PrimaryKeyConstraint("key_hash", name="pk_login_throttle"),
    )
    _ = op.create_table(
        "product",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("seller_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("point_price", sa.Integer(), nullable=False),
        sa.Column("photo_key", sa.String(length=255), nullable=False),
        sa.Column(
            "is_blocked",
            sa.Boolean(),
            server_default=sa.false(),
            nullable=False,
        ),
        sa.Column("report_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("moderation_enforced_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint(
            sa.column("point_price", sa.Integer()) > 0,
            name="ck_product_price_positive",
        ),
        sa.CheckConstraint(
            sa.column("report_count", sa.Integer()) >= 0,
            name="ck_product_report_count_nonnegative",
        ),
        sa.CheckConstraint(
            (sa.column("photo_key") != "")
            & ~sa.column("photo_key").like("/%")
            & ~sa.column("photo_key").like("%..%"),
            name="ck_product_photo_key_relative",
        ),
        sa.ForeignKeyConstraint(
            ["seller_id"],
            ["user.id"],
            name="fk_product_seller_id_user",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_product"),
    )
    op.create_index("ix_product_seller_id", "product", ["seller_id"])
    _ = op.create_table(
        "message",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("sender_id", sa.Integer(), nullable=False),
        sa.Column("recipient_id", sa.Integer()),
        sa.Column("content", sa.String(length=500), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            sa.column("recipient_id").is_(None)
            | (sa.column("recipient_id") != sa.column("sender_id")),
            name="ck_message_recipient_differs_from_sender",
        ),
        sa.ForeignKeyConstraint(
            ["recipient_id"],
            ["user.id"],
            name="fk_message_recipient_id_user",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["sender_id"],
            ["user.id"],
            name="fk_message_sender_id_user",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_message"),
    )
    op.create_index("ix_message_recipient_id", "message", ["recipient_id"])
    op.create_index("ix_message_sender_id", "message", ["sender_id"])
    _ = op.create_table(
        "report",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("reporter_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer()),
        sa.Column("product_id", sa.Integer()),
        sa.Column("reason", sa.String(length=500), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            sa.column("user_id").is_not(None) != sa.column("product_id").is_not(None),
            name="ck_report_exactly_one_target",
        ),
        sa.ForeignKeyConstraint(
            ["product_id"],
            ["product.id"],
            name="fk_report_product_id_product",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["reporter_id"],
            ["user.id"],
            name="fk_report_reporter_id_user",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["user.id"],
            name="fk_report_user_id_user",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_report"),
    )
    op.create_index("ix_report_reporter_id", "report", ["reporter_id"])
    op.create_index(
        "uq_report_reporter_product",
        "report",
        ["reporter_id", "product_id"],
        unique=True,
        sqlite_where=sa.column("product_id").is_not(None),
        postgresql_where=sa.column("product_id").is_not(None),
    )
    op.create_index(
        "uq_report_reporter_user",
        "report",
        ["reporter_id", "user_id"],
        unique=True,
        sqlite_where=sa.column("user_id").is_not(None),
        postgresql_where=sa.column("user_id").is_not(None),
    )
    _ = op.create_table(
        "transfer",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("sender_id", sa.Integer(), nullable=False),
        sa.Column("recipient_id", sa.Integer(), nullable=False),
        sa.Column("amount", sa.Integer(), nullable=False),
        sa.Column("memo", sa.String(length=200), server_default="", nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            sa.column("amount", sa.Integer()) > 0,
            name="ck_transfer_amount_positive",
        ),
        sa.CheckConstraint(
            sa.column("sender_id") != sa.column("recipient_id"),
            name="ck_transfer_participants_differ",
        ),
        sa.ForeignKeyConstraint(
            ["recipient_id"],
            ["user.id"],
            name="fk_transfer_recipient_id_user",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["sender_id"],
            ["user.id"],
            name="fk_transfer_sender_id_user",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_transfer"),
    )
    op.create_index("ix_transfer_recipient_id", "transfer", ["recipient_id"])
    op.create_index("ix_transfer_sender_id", "transfer", ["sender_id"])


def downgrade() -> None:
    """Drop all initial tables in dependency order."""
    op.drop_table("transfer")
    op.drop_table("report")
    op.drop_table("message")
    op.drop_table("product")
    op.drop_table("login_throttle")
    op.drop_table("user")
