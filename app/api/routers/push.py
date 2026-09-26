import asyncio

from fastapi import APIRouter, status
from pydantic import BaseModel, Field

from ... import crud, push
from ...exceptions import ValidationError
from ..deps import DbDep, CurrentUser

router = APIRouter(prefix="/push", tags=["push"])


class SubscriptionKeys(BaseModel):
    p256dh: str = Field(max_length=255)
    auth: str = Field(max_length=255)


class SubscriptionIn(BaseModel):
    endpoint: str = Field(max_length=1024)
    keys: SubscriptionKeys


class EndpointIn(BaseModel):
    endpoint: str = Field(max_length=1024)


class RestIn(BaseModel):
    endpoint: str = Field(max_length=1024)
    seconds: int = Field(ge=1, le=1800)


def _require_enabled():
    if not push.enabled():
        raise ValidationError("avisos push no configurados en el servidor")


@router.get("/public-key")
def public_key():
    _require_enabled()
    return {"key": push.VAPID_PUBLIC_KEY}


@router.post("/subscriptions", status_code=status.HTTP_204_NO_CONTENT)
def subscribe(payload: SubscriptionIn, db: DbDep, user: CurrentUser):
    _require_enabled()
    crud.push.upsert_subscription(db, user.id, payload.endpoint, payload.keys.p256dh, payload.keys.auth)


@router.delete("/subscriptions", status_code=status.HTTP_204_NO_CONTENT)
def unsubscribe(payload: EndpointIn, db: DbDep, user: CurrentUser):
    crud.push.delete_subscription(db, payload.endpoint, user.id)


@router.post("/test", status_code=status.HTTP_204_NO_CONTENT)
async def test_push(payload: EndpointIn, db: DbDep, user: CurrentUser):
    _require_enabled()
    sub = crud.push.get_user_subscription(db, user.id, payload.endpoint)
    ok = await asyncio.to_thread(push.send, sub, {
        "title": "GymBro", "body": "Así te va a llegar el aviso de fin de descanso.", "tag": "test", "url": "/",
    })
    if not ok:
        raise ValidationError("no se pudo enviar el aviso de prueba")


# El cliente manda los segundos que faltan (no la hora de fin) para no
# depender de que el reloj del celu y el del server coincidan.
@router.post("/rest", status_code=status.HTTP_204_NO_CONTENT)
async def schedule_rest(payload: RestIn, db: DbDep, user: CurrentUser):
    _require_enabled()
    crud.push.get_user_subscription(db, user.id, payload.endpoint)  # valida que sea suyo
    push.schedule_rest(user.id, payload.endpoint, payload.seconds)


@router.delete("/rest", status_code=status.HTTP_204_NO_CONTENT)
async def cancel_rest(user: CurrentUser):
    push.cancel_rest(user.id)
