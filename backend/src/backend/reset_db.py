import argparse
import json
import os
from pathlib import Path

from sqlalchemy import Connection, inspect, text
from sqlalchemy.exc import DBAPIError, SQLAlchemyError

from backend.config import Settings
from backend.db import engine_for
from backend.documents import RESUME_KEY_PREFIX
from backend.maintenance import development_target

DOCUMENT_TABLE = "documents"
DEMO_TABLE = "demo_requests"
RESET_TABLES = (
    "applications",
    "audit_events",
    DOCUMENT_TABLE,
    "jobs",
    "notes",
    "resume_extractions",
    "resume_qualifications",
    "screening_runs",
    "stages",
)


def write_document_manifest(path: Path, settings: Settings, document_keys: list[str]) -> None:
    with path.open("x", encoding="utf-8") as output:
        json.dump(
            {
                "project_ref": settings.dev_supabase_project_ref,
                "bucket": settings.supabase_bucket,
                "object_keys": document_keys,
            },
            output,
            indent=2,
        )
        output.write("\n")


def reset_contents(
    db: Connection, settings: Settings, *, apply: bool, manifest: Path | None = None
) -> dict[str, int]:
    if not apply:
        db.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
    db.execute(text("SET LOCAL lock_timeout = '5s'"))
    db.execute(text("SET LOCAL statement_timeout = '60s'"))
    db.execute(text("SET LOCAL row_security = off"))

    existing = set(inspect(db).get_table_names(schema="public"))
    if missing := set(RESET_TABLES) - existing:
        raise ValueError(f"Expected application tables are missing: {', '.join(sorted(missing))}.")
    names = (*RESET_TABLES, DEMO_TABLE) if DEMO_TABLE in existing else RESET_TABLES
    tables = {name: f"ONLY public.{name}" for name in names}
    if apply:
        db.execute(text(f"LOCK TABLE {', '.join(tables.values())} IN ACCESS EXCLUSIVE MODE"))
    counts = {
        name: db.execute(text(f"SELECT count(*) FROM {table}")).scalar_one()
        for name, table in tables.items()
    }
    if not apply:
        return counts

    document_keys = []
    if counts[DOCUMENT_TABLE]:
        if manifest is None or not settings.supabase_bucket:
            raise ValueError(
                "Documents exist. Set SUPABASE_BUCKET and supply --document-manifest with a new file."
            )
        ids = db.scalars(text(f"SELECT id FROM {tables[DOCUMENT_TABLE]} ORDER BY id"))
        document_keys = [f"{RESUME_KEY_PREFIX}{doc_id}" for doc_id in ids]

    db.execute(text(f"TRUNCATE TABLE {', '.join(tables.values())} RESTRICT"))
    if manifest is not None and document_keys:
        write_document_manifest(manifest, settings, document_keys)
    return counts


def run(settings: Settings, confirmation: str | None, manifest: Path | None) -> dict[str, int]:
    url = development_target(settings)
    if confirmation is not None and confirmation != settings.dev_supabase_project_ref:
        raise ValueError("The confirmation must match DEV_SUPABASE_PROJECT_REF.")
    if os.environ.get("PGHOSTADDR") or os.environ.get("PGSERVICE"):
        raise ValueError("Unset PGHOSTADDR and PGSERVICE before using the reset command.")
    engine = engine_for(url.set(port=url.port or 5432).render_as_string(hide_password=False))
    try:
        with engine.begin() as db:
            return reset_contents(db, settings, apply=confirmation is not None, manifest=manifest)
    finally:
        engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description="Preview or clear synthetic development data.")
    parser.add_argument(
        "--apply-to-synthetic-project",
        metavar="PROJECT_REF",
        help="Commit the reset. Use only if all data to be cleared is synthetic.",
    )
    parser.add_argument("--document-manifest", type=Path, help="New file for résumé Storage keys.")
    args = parser.parse_args()
    confirmation = args.apply_to_synthetic_project
    if args.document_manifest is not None and confirmation is None:
        parser.error("--document-manifest requires --apply-to-synthetic-project.")
    try:
        settings = Settings()
        counts = run(settings, confirmation, args.document_manifest)
    except (ValueError, OSError) as error:
        parser.exit(1, f"{error}\n")
    except SQLAlchemyError as error:
        code = getattr(error.orig, "sqlstate", None) if isinstance(error, DBAPIError) else None
        detail = f" (SQLSTATE {code})" if code else ""
        parser.exit(
            1, f"Database operation failed{detail}. Check the target and rerun the preview.\n"
        )

    action = "Rows cleared" if confirmation is not None else "Preview of rows to clear"
    print(f"{action} in project {settings.dev_supabase_project_ref}:")
    for name, count in counts.items():
        print(f"  {name}: {count}")
    if confirmation is not None and counts[DOCUMENT_TABLE]:
        print(f"Résumé Storage keys saved to {args.document_manifest}. Files remain in Storage.")


if __name__ == "__main__":
    main()
