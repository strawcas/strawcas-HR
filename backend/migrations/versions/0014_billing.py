"""Create private Paddle billing records independently of development fixtures."""

from alembic import op

revision = "0014"
down_revision = "0013"
TABLES = (
    "billing_adjustments",
    "billing_customers",
    "billing_events",
    "billing_purchases",
    "billing_subscriptions",
    "billing_transactions",
)


def upgrade() -> None:
    op.execute("""
        CREATE TABLE billing_adjustments (
        transaction_id VARCHAR NOT NULL,
        action VARCHAR NOT NULL,
        status VARCHAR NOT NULL,
        amount INTEGER NOT NULL,
        currency VARCHAR NOT NULL,
        environment VARCHAR NOT NULL,
        id VARCHAR NOT NULL,
        organization_id VARCHAR(32) NOT NULL,
        occurred_at TIMESTAMP WITH TIME ZONE NOT NULL,
        PRIMARY KEY (environment, id),
        FOREIGN KEY(organization_id) REFERENCES organizations (id)
        )
    """)
    op.execute("""
        CREATE INDEX ix_billing_adjustments_organization_id ON billing_adjustments (organization_id)
    """)
    op.execute("""
        CREATE TABLE billing_customers (
        email VARCHAR NOT NULL,
        environment VARCHAR NOT NULL,
        id VARCHAR NOT NULL,
        organization_id VARCHAR(32) NOT NULL,
        occurred_at TIMESTAMP WITH TIME ZONE NOT NULL,
        PRIMARY KEY (environment, id),
        UNIQUE (environment, organization_id),
        FOREIGN KEY(organization_id) REFERENCES organizations (id)
        )
    """)
    op.execute("""
        CREATE INDEX ix_billing_customers_organization_id ON billing_customers (organization_id)
    """)
    op.execute("""
        CREATE TABLE billing_events (
        environment VARCHAR NOT NULL,
        id VARCHAR NOT NULL,
        kind VARCHAR NOT NULL,
        occurred_at TIMESTAMP WITH TIME ZONE NOT NULL,
        data JSON NOT NULL,
        organization_id VARCHAR(32),
        outcome VARCHAR NOT NULL,
        attempts INTEGER NOT NULL,
        available_at TIMESTAMP WITH TIME ZONE NOT NULL,
        access_change VARCHAR,
        PRIMARY KEY (environment, id),
        FOREIGN KEY(organization_id) REFERENCES organizations (id)
        )
    """)
    op.execute("""
        CREATE INDEX ix_billing_queue ON billing_events (environment, outcome, available_at)
    """)
    op.execute("""
        CREATE TABLE billing_purchases (
        id VARCHAR NOT NULL,
        environment VARCHAR NOT NULL,
        organization_id VARCHAR(32) NOT NULL,
        admin_id VARCHAR NOT NULL,
        offer VARCHAR NOT NULL,
        price_id VARCHAR NOT NULL,
        product_id VARCHAR NOT NULL,
        customer_id VARCHAR,
        transaction_id VARCHAR,
        created_at TIMESTAMP WITH TIME ZONE NOT NULL,
        open BOOLEAN NOT NULL,
        outcome VARCHAR NOT NULL,
        PRIMARY KEY (id),
        UNIQUE (environment, transaction_id),
        FOREIGN KEY(organization_id) REFERENCES organizations (id)
        )
    """)
    op.execute("""
        CREATE UNIQUE INDEX uq_open_purchase ON billing_purchases (environment, organization_id) WHERE open
    """)
    op.execute("""
        CREATE TABLE billing_subscriptions (
        transaction_id VARCHAR NOT NULL,
        started_at TIMESTAMP WITH TIME ZONE NOT NULL,
        trial_end TIMESTAMP WITH TIME ZONE,
        paid_until TIMESTAMP WITH TIME ZONE,
        next_billed_at TIMESTAMP WITH TIME ZONE,
        action VARCHAR,
        effective_at TIMESTAMP WITH TIME ZONE,
        environment VARCHAR NOT NULL,
        id VARCHAR NOT NULL,
        organization_id VARCHAR(32) NOT NULL,
        occurred_at TIMESTAMP WITH TIME ZONE NOT NULL,
        product_id VARCHAR NOT NULL,
        price_id VARCHAR NOT NULL,
        customer_id VARCHAR NOT NULL,
        status VARCHAR NOT NULL,
        offer VARCHAR NOT NULL,
        currency VARCHAR NOT NULL,
        amount INTEGER NOT NULL,
        PRIMARY KEY (environment, id),
        FOREIGN KEY(organization_id) REFERENCES organizations (id)
        )
    """)
    op.execute("""
        CREATE UNIQUE INDEX uq_current_subscription ON billing_subscriptions (environment, organization_id) WHERE status <> 'canceled'
    """)
    op.execute("""
        CREATE INDEX ix_billing_subscriptions_organization_id ON billing_subscriptions (organization_id)
    """)
    op.execute("""
        CREATE TABLE billing_transactions (
        subscription_id VARCHAR,
        period_start TIMESTAMP WITH TIME ZONE,
        period_end TIMESTAMP WITH TIME ZONE,
        pass_until TIMESTAMP WITH TIME ZONE,
        environment VARCHAR NOT NULL,
        id VARCHAR NOT NULL,
        organization_id VARCHAR(32) NOT NULL,
        occurred_at TIMESTAMP WITH TIME ZONE NOT NULL,
        product_id VARCHAR NOT NULL,
        price_id VARCHAR NOT NULL,
        customer_id VARCHAR NOT NULL,
        status VARCHAR NOT NULL,
        offer VARCHAR NOT NULL,
        currency VARCHAR NOT NULL,
        amount INTEGER NOT NULL,
        PRIMARY KEY (environment, id),
        FOREIGN KEY(organization_id) REFERENCES organizations (id)
        )
    """)
    op.execute("""
        CREATE INDEX ix_billing_transactions_organization_id ON billing_transactions (organization_id)
    """)
    for table in TABLES:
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
    for table in reversed(TABLES):
        op.drop_table(table)
