from alembic import context
from backend.config import Settings
from backend.db import Base, engine_for

from backend import (
    ai_quota,
    application_models,
    audit,
    billing_models,
    demo_models,
    extraction_models,
    job_models,
    screening_models,
    staff_models,
)

assert application_models.Application.metadata is audit.Audit.metadata
assert job_models.Job.metadata is staff_models.Organization.metadata
assert ai_quota.QuotaGuard.metadata is Base.metadata
assert extraction_models.ExtractionReceipt.metadata is Base.metadata
assert screening_models.ScreeningRun.metadata is Base.metadata
assert demo_models.DemoRequest.metadata is Base.metadata
assert billing_models.BillingEvent.metadata is Base.metadata
database_url: str = context.config.attributes.get("database_url") or Settings().database_url
if not database_url:
    raise ValueError("DATABASE_URL is required for migrations.")

with engine_for(database_url).connect() as connection:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()
