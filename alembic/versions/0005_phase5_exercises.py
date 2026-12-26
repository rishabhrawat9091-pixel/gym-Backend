"""Phase 5: exercises catalog table

Revision ID: 0005_phase5_exercises
Revises: 0004_phase4_social_reminders
Create Date: 2026-12-24
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0005_phase5_exercises"
down_revision: Union[str, None] = "0004_phase4_social_reminders"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "exercises",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("category", sa.String(length=64), nullable=False),
        sa.Column("muscle_group", sa.String(length=80), nullable=False),
        sa.Column("description", sa.String(length=400), nullable=False, server_default=""),
        sa.Column("default_sets", sa.Integer(), nullable=False, server_default="3"),
        sa.Column("default_reps", sa.Integer(), nullable=False, server_default="10"),
        sa.Column("default_weight_kg", sa.Float(), nullable=False, server_default="0"),
        sa.Column(
            "created_by",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_exercises_name", "exercises", ["name"], unique=True)
    op.create_index("ix_exercises_category_active", "exercises", ["category", "is_active"])


def downgrade() -> None:
    op.drop_table("exercises")
