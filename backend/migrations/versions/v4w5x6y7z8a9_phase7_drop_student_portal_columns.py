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
        fkeys = inspector.get_foreign_keys("students")
        uniques = inspector.get_unique_constraints("students")
        uq_names = {uq.get("name") for uq in uniques if uq.get("name")}
        indexes = inspector.get_indexes("students")
        for idx in indexes:
            idx_name = idx.get("name")
            if idx_name and idx_name not in uq_names and (
                "student_email" in idx.get("column_names", [])
                or "student_user_id" in idx.get("column_names", [])
            ):
                op.drop_index(idx_name, table_name="students")

        if conn.dialect.name == "sqlite":
            with op.batch_alter_table("students") as batch_op:
                for fk in fkeys:
                    if "student_user_id" in fk.get("constrained_columns", []) and fk.get("name"):
                        batch_op.drop_constraint(fk["name"], type_="foreignkey")
                for uq in uniques:
                    if (uq.get("name") == "uq_students_student_user_id" or "student_user_id" in uq.get("column_names", [])) and uq.get("name"):
                        batch_op.drop_constraint(uq["name"], type_="unique")
                if "student_user_id" in columns:
                    batch_op.drop_column("student_user_id")
                if "student_email" in columns:
                    batch_op.drop_column("student_email")
        else:
            for fk in fkeys:
                if "student_user_id" in fk.get("constrained_columns", []):
                    op.drop_constraint(fk["name"], "students", type_="foreignkey")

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
        if conn.dialect.name == "sqlite":
            with op.batch_alter_table("students") as batch_op:
                if "student_email" not in columns:
                    batch_op.add_column(sa.Column("student_email", sa.String(100), nullable=True))
                if "student_user_id" not in columns:
                    batch_op.add_column(sa.Column("student_user_id", sa.Integer(), nullable=True))
                    batch_op.create_foreign_key("fk_students_student_user_id", "users", ["student_user_id"], ["id"], ondelete="SET NULL")
                    batch_op.create_unique_constraint("uq_students_student_user_id", ["student_user_id"])
        else:
            if "student_email" not in columns:
                op.add_column("students", sa.Column("student_email", sa.String(100), nullable=True))
            if "student_user_id" not in columns:
                op.add_column("students", sa.Column("student_user_id", sa.Integer(), nullable=True))
                op.create_foreign_key("fk_students_student_user_id", "students", "users", ["student_user_id"], ["id"], ondelete="SET NULL")
                op.create_unique_constraint("uq_students_student_user_id", "students", ["student_user_id"])
