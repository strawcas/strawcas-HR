from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import ColumnElement, select, update

from backend.account_routes import ProfileView, profile_view
from backend.audit import Audit
from backend.db import utcnow
from backend.dependencies import Admin, Db, Staff, Verified
from backend.recruitment_access import viewer_scope
from backend.staff import (
    change_member,
    create_organization,
    decide_join,
    history,
    issue_code,
    members,
    membership,
    organization,
    request_join,
    revoke_code,
    set_recruiters,
    update_organization,
)
from backend.staff_models import JoinCode, JoinRequest, Profile, Role, ViewerRecruiter
from backend.subscriptions import GRACE, Plan, SubscriptionState, subscription_state
from backend.supabase_auth import publishable

router = APIRouter(prefix="/api")
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]


class OrganizationInput(BaseModel):
    name: Name


class OrganizationView(OrganizationInput):
    model_config = ConfigDict(from_attributes=True)
    id: str
    management_id: str | None


class MemberView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    email: str
    role: Role | None
    state: str
    name: str | None = None
    recruiter_ids: list[str] = Field(default_factory=list)


class JoinCodeView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    expires_at: datetime
    revoked_at: datetime | None


class IssuedCode(JoinCodeView):
    code: str


class JoinStatus(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    state: str
    requested_at: datetime


class Requester(JoinStatus):
    name: str
    email: str


class SubscriptionView(BaseModel):
    plan: Plan | None
    state: SubscriptionState
    expires_at: datetime | None
    locked_at: datetime | None


class Me(BaseModel):
    profile: ProfileView
    member: MemberView | None
    organization: OrganizationView | None
    join_requests: list[JoinStatus]
    subscription: SubscriptionView | None
    server_time: datetime


class RoleInput(BaseModel):
    role: Role | None


class MemberStateInput(BaseModel):
    state: Literal["active", "suspended"]


class CodeInput(BaseModel):
    code: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)]


class RecruiterScope(BaseModel):
    recruiter_ids: list[str] = Field(max_length=10)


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
    db: Db,
    org: str,
    entity: str | None = None,
    limit: int | None = None,
    *,
    scope: ColumnElement[bool] | None = None,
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
        for row, email in history(db, org, entity, limit, scope=scope)
    ]


@router.get("/auth/config")
def auth_config(request: Request) -> dict[str, str]:
    settings = request.app.state.settings
    return {"url": settings.supabase_url, "key": publishable(settings.supabase_publishable_key)}


@router.get("/me", response_model=Me)
def me(db: Db, identity: Verified):
    member = membership(db, identity.id)
    # Provider-confirmed email changes preserve the account and affiliation.
    if member and member.email != identity.email:
        member.email = identity.email
        db.commit()
    if not member:
        db.execute(
            update(JoinRequest)
            .where(
                JoinRequest.user_id == identity.id,
                JoinRequest.state == "pending",
                JoinRequest.email != identity.email,
            )
            .values(email=identity.email)
        )
        db.commit()
    org = organization(db, member.organization_id) if member and member.state == "active" else None
    now = utcnow()
    subscription = None
    if org is not None:
        expires = org.subscription_expires_at
        subscription = SubscriptionView(
            plan=Plan(org.subscription_plan) if org.subscription_plan else None,
            state=subscription_state(org, now),
            expires_at=expires,
            locked_at=expires + GRACE if expires else None,
        )
    member_view = MemberView.model_validate(member) if member else None
    if member_view and member and member.role == Role.VIEWER:
        member_view.recruiter_ids = sorted(db.scalars(viewer_scope(member)))
    return {
        "profile": profile_view(db, identity),
        "member": member_view,
        "organization": org,
        "subscription": subscription,
        "server_time": now,
        "join_requests": list(
            db.scalars(
                select(JoinRequest)
                .where(JoinRequest.user_id == identity.id)
                .order_by(JoinRequest.requested_at.desc())
            )
        ),
    }


@router.post("/organizations", status_code=201, response_model=OrganizationView)
def create(payload: OrganizationInput, db: Db, identity: Verified):
    return create_organization(db, identity, payload.name)


