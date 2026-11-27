from typing import List
from sqlmodel import Session, select

from ..models import CoachNote
from ..exceptions import NotFoundError, PermissionDeniedError, ValidationError


def list_notes(db: Session, user_id: int) -> List[CoachNote]:
    stmt = select(CoachNote).where(CoachNote.user_id == user_id).order_by(CoachNote.created_at)
    return list(db.exec(stmt).all())


def add_note(db: Session, user_id: int, text: str) -> CoachNote:
    text = (text or "").strip()
    if not text:
        raise ValidationError("la nota no puede estar vacia")
    if len(text) > 2000:
        raise ValidationError("nota muy larga (max 2000)")
    n = CoachNote(user_id=user_id, text=text)
    db.add(n)
    db.commit()
    db.refresh(n)
    return n


def delete_note(db: Session, note_id: int, user_id: int) -> None:
    n = db.get(CoachNote, note_id)
    if not n:
        raise NotFoundError(f"nota {note_id} no encontrada")
    if n.user_id != user_id:
        raise PermissionDeniedError("nota no pertenece al user")
    db.delete(n)
    db.commit()
