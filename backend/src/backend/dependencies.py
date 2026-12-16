from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from backend.errors import Problem
from backend.recruitment_access import require_recruitment
from backend.staff import authorize
from backend.staff_models import Membership, Role
from backend.supabase_auth import Auth, Identity

bearer = HTTPBearer(auto_error=False)


def session(request: Request) -> Iterator[Session]:
    factory = request.app.state.session_factory
    if factory is None:
        raise Problem(503, "The workspace database is unavailable.")
    with factory() as db:
        yield db


Db = Annotated[Session, Depends(session)]


def auth_client(request: Request) -> Auth:
    return request.app.state.auth


AuthClient = Annotated[Auth, Depends(auth_client)]


def verified_identity(
    auth: AuthClient, token: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]
) -> Identity:
    if token is None:
        raise Problem(401, "Sign in to continue.")
    return auth.identity(token.credentials)


Verified = Annotated[Identity, Depends(verified_identity)]


def staff(db: Db, identity: Verified) -> Membership:
    return authorize(db, identity)


Staff = Annotated[Membership, Depends(staff)]


def recruitment(db: Db, actor: Staff) -> Membership:
    return require_recruitment(db, actor)


def recruitment_writer(db: Db, actor: Staff) -> Membership:
    return require_recruitment(db, actor, write=True)


Recruitment = Annotated[Membership, Depends(recruitment)]
RecruitmentWriter = Annotated[Membership, Depends(recruitment_writer)]


def admin(member: Staff) -> Membership:
    if member.role != Role.ADMIN:
        raise Problem(403, "Organization admin access is required.")
    return member


Admin = Annotated[Membership, Depends(admin)]
