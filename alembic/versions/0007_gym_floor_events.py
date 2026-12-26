"""Add gym floor social activity event types."""

from typing import Sequence, Union

from alembic import op

revision: str = "0007_gym_floor_events"
down_revision: Union[str, None] = "0006_social_accountability"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # PostgreSQL enum additions are idempotent and preserve existing event rows.
    op.execute("ALTER TYPE activity_type ADD VALUE IF NOT EXISTS 'spotter_reaction'")
    op.execute("ALTER TYPE activity_type ADD VALUE IF NOT EXISTS 'recovery_mode'")
    op.execute("ALTER TYPE activity_type ADD VALUE IF NOT EXISTS 'group_briefing'")


def downgrade() -> None:
    # PostgreSQL does not safely remove enum values in place. Keep them available
    # so existing activity rows remain readable after application rollback.
    pass
