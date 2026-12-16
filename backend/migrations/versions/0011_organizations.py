"""Protect organization management and add approval-based membership."""

import sqlalchemy as sa
from alembic import op

revision = "0011"
down_revision = "0010"


def upgrade() -> None:
    db = op.get_bind()
    ambiguous = (
        db.execute(
            sa.text("""
        SELECT o.id FROM organizations o
        LEFT JOIN memberships m ON m.organization_id = o.id
            AND m.role = 'admin' AND m.state = 'active' AND m.user_id IS NOT NULL
        GROUP BY o.id HAVING count(m.id) <> 1
    """)
        )
        .scalars()
        .all()
    )
    if ambiguous:
        raise RuntimeError(
            f"Identify the management membership before migration: {', '.join(ambiguous)}"
        )

    op.add_column("organizations", sa.Column("management_id", sa.String(32)))
    op.create_unique_constraint("uq_organizations_management", "organizations", ["management_id"])
    constraints = sa.inspect(db).get_unique_constraints("memberships")
    old_email = next(
        item["name"] for item in constraints if item["column_names"] == ["organization_id", "email"]
    )
    assert old_email is not None
    op.drop_constraint(old_email, "memberships", type_="unique")
    op.create_unique_constraint("uq_membership_org_id", "memberships", ["organization_id", "id"])
    op.create_foreign_key(
        "fk_organization_management",
        "organizations",
        "memberships",
        ["id", "management_id"],
        ["organization_id", "id"],
    )
    op.alter_column("memberships", "role", existing_type=sa.String(20), nullable=True)
    op.execute("""
        UPDATE organizations o SET management_id = m.id FROM memberships m
        WHERE m.organization_id = o.id AND m.role = 'admin' AND m.state = 'active'
          AND m.user_id IS NOT NULL
    """)
    op.execute("""
        UPDATE memberships SET state = 'removed', user_id = NULL
        WHERE state IN ('invited', 'revoked')
    """)
    op.create_table(
        "organization_join_codes",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column(
            "organization_id", sa.String(32), sa.ForeignKey("organizations.id"), nullable=False
        ),
        sa.Column("digest", sa.String(64), unique=True, nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
    )
    op.create_index(
        "ix_organization_join_codes_organization_id", "organization_join_codes", ["organization_id"]
    )
    op.create_table(
        "organization_join_requests",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column(
            "organization_id", sa.String(32), sa.ForeignKey("organizations.id"), nullable=False
        ),
        sa.Column("user_id", sa.String(36), nullable=False),
        sa.Column("email", sa.String(254), nullable=False),
        sa.Column("state", sa.String(20), nullable=False),
        sa.Column("requested_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "uq_join_request_pending",
        "organization_join_requests",
        ["organization_id", "user_id"],
        unique=True,
        postgresql_where=sa.text("state = 'pending'"),
    )
    op.create_index(
        "ix_organization_join_requests_user_id", "organization_join_requests", ["user_id"]
    )
    op.create_table(
        "viewer_recruiters",
        sa.Column("viewer_id", sa.String(32), sa.ForeignKey("memberships.id"), primary_key=True),
        sa.Column("recruiter_id", sa.String(32), sa.ForeignKey("memberships.id"), primary_key=True),
    )
    for table in ("organization_join_codes", "organization_join_requests", "viewer_recruiters"):
        op.execute(f"ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"REVOKE ALL ON public.{table} FROM PUBLIC")
        op.execute(f"""
            DO $$
            DECLARE client_role name;
            BEGIN
                FOR client_role IN SELECT rolname FROM pg_roles WHERE rolname IN ('anon', 'authenticated')
                LOOP
                    EXECUTE format('REVOKE ALL ON public.{table} FROM %I', client_role);
                END LOOP;
            END $$;
        """)


def downgrade() -> None:
    count = op.get_bind().scalar(sa.text("SELECT count(*) FROM memberships"))
    if count:
        raise RuntimeError(
            "Restore a database backup to reverse this migration with existing membership history."
        )
    op.drop_table("viewer_recruiters")
    op.drop_table("organization_join_requests")
    op.drop_table("organization_join_codes")
    op.alter_column("memberships", "role", existing_type=sa.String(20), nullable=False)
    op.drop_constraint("fk_organization_management", "organizations", type_="foreignkey")
    op.drop_column("organizations", "management_id")
    op.drop_constraint("uq_membership_org_id", "memberships", type_="unique")
    op.create_unique_constraint(
        "memberships_organization_id_email_key", "memberships", ["organization_id", "email"]
    )
