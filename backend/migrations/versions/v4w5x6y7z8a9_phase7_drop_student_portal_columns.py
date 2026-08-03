"""phase7 drop student portal columns

Revision ID: v4w5x6y7z8a9
Revises: u3v4w5x6y7z8
Create Date: 2026-07-26
"""

from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa


revision: str = "v4w5x6y7z8a9"
down_revision: Union[str, None] = "u3v4w5x6y7z8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    tables = inspector.get_table_names()

    if "students" in tables:
        columns = [c["name"] for c in inspector.get_columns("students")]
        # Drop foreign key / unique constraints if they exist
        fkeys = inspector.get_foreign_keys("students")
        for fk in fkeys:
            if "student_user_id" in fk.get("constrained_columns", []):
                op.drop_constraint(fk["name"], "students", type_="foreignkey")

        uniques = inspector.get_unique_constraints("students")
        for uq in uniques:
            if uq.get("name") == "uq_students_student_user_id" or "student_user_id" in uq.get("column_names", []):
                op.drop_constraint(uq["name"], "students", type_="unique")

        if "student_user_id" in columns:
            op.drop_column("students", "student_user_id")
        if "student_email" in columns:
            op.drop_column("students", "student_email")


def downgrade() -> None:
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    tables = inspector.get_table_names()

    if "students" in tables:
        columns = [c["name"] for c in inspector.get_columns("students")]
        if "student_email" not in columns:
            op.add_column("students", sa.Column("student_email", sa.String(100), nullable=True))
        if "student_user_id" not in columns:
            op.add_column("students", sa.Column("student_user_id", sa.Integer(), nullable=True))
            op.create_foreign_key("fk_students_student_user_id", "students", "users", ["student_user_id"], ["id"], ondelete="SET NULL")
            op.create_unique_constraint("uq_students_student_user_id", "students", ["student_user_id"])
