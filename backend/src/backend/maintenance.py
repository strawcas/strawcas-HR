import argparse

from pydantic import EmailStr, TypeAdapter, ValidationError
from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import ArgumentError
from sqlalchemy.orm import Session

from backend.config import Settings
from backend.db import engine_for
from backend.documents import retry_cleanup
from backend.errors import Problem
from backend.seed import populate, setup
from backend.storage import SupabaseStorage
from backend.supabase_auth import SupabaseAuth


def development_target(settings: Settings) -> URL:
    project = settings.dev_supabase_project_ref
    try:
        url = make_url(settings.database_url)
    except ArgumentError:
        raise ValueError("A PostgreSQL development database is required.") from None

    if (
        settings.app_env != "development"
        or not project
        or settings.supabase_url.rstrip("/") != f"https://{project}.supabase.co"
        or url.get_backend_name() not in {"postgres", "postgresql"}
        or not settings.dev_database_host
        or not settings.dev_database_user
        or url.host != settings.dev_database_host
        or url.username != settings.dev_database_user
        or url.database != settings.dev_database_name
        or set(url.query) - {"sslmode"}
        or url.host is None
        or not (
            url.host == f"db.{project}.supabase.co"
            or (url.host.endswith(".pooler.supabase.com") and url.username == f"postgres.{project}")
        )
    ):
        raise ValueError(
            "The database and Supabase project must match the designated development target."
        )
    return url


def run(action: str, settings: Settings) -> str:
    development_target(settings)
    email = ""
    if action == "setup":
        if not settings.supabase_service_role_key:
            raise ValueError("Set the development Supabase service role key before provisioning.")
        try:
            email = TypeAdapter(EmailStr).validate_python(settings.dev_admin_email).lower()
        except ValidationError:
            raise ValueError("Set DEV_ADMIN_EMAIL to the designated staff test inbox.") from None
    with Session(engine_for(settings.database_url), expire_on_commit=False) as db:
        if action == "setup":
            member = setup(db, settings, SupabaseAuth(settings), email)
            return f"Development administrator membership is {member.state}."
        if action == "seed":
            populate(db, settings.dev_supabase_project_ref)
            return "Synthetic recruitment data is ready."
        failed = retry_cleanup(db, SupabaseStorage(settings))
        if failed:
            raise ValueError(f"{failed} document cleanups are still pending.")
        return "Development document cleanup finished."


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("setup", "seed", "cleanup"))
    args = parser.parse_args()
    try:
        print(run(args.action, Settings()))
    except (Problem, ValueError) as error:
        detail = error.detail if isinstance(error, Problem) else str(error)
        parser.exit(1, f"{detail}\n")


if __name__ == "__main__":
    main()
