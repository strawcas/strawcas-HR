"""Remember the actual start of an uninterrupted screening pause."""

import sqlalchemy as sa
from alembic import op

revision = "0015"
down_revision = "0014"


def upgrade() -> None:
    op.add_column("billing_customers", sa.Column("locked_since", sa.DateTime(timezone=True)))


def downgrade() -> None:
    op.drop_column("billing_customers", "locked_since")
