"""Track shared free-model admission."""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"


def upgrade() -> None:
    op.create_table(
        "ai_quota_guard",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("retry_at", sa.DateTime(timezone=True)),
        sa.Column("failures", sa.Integer(), nullable=False),
    )
    op.create_table(
        "ai_model_requests",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("requested_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("lease_until", sa.DateTime(timezone=True)),
        sa.Column("peer", sa.String()),
        sa.Column("job_id", sa.String()),
    )
    op.create_index("ix_ai_model_requests_requested_at", "ai_model_requests", ["requested_at"])
    if op.get_bind().dialect.name == "postgresql":
        op.execute("ALTER TABLE ai_quota_guard ENABLE ROW LEVEL SECURITY")
        op.execute("ALTER TABLE ai_model_requests ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.drop_table("ai_model_requests")
    op.drop_table("ai_quota_guard")
