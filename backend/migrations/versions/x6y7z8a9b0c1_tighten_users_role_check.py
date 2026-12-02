"""tighten users_role_check to admin, teacher, parent

Revision ID: x6y7z8a9b0c1
Revises: w5x6y7z8a9b0
Create Date: 2026-12-02 10:35:00.000000
"""

from typing import Sequence, Union

from alembic import context, op
import sqlalchemy as sa
from sqlalchemy import inspect


revision: str = "x6y7z8a9b0c1"
down_revision: Union[str, None] = "w5x6y7z8a9b0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _check_names(table: str) -> set[str]:
    if context.is_offline_mode():
        return set()
    insp = inspect(op.get_bind())
    if table not in insp.get_table_names():
        return set()
    return {c["name"] for c in insp.get_check_constraints(table) if c.get("name")}


def upgrade() -> None:
    bind = op.get_bind()
    op.execute(sa.text("DELETE FROM users WHERE role = 'student'"))
    if bind.dialect.name == "sqlite":
        existing = _check_names("users")
        with op.batch_alter_table("users") as batch_op:
            if "users_role_check" in existing:
                batch_op.drop_constraint("users_role_check", type_="check")
            batch_op.create_check_constraint(
                "users_role_check",
                "role IN ('admin', 'teacher', 'parent')",
            )
    else:
        op.execute(sa.text("ALTER TABLE users DROP CONSTRAINT IF EXISTS users_role_check"))
        op.create_check_constraint(
            "users_role_check",
            "users",
            "role IN ('admin', 'teacher', 'parent')",
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        existing = _check_names("users")
        with op.batch_alter_table("users") as batch_op:
            if "users_role_check" in existing:
                batch_op.drop_constraint("users_role_check", type_="check")
            batch_op.create_check_constraint(
                "users_role_check",
                "role IN ('admin', 'teacher', 'student', 'parent')",
            )
    else:
        op.execute(sa.text("ALTER TABLE users DROP CONSTRAINT IF EXISTS users_role_check"))
        op.create_check_constraint(
            "users_role_check",
            "users",
            "role IN ('admin', 'teacher', 'student', 'parent')",
        )
