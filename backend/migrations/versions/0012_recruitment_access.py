"""Record job ownership and the organization's subscription term."""

import sqlalchemy as sa
from alembic import op

revision = "0012"
down_revision = "0011"


def upgrade() -> None:
    op.add_column("jobs", sa.Column("creator_id", sa.String(32)))
    op.create_index("ix_jobs_creator_id", "jobs", ["creator_id"])
    op.create_foreign_key(
        "fk_job_creator",
        "jobs",
        "memberships",
        ["organization_id", "creator_id"],
        ["organization_id", "id"],
    )
    op.execute("""
        UPDATE jobs j
        SET creator_id = (
            SELECT min(a.actor_id)
            FROM audit_events a
            JOIN memberships m ON m.id = a.actor_id AND m.organization_id = j.organization_id
            WHERE a.organization_id = j.organization_id AND a.entity_id = j.id
              AND a.action = 'job.created' AND a.entity_type = 'job'
            HAVING count(DISTINCT a.actor_id) = 1
        )
    """)
    op.add_column("organizations", sa.Column("subscription_plan", sa.String(12)))
    op.add_column("organizations", sa.Column("subscription_expires_at", sa.DateTime(timezone=True)))


def downgrade() -> None:
    op.drop_column("organizations", "subscription_expires_at")
    op.drop_column("organizations", "subscription_plan")
    op.drop_constraint("fk_job_creator", "jobs", type_="foreignkey")
    op.drop_index("ix_jobs_creator_id", table_name="jobs")
    op.drop_column("jobs", "creator_id")
