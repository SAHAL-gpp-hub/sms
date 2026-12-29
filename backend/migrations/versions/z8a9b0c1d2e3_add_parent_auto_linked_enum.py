"""add parent_auto_linked to auditoperationenum

Revision ID: z8a9b0c1d2e3
Revises: y7z8a9b0c1d2
Create Date: 2026-12-29 13:52:00.000000
"""

from typing import Sequence, Union

from alembic import op
from sqlalchemy import text


revision: str = "z8a9b0c1d2e3"
down_revision: Union[str, None] = "y7z8a9b0c1d2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        with op.get_context().autocommit_block():
            op.execute(text("ALTER TYPE auditoperationenum ADD VALUE IF NOT EXISTS 'parent_auto_linked'"))


def downgrade() -> None:
    # PostgreSQL does not support removing individual enum values safely.
    pass
