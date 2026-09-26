from typing import List, Optional
from sqlmodel import Session, select

from ..models import PushSubscription
from ..exceptions import NotFoundError


def upsert_subscription(db: Session, user_id: int, endpoint: str, p256dh: str, auth: str) -> PushSubscription:
    """Registra el dispositivo. El endpoint es unico por navegador: si ya
    existia (p.ej. otro usuario logueado antes en el mismo celu) se reasigna."""
    sub = db.exec(select(PushSubscription).where(PushSubscription.endpoint == endpoint)).first()
    if sub is None:
        sub = PushSubscription(user_id=user_id, endpoint=endpoint, p256dh=p256dh, auth=auth)
    else:
        sub.user_id, sub.p256dh, sub.auth = user_id, p256dh, auth
    db.add(sub)
    db.commit()
    db.refresh(sub)
    return sub


def get_user_subscription(db: Session, user_id: int, endpoint: str) -> PushSubscription:
    sub = db.exec(
        select(PushSubscription)
        .where(PushSubscription.endpoint == endpoint, PushSubscription.user_id == user_id)
    ).first()
    if sub is None:
        raise NotFoundError("dispositivo no registrado para avisos")
    return sub


def list_user_subscriptions(db: Session, user_id: int) -> List[PushSubscription]:
    return list(db.exec(select(PushSubscription).where(PushSubscription.user_id == user_id)).all())


def delete_subscription(db: Session, endpoint: str, user_id: Optional[int] = None) -> None:
    stmt = select(PushSubscription).where(PushSubscription.endpoint == endpoint)
    if user_id is not None:
        stmt = stmt.where(PushSubscription.user_id == user_id)
    sub = db.exec(stmt).first()
    if sub:
        db.delete(sub)
        db.commit()
