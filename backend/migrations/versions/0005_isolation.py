"""Protect backend-owned pilot tables from direct Supabase client access."""

from alembic import op

revision = "0005"
down_revision = "0004"

TABLES = (
    "organizations",
    "memberships",
    "audit_events",
    "jobs",
    "stages",
    "applications",
    "notes",
    "documents",
)


def upgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        for table in TABLES:
            op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    # Keep direct client access blocked until the tables are dropped.
    pass
