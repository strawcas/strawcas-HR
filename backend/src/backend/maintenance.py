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


def run(action: str, settings: Settings, *, renew: bool = False) -> str:
    development_target(settings)
    email = ""
    if action == "setup":
        try:
            email = TypeAdapter(EmailStr).validate_python(settings.dev_admin_email).lower()
        except ValidationError:
            raise ValueError("Set DEV_ADMIN_EMAIL to the designated staff test inbox.") from None
    with Session(
        engine_for(settings.database_url),
        expire_on_commit=False,
        info={"billing_environment": settings.paddle_environment},
    ) as db:
        if action == "setup":
            setup(db, settings, email, renew=renew)
            return "The development organization is linked to its Monthly test subscription."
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
    parser.add_argument(
        "--renew", action="store_true", help="Extend the development Monthly test subscription."
    )
    args = parser.parse_args()
    if args.renew and args.action != "setup":
        parser.error("--renew requires setup.")
    try:
        print(run(args.action, Settings(), renew=args.renew))
    except (Problem, ValueError) as error:
        detail = error.detail if isinstance(error, Problem) else str(error)
        parser.exit(1, f"{detail}\n")


if __name__ == "__main__":
    main()