@router.post("/join-requests", status_code=201, response_model=JoinStatus)
def join(payload: CodeInput, db: Db, identity: Verified):
    return request_join(db, identity, payload.code)


@router.get("/settings/staff", response_model=list[MemberView])
def list_staff(db: Db, actor: Staff):
    rows = members(db, actor.organization_id)
    selected: dict[str, list[str]] = {}
    if actor.role == Role.ADMIN:
        viewer_ids = [member.id for member, _ in rows if member.role == Role.VIEWER]
        for viewer, recruiter in db.execute(
            select(ViewerRecruiter.viewer_id, ViewerRecruiter.recruiter_id).where(
                ViewerRecruiter.viewer_id.in_(viewer_ids)
            )
        ):
            selected.setdefault(viewer, []).append(recruiter)
    return [
        MemberView.model_validate(member).model_copy(
            update={
                "name": name,
                "recruiter_ids": selected.get(member.id, []),
            }
        )
        for member, name in rows
    ]


@router.get("/settings/join-codes", response_model=list[JoinCodeView])
def codes(db: Db, actor: Admin):
    return list(
        db.scalars(
            select(JoinCode)
            .where(
                JoinCode.organization_id == actor.organization_id,
                JoinCode.revoked_at.is_(None),
                JoinCode.expires_at > utcnow(),
            )
            .order_by(JoinCode.expires_at.desc())
        )
    )


@router.post("/settings/join-codes", status_code=201)
def generate_code(db: Db, actor: Admin) -> IssuedCode:
    row, code = issue_code(db, actor)
    return IssuedCode(id=row.id, code=code, expires_at=row.expires_at, revoked_at=row.revoked_at)


@router.delete("/settings/join-codes/{code_id}", response_model=JoinCodeView)
def remove_code(code_id: str, db: Db, actor: Admin):
    return revoke_code(db, actor, code_id)


@router.get("/settings/join-requests", response_model=list[Requester])
def requests(db: Db, actor: Admin):
    rows = db.execute(
        select(JoinRequest, Profile.name)
        .join(Profile, Profile.user_id == JoinRequest.user_id)
        .where(
            JoinRequest.organization_id == actor.organization_id,
            JoinRequest.state == "pending",
        )
        .order_by(JoinRequest.requested_at)
    ).all()
    return [
        Requester(
            id=row.id, name=name, email=row.email, state=row.state, requested_at=row.requested_at
        )
        for row, name in rows
    ]


@router.post("/settings/join-requests/{request_id}/{decision}", status_code=204)
def review(request_id: str, decision: Literal["approved", "declined"], db: Db, actor: Admin):
    decide_join(db, actor, request_id, decision)


@router.patch("/settings/staff/{member_id}", response_model=MemberView)
def update_staff(member_id: str, payload: RoleInput, db: Db, actor: Admin):
    return change_member(db, actor, member_id, payload.role)


@router.patch("/settings/staff/{member_id}/state", response_model=MemberView)
def update_state(member_id: str, payload: MemberStateInput, db: Db, actor: Admin):
    return change_member(db, actor, member_id, None, payload.state)


@router.put("/settings/staff/{member_id}/recruiters", status_code=204)
def update_scope(member_id: str, payload: RecruiterScope, db: Db, actor: Admin):
    set_recruiters(db, actor, member_id, payload.recruiter_ids)


@router.delete("/settings/staff/{member_id}", response_model=MemberView)
def revoke_staff(member_id: str, db: Db, actor: Admin):
    return change_member(db, actor, member_id, None, "removed")


@router.patch("/settings/organization", response_model=OrganizationView)
def set_organization(payload: OrganizationInput, db: Db, actor: Admin):
    return update_organization(db, actor, payload.name)


@router.get("/settings/activity", response_model=list[EventView])
def organization_activity(db: Db, actor: Admin):
    return events(db, actor.organization_id, scope=Audit.entity_type.in_(("staff", "organization")))
