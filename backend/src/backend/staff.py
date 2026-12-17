from datetime import timedelta
from hashlib import sha256
from secrets import token_urlsafe

from sqlalchemy import ColumnElement, delete, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.audit import Audit, record
from backend.db import utcnow
from backend.errors import Problem, conflict, missing
from backend.staff_models import (
    JoinCode,
    JoinRequest,
    Membership,
    Organization,
    Profile,
    Role,
    ViewerRecruiter,
)
from backend.supabase_auth import Identity

MEMBER_LIMIT = 11


def organization(db: Session, org_id: str, *, lock: bool = False) -> Organization:
    query = (
        select(Organization)
        .where(Organization.id == org_id)
        .execution_options(populate_existing=True)
    )
    if lock:
        query = query.with_for_update()
    org = db.scalar(query)
    if org is None:
        raise missing()
    return org


def authorize(db: Session, identity: Identity) -> Membership:
    member = membership(db, identity.id)
    if member is None or member.state != "active":
        raise Problem(403, "An active staff membership is required.")
    return member


def membership(db: Session, user_id: str) -> Membership | None:
    return db.scalar(select(Membership).where(Membership.user_id == user_id))


def require_unaffiliated(db: Session, user_id: str) -> None:
    if membership(db, user_id):
        raise conflict("This account already belongs to an organization.")


def create_organization(db: Session, identity: Identity, name: str) -> Organization:
    require_unaffiliated(db, identity.id)
    org = Organization(name=name)
    db.add(org)
    db.flush()
    try:
        manager = add_membership(db, org.id, identity.id, identity.email, Role.ADMIN)
        org.management_id = manager.id
        record(db, org.id, manager.id, "organization.created", "organization", org.id)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise conflict("This account already belongs to an organization.") from None
    return org


def add_membership(db: Session, org: str, user: str, email: str, role: Role | None) -> Membership:
    row = Membership(organization_id=org, email=email, role=role, state="active", user_id=user)
    db.add(row)
    db.flush()
    return row


def members(db: Session, org_id: str):
    return db.execute(
        select(Membership, Profile.name)
        .outerjoin(Profile, Profile.user_id == Membership.user_id)
        .where(Membership.organization_id == org_id, Membership.state.in_(("active", "suspended")))
        .order_by(Membership.email)
    ).all()


def code_digest(code: str) -> str:
    return sha256(code.encode()).hexdigest()


def issue_code(db: Session, actor: Membership) -> tuple[JoinCode, str]:
    org = lock_admin(db, actor.organization_id, actor.id)
    code = token_urlsafe(24)
    row = JoinCode(
        organization_id=org.id, digest=code_digest(code), expires_at=utcnow() + timedelta(days=1)
    )
    db.add(row)
    db.flush()
    record(db, org.id, actor.id, "staff.join_code_created", "staff", row.id)
    db.commit()
    return row, code


def revoke_code(db: Session, actor: Membership, code_id: str) -> JoinCode:
    org = lock_admin(db, actor.organization_id, actor.id)
    row = db.scalar(
        select(JoinCode).where(JoinCode.id == code_id, JoinCode.organization_id == org.id)
    )
    if row is None:
        raise missing()
    if row.revoked_at is None:
        row.revoked_at = utcnow()
        record(db, org.id, actor.id, "staff.join_code_revoked", "staff", row.id)
    db.commit()
    return row


def request_join(db: Session, identity: Identity, code: str) -> JoinRequest:
    digest = code_digest(code)
    org = db.scalar(select(JoinCode.organization_id).where(JoinCode.digest == digest))
    if org is None:
        raise missing()
    organization(db, org, lock=True)
    row = db.scalars(select(JoinCode).where(JoinCode.digest == digest)).one()
    now = utcnow()
    if row.revoked_at is not None or row.expires_at <= now:
        raise missing()
    require_unaffiliated(db, identity.id)
    profile = db.get(Profile, identity.id)
    if profile is None or not profile.name:
        raise Problem(422, "Enter your name in your profile before requesting to join.")
    pending = db.scalar(
        select(JoinRequest).where(
            JoinRequest.organization_id == org,
            JoinRequest.user_id == identity.id,
            JoinRequest.state == "pending",
        )
    )
    if pending is None:
        pending = JoinRequest(organization_id=org, user_id=identity.id, email=identity.email)
        db.add(pending)
    else:
        pending.email = identity.email
    db.commit()
    return pending


def latest_requests(db: Session, user_id: str) -> list[JoinRequest]:
    requests = db.scalars(
        select(JoinRequest)
        .where(JoinRequest.user_id == user_id)
        .order_by(JoinRequest.requested_at.desc(), JoinRequest.id.desc())
    )
    latest: dict[str, JoinRequest] = {}
    for request in requests:
        latest.setdefault(request.organization_id, request)
    return list(latest.values())


