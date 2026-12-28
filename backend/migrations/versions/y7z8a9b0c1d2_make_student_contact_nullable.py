"""make students.contact nullable

Revision ID: y7z8a9b0c1d2
Revises: x6y7z8a9b0c1
Create Date: 2026-12-28 13:18:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "y7z8a9b0c1d2"
down_revision: Union[str, None] = "x6y7z8a9b0c1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        with op.batch_alter_table("students") as batch_op:
            batch_op.alter_column("contact", existing_type=sa.String(length=20), nullable=True)
    else:
        op.alter_column("students", "contact", existing_type=sa.String(length=20), nullable=True)


def downgrade() -> None:
    bind = op.get_bind()
    op.execute(sa.text("UPDATE students SET contact = '' WHERE contact IS NULL"))
    if bind.dialect.name == "sqlite":
        with op.batch_alter_table("students") as batch_op:
            batch_op.alter_column("contact", existing_type=sa.String(length=20), nullable=False)
    else:
        op.alter_column("students", "contact", existing_type=sa.String(length=20), nullable=False)
