from datetime import date
from typing import Annotated

from fastapi import APIRouter, Response
from pydantic import BaseModel, EmailStr, Field, SecretStr, StringConstraints
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from backend.dependencies import AuthClient, Db, Verified
from backend.staff_models import Profile
from backend.supabase_auth import AuthSession

router = APIRouter(prefix="/api")


class EmailInput(BaseModel):
    email: EmailStr


class SignupInput(EmailInput):
    password: SecretStr = Field(min_length=8, max_length=128)


class VerifyInput(EmailInput):
    code: Annotated[str, StringConstraints(pattern=r"^[0-9]{6}$")]


class ProfileInput(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
    birthday: date | None = None


class ProfileView(BaseModel):
    id: str
    email: str
    name: str
    birthday: date | None


def profile_view(db: Db, identity: Verified) -> ProfileView:
    row = db.get(Profile, identity.id)
    return ProfileView(
        id=identity.id,
        email=identity.email,
        name=row.name if row else "",
        birthday=row.birthday if row else None,
    )


@router.post("/auth/signup", status_code=204)
def signup(payload: SignupInput, auth: AuthClient) -> None:
    auth.signup(payload.email.lower(), payload.password.get_secret_value())


@router.post("/auth/resend", status_code=204)
def resend(payload: EmailInput, auth: AuthClient) -> None:
    auth.resend(payload.email.lower())


@router.post("/auth/verify")
def verify(payload: VerifyInput, auth: AuthClient, response: Response) -> AuthSession:
    response.headers["Cache-Control"] = "no-store"
    return auth.verify(payload.email.lower(), payload.code)


@router.patch("/me/profile")
def edit_profile(payload: ProfileInput, db: Db, identity: Verified) -> ProfileView:
    values = payload.model_dump()
    insert = postgres_insert if db.get_bind().dialect.name == "postgresql" else sqlite_insert
    db.execute(
        insert(Profile)
        .values(user_id=identity.id, **values)
        .on_conflict_do_update(index_elements=[Profile.user_id], set_=values)
    )
    db.commit()
    return profile_view(db, identity)
