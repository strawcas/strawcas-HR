"""Keep the provider quote with the checkout reservation."""

import sqlalchemy as sa
from alembic import op

revision = "0016"
down_revision = "0015"


def upgrade() -> None:
    op.add_column("billing_purchases", sa.Column("currency", sa.String(3)))
    op.add_column("billing_purchases", sa.Column("quoted_amount", sa.Integer()))


def downgrade() -> None:
    op.drop_column("billing_purchases", "quoted_amount")
    op.drop_column("billing_purchases", "currency")
