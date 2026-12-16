"""Add private profiles for verified staff accounts."""

import sqlalchemy as sa
from alembic import op

revision = "0010"
down_revision = "0009"


def upgrade() -> None:
    op.create_table(
        "staff_profiles",
        sa.Column("user_id", sa.String(36), primary_key=True),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("birthday", sa.Date),
    )
    if op.get_bind().dialect.name == "postgresql":
        op.execute("ALTER TABLE public.staff_profiles ENABLE ROW LEVEL SECURITY")
        op.execute("REVOKE ALL ON public.staff_profiles FROM PUBLIC")
        op.execute("""
            DO $$
            DECLARE client_role name;
            BEGIN
                FOR client_role IN SELECT rolname FROM pg_roles WHERE rolname IN ('anon', 'authenticated')
                LOOP
                    EXECUTE format('REVOKE ALL ON public.staff_profiles FROM %I', client_role);
                END LOOP;
            END $$;
        """)


def downgrade() -> None:
    op.drop_table("staff_profiles")