def decide_join(db: Session, actor: Membership, request_id: str, decision: str) -> None:
    org = lock_admin(db, actor.organization_id, actor.id)
    row = db.scalar(
        select(JoinRequest).where(
            JoinRequest.id == request_id, JoinRequest.organization_id == org.id
        )
    )
    if row is None:
        raise missing()
    if row.state == decision:
        return
    if row.state != "pending":
        raise conflict("This request already has a decision.")
    if decision == "approved":
        require_unaffiliated(db, row.user_id)
        count = db.scalar(
            select(func.count())
            .select_from(Membership)
            .where(
                Membership.organization_id == org.id,
                Membership.state.in_(("active", "suspended")),
            )
        )
        if count is not None and count >= MEMBER_LIMIT:
            raise conflict("The organization has reached its member limit.")
        try:
            add_membership(db, org.id, row.user_id, row.email, None)
        except IntegrityError:
            db.rollback()
            raise conflict("This account already belongs to an organization.") from None
    row.state = decision
    record(db, org.id, actor.id, f"staff.join_{decision}", "staff", row.id)
    db.commit()


def lock_admin(db: Session, org: str, actor_id: str) -> Organization:
    row = organization(db, org, lock=True)
    actor = db.get(Membership, actor_id, populate_existing=True)
    if (
        actor is None
        or actor.organization_id != org
        or actor.role != Role.ADMIN
        or actor.state != "active"
    ):
        raise Problem(403, "Organization admin access is required.")
    return row


def change_member(
    db: Session,
    actor: Membership,
    member_id: str,
    role: Role | None,
    state: str | None = None,
) -> Membership:
    org = actor.organization_id
    workspace = lock_admin(db, org, actor.id)
    row = target_member(db, org, member_id)
    if row.id == workspace.management_id:
        raise Problem(403, "The management membership is protected.")
    if (row.role == Role.ADMIN or role == Role.ADMIN) and actor.id != workspace.management_id:
        raise Problem(403, "Only the management account can change an Admin membership.")
    if state is not None:
        row.state = state
        if state == "removed":
            row.user_id = None
        record(db, org, actor.id, f"staff.{state}", "staff", row.id)
    elif row.role != role:
        old = row.role or ""
        row.role = role
        record(
            db, org, actor.id, "staff.role_changed", "staff", row.id, previous=old, role=role or ""
        )
    if row.state != "active" or row.role not in (Role.RECRUITER, Role.VIEWER):
        db.execute(
            delete(ViewerRecruiter).where(
                or_(ViewerRecruiter.viewer_id == row.id, ViewerRecruiter.recruiter_id == row.id)
            )
        )
    elif row.role == Role.RECRUITER:
        db.execute(delete(ViewerRecruiter).where(ViewerRecruiter.viewer_id == row.id))
    else:
        db.execute(delete(ViewerRecruiter).where(ViewerRecruiter.recruiter_id == row.id))
    db.commit()
    return row


def target_member(db: Session, org: str, member_id: str) -> Membership:
    row = db.get(Membership, member_id, populate_existing=True)
    if row is None or row.organization_id != org or row.state not in ("active", "suspended"):
        raise missing()
    return row


def set_recruiters(
    db: Session, actor: Membership, member_id: str, recruiter_ids: list[str]
) -> None:
    org = lock_admin(db, actor.organization_id, actor.id)
    viewer = target_member(db, org.id, member_id)
    if viewer.role != Role.VIEWER or viewer.state != "active":
        raise Problem(422, "Select an active Viewer.")
    ids = set(recruiter_ids)
    valid = set(
        db.scalars(
            select(Membership.id).where(
                Membership.id.in_(ids),
                Membership.organization_id == org.id,
                Membership.state == "active",
                Membership.role == Role.RECRUITER,
            )
        )
    )
    if valid != ids:
        raise Problem(422, "Select active Recruiters from this organization.")
    db.execute(delete(ViewerRecruiter).where(ViewerRecruiter.viewer_id == viewer.id))
    db.add_all(ViewerRecruiter(viewer_id=viewer.id, recruiter_id=recruiter) for recruiter in ids)
    record(db, org.id, actor.id, "staff.viewer_scope_changed", "staff", viewer.id)
    db.commit()


def update_organization(db: Session, actor: Membership, name: str) -> Organization:
    row = lock_admin(db, actor.organization_id, actor.id)
    row.name = name
    record(db, row.id, actor.id, "organization.updated", "organization", row.id)
    db.commit()
    return row


def history(
    db: Session,
    org: str,
    entity_id: str | None = None,
    limit: int | None = None,
    *,
    scope: ColumnElement[bool] | None = None,
):
    query = select(Audit, Membership.email).outerjoin(Membership, Audit.actor_id == Membership.id)
    query = query.where(Audit.organization_id == org)
    if entity_id is not None:
        query = query.where(Audit.entity_id == entity_id)
    if scope is not None:
        query = query.where(scope)
    return db.execute(query.order_by(Audit.created_at.desc(), Audit.id.desc()).limit(limit)).all()
