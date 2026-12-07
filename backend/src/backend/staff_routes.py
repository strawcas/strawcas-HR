from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, EmailStr, StringConstraints

from backend.dependencies import Admin, AuthClient, Db, Staff
from backend.staff import change_member, history, invite, members, organization, update_organization
from backend.staff_models import Role
from backend.supabase_auth import publishable

router = APIRouter(prefix="/api")
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]


class OrganizationInput(BaseModel):
    name: Name


class OrganizationView(OrganizationInput):
    model_config = ConfigDict(from_attributes=True)
    id: str


class MemberView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    email: str
    role: Role
    state: str


class Me(BaseModel):
    member: MemberView
    organization: OrganizationView


class RoleInput(BaseModel):
    role: Role


class InvitationInput(RoleInput):
    email: EmailStr


class EventView(BaseModel):
    id: str
    action: str
    entity_type: str
    entity_id: str
    actor_id: str | None
    actor: str | None
    created_at: datetime
    details: dict[str, str]


def events(
    db: Db, org: str, entity: str | None = None, limit: int | None = None
) -> list[EventView]:
    return [
        EventView(
            id=row.id,
            action=row.action,
            entity_type=row.entity_type,
            entity_id=row.entity_id,
            actor_id=row.actor_id,
            actor=email,
            created_at=row.created_at,
            details=row.details,
        )
        for row, email in history(db, org, entity, limit)
    ]


@router.get("/auth/config")
def auth_config(request: Request) -> dict[str, str]:
    settings = request.app.state.settings
    return {"url": settings.supabase_url, "key": publishable(settings.supabase_publishable_key)}


@router.get("/me", response_model=Me)
def me(db: Db, member: Staff):
    return {"member": member, "organization": organization(db, member.organization_id)}


@router.get("/settings/staff", response_model=list[MemberView])
def list_staff(db: Db, actor: Admin):
    return members(db, actor.organization_id)


@router.post("/settings/staff", status_code=201, response_model=MemberView)
def invite_staff(payload: InvitationInput, db: Db, actor: Admin, auth: AuthClient):
    return invite(db, auth, actor.organization_id, payload.email.lower(), payload.role, actor.id)


@router.patch("/settings/staff/{member_id}", response_model=MemberView)
def update_staff(member_id: str, payload: RoleInput, db: Db, actor: Admin):
    return change_member(db, actor, member_id, payload.role)


@router.delete("/settings/staff/{member_id}", response_model=MemberView)
def revoke_staff(member_id: str, db: Db, actor: Admin):
    return change_member(db, actor, member_id, None)


@router.patch("/settings/organization", response_model=OrganizationView)
def set_organization(payload: OrganizationInput, db: Db, actor: Admin):
    return update_organization(db, actor, payload.name)


@router.get("/settings/activity", response_model=list[EventView])
def organization_activity(db: Db, actor: Admin):
    return [
        event
        for event in events(db, actor.organization_id)
        if event.entity_type in ("staff", "organization")
    ]
