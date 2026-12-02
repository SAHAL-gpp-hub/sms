"""phase1 student data cleanup

Revision ID: u3v4w5x6y7z8
Revises: t2u3v4w5x6y7
Create Date: 2026-07-26
"""

from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa


revision: str = "u3v4w5x6y7z8"
down_revision: Union[str, None] = "t2u3v4w5x6y7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    tables = inspector.get_table_names()

    # 1. Unlink student_user_id on students table for any student-role user
    if "students" in tables and "users" in tables:
        conn.execute(
            sa.text(
                "UPDATE students SET student_user_id = NULL "
                "WHERE student_user_id IN (SELECT id FROM users WHERE role = 'student')"
            )
        )

    # 2. Delete auth_refresh_sessions for student-role users if table exists
    if "auth_refresh_sessions" in tables and "users" in tables:
        conn.execute(
            sa.text(
                "DELETE FROM auth_refresh_sessions "
                "WHERE user_id IN (SELECT id FROM users WHERE role = 'student')"
            )
        )

    # 3. Clean up existing users with role = 'student'
    if "users" in tables:
        conn.execute(
            sa.text("DELETE FROM users WHERE role = 'student'")
        )

    # 4. Make student_email and student_user_id columns NULLABLE on students table
    if "students" in tables:
        columns = [c["name"] for c in inspector.get_columns("students")]
        if conn.dialect.name == "sqlite":
            with op.batch_alter_table("students") as batch_op:
                if "student_email" in columns:
                    batch_op.alter_column("student_email", existing_type=sa.String(100), nullable=True)
                if "student_user_id" in columns:
                    batch_op.alter_column("student_user_id", existing_type=sa.Integer(), nullable=True)
        else:
            if "student_email" in columns:
                op.alter_column("students", "student_email", existing_type=sa.String(100), nullable=True)
            if "student_user_id" in columns:
                op.alter_column("students", "student_user_id", existing_type=sa.Integer(), nullable=True)


def downgrade() -> None:
    # Non-destructive cleanup migration does not recreate deleted user accounts.
    pass
