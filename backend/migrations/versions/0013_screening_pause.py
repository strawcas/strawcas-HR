"""Preserve screening retry and execution allowances across subscription lockouts."""

import sqlalchemy as sa
from alembic import op

revision = "0013"
down_revision = "0012"


def upgrade() -> None:
    op.add_column("screening_runs", sa.Column("queued_at", sa.DateTime(timezone=True)))
    op.add_column(
        "screening_runs",
        sa.Column("paused_us", sa.BigInteger(), server_default="0", nullable=False),
    )
    op.create_table(
        "subscription_lockouts",
        sa.Column(
            "organization_id", sa.String(32), sa.ForeignKey("organizations.id"), primary_key=True
        ),
        sa.Column("started_at", sa.DateTime(timezone=True), primary_key=True),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.execute("ALTER TABLE public.subscription_lockouts ENABLE ROW LEVEL SECURITY")
    op.execute("REVOKE ALL ON public.subscription_lockouts FROM PUBLIC")
    op.execute("""
        DO $$
        DECLARE client_role name;
        BEGIN
            FOR client_role IN SELECT rolname FROM pg_roles WHERE rolname IN ('anon', 'authenticated')
            LOOP
                EXECUTE format('REVOKE ALL ON public.subscription_lockouts FROM %I', client_role);
            END LOOP;
        END $$;
    """)


def downgrade() -> None:
    op.drop_table("subscription_lockouts")
    op.drop_column("screening_runs", "paused_us")
    op.drop_column("screening_runs", "queued_at")
