from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from backend.errors import Problem
from backend.staff import authorize
from backend.staff_models import Membership, Role
from backend.supabase_auth import Auth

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


def staff(
    db: Db, auth: AuthClient, token: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]
) -> Membership:
    if token is None:
        raise Problem(401, "Sign in to continue.")
    return authorize(db, auth.identity(token.credentials))


Staff = Annotated[Membership, Depends(staff)]


def admin(member: Staff) -> Membership:
    if member.role != Role.ADMIN:
        raise Problem(403, "Organization admin access is required.")
    return member


Admin = Annotated[Membership, Depends(admin)]
