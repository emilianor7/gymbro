"""Envio de Web Push y timer del aviso de fin de descanso.

El timer vive en memoria del proceso (un asyncio.Task por usuario): si el
servicio se reinicia en medio de un descanso ese aviso se pierde, lo cual
es aceptable para timers de pocos minutos.
"""
import asyncio
import json
import logging
from typing import Dict

from sqlmodel import Session

from .config import VAPID_PRIVATE_KEY, VAPID_PUBLIC_KEY, VAPID_SUB
from .database import engine
from .models import PushSubscription
from . import crud

log = logging.getLogger("gymbro.push")

try:
    from pywebpush import webpush, WebPushException
except ImportError:  # sin la dependencia, los avisos quedan deshabilitados
    webpush = None

REST_PAYLOAD = {
    "title": "Descanso terminado",
    "body": "¡A la próxima serie! 💪",
    "tag": "rest",
    "url": "/",
}

_rest_tasks: Dict[int, asyncio.Task] = {}


def enabled() -> bool:
    return webpush is not None and bool(VAPID_PRIVATE_KEY and VAPID_PUBLIC_KEY)


def send(sub: PushSubscription, payload: dict, ttl: int = 60) -> bool:
    """Envia un push (bloqueante). Borra la suscripcion si el servicio de
    push dice que ya no existe. TTL corto: un aviso de descanso viejo no sirve."""
    try:
        webpush(
            subscription_info={"endpoint": sub.endpoint, "keys": {"p256dh": sub.p256dh, "auth": sub.auth}},
            data=json.dumps(payload),
            vapid_private_key=VAPID_PRIVATE_KEY,
            vapid_claims={"sub": VAPID_SUB},
            ttl=ttl,
            headers={"Urgency": "high"},
            timeout=10,
        )
        return True
    except WebPushException as e:
        status = e.response.status_code if e.response is not None else None
        if status in (404, 410):
            with Session(engine) as db:
                crud.push.delete_subscription(db, sub.endpoint)
            log.info("suscripcion push vencida, borrada")
        else:
            log.warning("fallo el push (%s): %s", status, e)
        return False
    except Exception as e:  # red caida, timeout, etc.
        log.warning("fallo el push: %s", e)
        return False


async def _fire_rest(user_id: int, endpoint: str, seconds: int) -> None:
    try:
        await asyncio.sleep(seconds)
        with Session(engine) as db:
            try:
                sub = crud.push.get_user_subscription(db, user_id, endpoint)
            except Exception:
                return
            db.expunge(sub)
        await asyncio.to_thread(send, sub, REST_PAYLOAD)
    finally:
        if _rest_tasks.get(user_id) is asyncio.current_task():
            del _rest_tasks[user_id]


def schedule_rest(user_id: int, endpoint: str, seconds: int) -> None:
    """Programa (o reprograma) el aviso de fin de descanso del usuario."""
    cancel_rest(user_id)
    _rest_tasks[user_id] = asyncio.get_running_loop().create_task(_fire_rest(user_id, endpoint, seconds))


def cancel_rest(user_id: int) -> None:
    task = _rest_tasks.pop(user_id, None)
    if task:
        task.cancel()
