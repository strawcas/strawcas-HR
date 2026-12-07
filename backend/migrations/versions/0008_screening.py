"""Store organization-scoped screening runs and results."""

import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"


def upgrade() -> None:
    op.create_table(
        "screening_runs",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column(
            "organization_id", sa.String(32), sa.ForeignKey("organizations.id"), nullable=False
        ),
        sa.Column(
            "application_id", sa.String(32), sa.ForeignKey("applications.id"), nullable=False
        ),
        sa.Column("job_id", sa.String(32), sa.ForeignKey("jobs.id"), nullable=False),
        sa.Column("request_key", sa.String(64), nullable=False),
        sa.Column("previous_id", sa.String(32), sa.ForeignKey("screening_runs.id")),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("input_versions", sa.JSON(), nullable=False),
        sa.Column("configuration", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("available_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True)),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.Column("lease_until", sa.DateTime(timezone=True)),
        sa.Column("claim", sa.String(32)),
        sa.Column("error", sa.String(120)),
        sa.Column("attempts", sa.JSON(), nullable=False),
        sa.Column("active_ms", sa.Integer(), nullable=False),
        sa.Column("model_calls", sa.Integer(), nullable=False),
        sa.Column("tool_calls", sa.Integer(), nullable=False),
        sa.Column("reserved_tokens", sa.Integer(), nullable=False),
        sa.Column("input_tokens", sa.Integer()),
        sa.Column("output_tokens", sa.Integer()),
        sa.Column("cost", sa.Float()),
        sa.Column("model_used", sa.String()),
        sa.Column("assessment", sa.JSON()),
        sa.UniqueConstraint("application_id", "request_key"),
    )
    for column in ("organization_id", "application_id", "available_at"):
        op.create_index(f"ix_screening_runs_{column}", "screening_runs", [column])
    active = sa.text("status IN ('pending', 'running')")
    op.create_index(
        "ux_screening_active",
        "screening_runs",
        ["application_id"],
        unique=True,
        postgresql_where=active,
        sqlite_where=active,
    )
    if op.get_bind().dialect.name == "postgresql":
        op.execute("ALTER TABLE screening_runs ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.drop_table("screening_runs")
