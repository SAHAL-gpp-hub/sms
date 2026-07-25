"""add homework tables

Revision ID: s1t2u3v4w5x6
Revises: r0s1t2u3v4w5
Create Date: 2026-07-24
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "s1t2u3v4w5x6"
down_revision: Union[str, None] = "c4d5e6f7a8b9"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _table_exists(table: str) -> bool:
    return table in sa.inspect(op.get_bind()).get_table_names()


def upgrade() -> None:
    if not _table_exists("homework"):
        op.create_table(
            "homework",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("teacher_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
            sa.Column("class_id", sa.Integer(), sa.ForeignKey("classes.id"), nullable=False),
            sa.Column("subject_id", sa.Integer(), sa.ForeignKey("subjects.id"), nullable=False),
            sa.Column("academic_year_id", sa.Integer(), sa.ForeignKey("academic_years.id"), nullable=False),
            sa.Column("title", sa.String(length=200), nullable=False),
            sa.Column("description", sa.Text(), nullable=True),
            sa.Column("instructions", sa.Text(), nullable=True),
            sa.Column("due_date", sa.Date(), nullable=False),
            sa.Column("priority", sa.String(length=10), nullable=False, server_default="normal"),
            sa.Column("estimated_minutes", sa.Integer(), nullable=True),
            sa.Column("reference_links", sa.JSON(), nullable=True),
            sa.Column("status", sa.String(length=20), nullable=False, server_default="published"),
            sa.Column("is_deleted", sa.Boolean(), nullable=False, server_default="false"),
            sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("deleted_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()")),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()")),
        )
        op.create_index("ix_homework_teacher_id", "homework", ["teacher_id"])
        op.create_index("ix_homework_class_subject_year", "homework", ["class_id", "subject_id", "academic_year_id"])
        op.create_index("ix_homework_due_date", "homework", ["due_date"])
        op.create_index("ix_homework_status", "homework", ["status"])
        op.create_index("ix_homework_class_due_date", "homework", ["class_id", "due_date"])
        op.create_index("ix_homework_is_deleted", "homework", ["is_deleted"])

    if not _table_exists("homework_attachments"):
        op.create_table(
            "homework_attachments",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("homework_id", sa.Integer(), sa.ForeignKey("homework.id", ondelete="CASCADE"), nullable=False),
            sa.Column("file_name", sa.String(length=255), nullable=False),
            sa.Column("file_path", sa.String(length=500), nullable=False),
            sa.Column("file_size", sa.Integer(), nullable=False),
            sa.Column("mime_type", sa.String(length=100), nullable=False),
            sa.Column("scan_status", sa.String(length=20), nullable=False, server_default="pending"),
            sa.Column("uploaded_at", sa.DateTime(timezone=True), server_default=sa.text("now()")),
        )
        op.create_index("ix_homework_attachments_homework_id", "homework_attachments", ["homework_id"])

    if not _table_exists("homework_completions"):
        op.create_table(
            "homework_completions",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("homework_id", sa.Integer(), sa.ForeignKey("homework.id"), nullable=False),
            sa.Column("student_id", sa.Integer(), sa.ForeignKey("students.id"), nullable=False),
            sa.Column("completed_by_user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
            sa.Column("completed_at", sa.DateTime(timezone=True), server_default=sa.text("now()")),
            sa.Column("ip_address", sa.String(length=64), nullable=True),
            sa.Column("is_deleted", sa.Boolean(), nullable=False, server_default="false"),
            sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
            sa.UniqueConstraint("homework_id", "student_id", name="uq_homework_completion_student"),
        )
        op.create_index("ix_homework_completions_homework_id", "homework_completions", ["homework_id"])
        op.create_index("ix_homework_completions_student_id", "homework_completions", ["student_id"])
        op.create_index("ix_homework_completions_completed_at", "homework_completions", ["completed_at"])

    if not _table_exists("homework_activity_log"):
        op.create_table(
            "homework_activity_log",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("homework_id", sa.Integer(), sa.ForeignKey("homework.id"), nullable=False),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
            sa.Column("action", sa.String(length=30), nullable=False),
            sa.Column("details", sa.JSON(), nullable=True),
            sa.Column("ip_address", sa.String(length=64), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()")),
        )
        op.create_index("ix_homework_activity_log_homework_created", "homework_activity_log", ["homework_id", "created_at"])
        op.create_index("ix_homework_activity_log_user_id", "homework_activity_log", ["user_id"])


def downgrade() -> None:
    if _table_exists("homework_activity_log"):
        op.drop_table("homework_activity_log")
    if _table_exists("homework_completions"):
        op.drop_table("homework_completions")
    if _table_exists("homework_attachments"):
        op.drop_table("homework_attachments")
    if _table_exists("homework"):
        op.drop_table("homework")
