"""Add gym-floor presence, workout reactions, and AI briefings."""

from typing import Sequence, Union

from alembic import op

revision: str = "0008_gym_floor"
down_revision: Union[str, None] = "0007_gym_floor_events"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE IF NOT EXISTS floor_presence (
            user_id UUID PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
            mode VARCHAR(16) NOT NULL DEFAULT 'idle'
                CHECK (mode IN ('on_floor', 'recovery', 'idle')),
            current_exercise VARCHAR(120),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
    """)
    op.execute("""
        CREATE TABLE IF NOT EXISTS reactions (
            id UUID PRIMARY KEY,
            target_type VARCHAR(32) NOT NULL,
            target_id UUID NOT NULL,
            user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            reaction_type VARCHAR(24) NOT NULL
                CHECK (reaction_type IN ('heavy', 'respect', 'spot_me', 'skip_nahi')),
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT uq_reactions_target_user UNIQUE (target_type, target_id, user_id)
        )
    """)
    op.execute("CREATE INDEX IF NOT EXISTS ix_reactions_target ON reactions (target_type, target_id)")
    op.execute("""
        CREATE TABLE IF NOT EXISTS floor_briefings (
            id UUID PRIMARY KEY,
            squad_key VARCHAR(64) NOT NULL,
            user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            action VARCHAR(32) NOT NULL,
            briefing_text TEXT NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
    """)
    op.execute("CREATE INDEX IF NOT EXISTS ix_floor_briefings_squad_key ON floor_briefings (squad_key)")


def downgrade() -> None:
    # Deliberately retain user-generated presence, reactions, and briefings on downgrade.
    pass
