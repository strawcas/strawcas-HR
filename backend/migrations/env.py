from alembic import context
from backend.config import Settings
from backend.db import Base, engine_for

from backend import application_models, audit, job_models, staff_models

assert application_models.Application.metadata is audit.Audit.metadata
assert job_models.Job.metadata is staff_models.Organization.metadata
database_url: str = context.config.attributes.get("database_url") or Settings().database_url
if not database_url:
    raise ValueError("DATABASE_URL is required for migrations.")

with engine_for(database_url).connect() as connection:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()
