"""Store applicant AI choices and short-lived résumé extraction results."""

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"


def upgrade() -> None:
    op.add_column("applications", sa.Column("ai_screening", sa.Boolean()))
    op.add_column("applications", sa.Column("ai_notice", sa.String(32)))
    op.add_column(
        "applications",
        sa.Column("screening_pending", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.create_table(
        "resume_extractions",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("job_id", sa.String(32), sa.ForeignKey("jobs.id"), nullable=False),
        sa.Column("owner", sa.String(64), nullable=False),
        sa.Column("digest", sa.String(64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("qualifications", sa.JSON(), nullable=False),
    )
    op.create_index("ix_resume_extractions_expires_at", "resume_extractions", ["expires_at"])
    op.create_table(
        "resume_qualifications",
        sa.Column(
            "document_id",
            sa.String(32),
            sa.ForeignKey("documents.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("qualifications", sa.JSON(), nullable=False),
    )
    if op.get_bind().dialect.name == "postgresql":
        op.execute("ALTER TABLE resume_extractions ENABLE ROW LEVEL SECURITY")
        op.execute("ALTER TABLE resume_qualifications ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.drop_table("resume_qualifications")
    op.drop_table("resume_extractions")
    op.drop_column("applications", "screening_pending")
    op.drop_column("applications", "ai_notice")
    op.drop_column("applications", "ai_screening")
