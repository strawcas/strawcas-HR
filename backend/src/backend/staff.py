from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.audit import Audit, new_id, record
from backend.errors import Problem, conflict, missing
from backend.staff_models import Membership, Organization, Role
from backend.supabase_auth import Auth, Identity


def organization(db: Session, org_id: str, *, lock: bool = False) -> Organization:
    query = select(Organization).where(Organization.id == org_id)
    org = db.scalar(query.with_for_update() if lock else query)
    if org is None:
        raise missing()
    return org


def authorize(db: Session, identity: Identity) -> Membership:
    member = db.scalar(select(Membership).where(Membership.user_id == identity.id))
    if member is not None and member.state == "active":
        return member

    candidate = db.scalar(
        select(Membership).where(
            Membership.provider_id == identity.id,
            Membership.email == identity.email,
            Membership.state == "invited",
        )
    )
    if candidate is None:
        raise Problem(403, "An active staff invitation or membership is required.")
    organization(db, candidate.organization_id, lock=True)
    db.refresh(candidate)
    if candidate.state == "active" and candidate.user_id == identity.id:
        return candidate
    if candidate.state != "invited" or candidate.provider_id != identity.id:
        raise Problem(403, "An active staff membership is required.")
    candidate.state = "active"
    candidate.user_id = identity.id
    record(db, candidate.organization_id, candidate.id, "staff.accepted", "staff", candidate.id)
    try:
        db.commit()
    except IntegrityError:
        raise conflict("This staff account cannot be assigned to the organization.") from None
    return candidate


def members(db: Session, org_id: str) -> list[Membership]:
    return list(
        db.scalars(
            select(Membership)
            .where(Membership.organization_id == org_id)
            .order_by(Membership.email)
        )
    )


def invite(
    db: Session,
    auth: Auth,
    org_id: str,
    email: str,
    role: Role,
    actor_id: str | None,
) -> Membership:
    lock_admin(db, org_id, actor_id)
    row = db.scalar(
        select(Membership).where(
            Membership.organization_id == org_id,
            Membership.email == email,
        )
    )
    if row is None:
        row = Membership(organization_id=org_id, email=email, role=role, invite_nonce=new_id())
        db.add(row)
        db.commit()
    elif row.state == "revoked":
        raise conflict("This staff account has been revoked.")

    row_id = row.id
    lock_admin(db, org_id, actor_id)
    db.refresh(row)
    if row.state == "revoked":
        raise conflict("This staff account has been revoked.")
    if not row.provider_id and row.invite_nonce:
        row.provider_id = auth.invite(row.email, row.invite_nonce)
        record(db, org_id, actor_id, "staff.invited", "staff", row_id, role=row.role)
    try:
        db.commit()
    except IntegrityError:
        raise conflict("This staff account cannot be assigned to the organization.") from None
    return row


def lock_admin(db: Session, org: str, actor_id: str | None) -> Organization:
    row = organization(db, org, lock=True)
    if actor_id is not None:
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
) -> Membership:
    org = actor.organization_id
    lock_admin(db, org, actor.id)
    row = db.scalar(
        select(Membership).where(
            Membership.organization_id == org,
            Membership.id == member_id,
        )
    )
    if row is None:
        raise missing()
    if row.state == "revoked":
        raise conflict("This staff account has already been revoked.")
    if row.state == "active" and row.role == Role.ADMIN and role != Role.ADMIN:
        admins = db.scalar(
            select(func.count())
            .select_from(Membership)
            .where(
                Membership.organization_id == org,
                Membership.role == Role.ADMIN,
                Membership.state == "active",
            )
        )
        if admins == 1:
            raise conflict("The organization must retain an active admin.")
    if role is None:
        row.state = "revoked"
        record(db, org, actor.id, "staff.revoked", "staff", row.id)
    elif row.role != role:
        old = row.role
        row.role = role
        record(db, org, actor.id, "staff.role_changed", "staff", row.id, previous=old, role=role)
    db.commit()
    return row


def update_organization(db: Session, actor: Membership, name: str) -> Organization:
    row = lock_admin(db, actor.organization_id, actor.id)
    row.name = name
    record(db, row.id, actor.id, "organization.updated", "organization", row.id)
    db.commit()
    return row


def history(db: Session, org: str, entity_id: str | None = None, limit: int | None = None):
    query = select(Audit, Membership.email).outerjoin(Membership, Audit.actor_id == Membership.id)
    query = query.where(Audit.organization_id == org)
    if entity_id is not None:
        query = query.where(Audit.entity_id == entity_id)
    return db.execute(query.order_by(Audit.created_at.desc(), Audit.id.desc()).limit(limit)).all()
