import logging

from sqlalchemy import update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from backend.demo_models import Confirmation, DemoRequest
from backend.hostinger_smtp import SendConfirmation

logger = logging.getLogger(__name__)


def _save_request(db: Session, values: dict[str, object]) -> str | None:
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


def _save_confirmation(db: Session, request_id: str, status: Confirmation) -> None:
    db.execute(
        update(DemoRequest).where(DemoRequest.id == request_id).values(confirmation_status=status)
    )
    db.commit()


def submit_request(
    db: Session, values: dict[str, object], recipient: str, send_confirmation: SendConfirmation
) -> None:
    request_id = _save_request(db, values)
    if request_id is None:
        return
    failure = send_confirmation(recipient)
    status = Confirmation.UNCONFIRMED if failure else Confirmation.ACCEPTED
    if failure:
        logger.warning("Demo confirmation %s request_id=%s", failure, request_id)
    try:
        _save_confirmation(db, request_id, status)
    except SQLAlchemyError:
        logger.warning("Demo confirmation status_write_failed request_id=%s", request_id)
