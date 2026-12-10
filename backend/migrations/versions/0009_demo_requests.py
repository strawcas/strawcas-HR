"""Store private demo requests and their confirmation status."""

import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"


def upgrade() -> None:
    op.create_table(
        "demo_requests",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("full_name", sa.String(120), nullable=False),
        sa.Column("work_email", sa.String(254), nullable=False, unique=True),
        sa.Column("company_name", sa.String(160), nullable=False),
        sa.Column("company_size", sa.String(7), nullable=False),
        sa.Column("job_title", sa.String(120), nullable=False),
        sa.Column("additional_info", sa.String(2000)),
        sa.Column(
            "submitted_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("confirmation_status", sa.String(12), server_default="pending", nullable=False),
    )
    if op.get_bind().dialect.name == "postgresql":
        op.execute("ALTER TABLE public.demo_requests ENABLE ROW LEVEL SECURITY")
        op.execute("REVOKE ALL ON TABLE public.demo_requests FROM PUBLIC")
        op.execute("""
            DO $$
            DECLARE client_role name;
            BEGIN
                FOR client_role IN SELECT rolname FROM pg_roles WHERE rolname IN ('anon', 'authenticated')
                LOOP
                    EXECUTE format('REVOKE ALL ON TABLE public.demo_requests FROM %I', client_role);
                END LOOP;
            END $$;
        """)


def downgrade() -> None:
    op.drop_table("demo_requests")
