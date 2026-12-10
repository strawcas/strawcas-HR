from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from backend.demo_models import DemoRequest


def save_request(db: Session, values: dict[str, object]) -> str | None:
    insert = sqlite_insert if db.get_bind().dialect.name == "sqlite" else pg_insert
    statement = (
        insert(DemoRequest)
        .values(values)
        .on_conflict_do_nothing(index_elements=[DemoRequest.work_email])
        .returning(DemoRequest.id)
    )
    request_id = db.scalar(statement)
    db.commit()
    return request_id
