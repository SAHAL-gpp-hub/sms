"""add_user_auth_version

Revision ID: w5x6y7z8a9b0
Revises: 2f325efca3fe
Create Date: 2026-12-01 08:18:00.000000
"""

from typing import Sequence, Union

from alembic import context, op
import sqlalchemy as sa
from sqlalchemy import inspect


revision: str = "w5x6y7z8a9b0"
down_revision: Union[str, None] = "2f325efca3fe"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _column_exists(table: str, column: str) -> bool:
    if context.is_offline_mode():
        return False
    inspector = inspect(op.get_bind())
    if table not in inspector.get_table_names():
        return False
    return column in {c["name"] for c in inspector.get_columns(table)}


def upgrade() -> None:
    if not _column_exists("users", "auth_version"):
        op.add_column(
            "users",
            sa.Column("auth_version", sa.Integer(), nullable=False, server_default="1"),
        )


def downgrade() -> None:
    if _column_exists("users", "auth_version"):
        with op.batch_alter_table("users") as batch_op:
            batch_op.drop_column("auth_version")
