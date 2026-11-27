"""
Servidor MCP de GymBro: expone rutinas, sesiones e historial como tools
para que Claude funcione como personal trainer sobre los datos reales.

Todo pasa por app/crud/* (mismas validaciones y permisos que la API REST).
El usuario sale del token OAuth (AccessToken.subject = user_id).
"""
import functools
from datetime import datetime, timedelta, timezone
from typing import Literal, Optional
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field
from sqlmodel import Session, select

from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.auth.settings import AuthSettings, ClientRegistrationOptions, RevocationOptions
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from .. import crud
from ..config import APP_TZ, PUBLIC_URL
from ..database import engine
from ..enums import Equipment, MuscleGroup, SetType
from ..exceptions import DomainError, PermissionDeniedError, ValidationError
from ..models import (
    Routine,
    RoutineExercise,
    SessionExercise,
    SessionSet,
    User,
    WorkoutSession,
)
from .oauth import provider

try:
    TZ = ZoneInfo(APP_TZ)
except Exception:  # tzdata ausente
    TZ = timezone(timedelta(hours=-3))

INSTRUCTIONS = """\
Sos el personal trainer del usuario y trabajas sobre su app GymBro (rutinas, sesiones, historial real).
- Al arrancar una conversacion llama a `resumen` (trae rutinas, ultimas sesiones, sesion activa y tus notas de coach).
- Las notas de coach son tu memoria entre conversaciones: guarda ahi objetivos, lesiones, preferencias
  y decisiones de programacion con `guardar_nota_coach`. No guardes datos que ya estan en la DB (series, pesos).
- Para modificar una rutina primero `ver_rutina` para obtener los item_id; despues usa las tools de edicion.
- `modificar_ejercicio_rutina` reemplaza la lista completa de series: pasa todas las series que deben quedar.
- Los pesos estan en la unidad del usuario (campo `unidad` en `resumen`).
- Antes de borrar algo (rutina, ejercicio, nota) confirma con el usuario.
- Para dar feedback de progreso usa `historial_ejercicio` y `analizar_progresion`, no inventes numeros.
- Durante un entrenamiento en vivo: `sesion_activa` muestra los set_id; `registrar_serie` marca cada serie hecha.
"""


def build_server() -> MCPServer:
    mcp = MCPServer(
        name="gymbro",
        title="GymBro Coach",
        instructions=INSTRUCTIONS,
        version="1.0.0",
        auth_server_provider=provider,
        auth=AuthSettings(
            issuer_url=PUBLIC_URL,
            resource_server_url=f"{PUBLIC_URL}/mcp",
            validate_token_resource=False,
            client_registration_options=ClientRegistrationOptions(enabled=True),
            revocation_options=RevocationOptions(enabled=True),
        ),
    )
    _register_tools(mcp)
    return mcp


# ============================================================
# helpers
# ============================================================
def _user_id() -> int:
    tok = get_access_token()
    if tok is None or not tok.subject:
        raise PermissionDeniedError("sin autenticacion")
    return int(tok.subject)


def _db() -> Session:
    return Session(engine)


def _fmt(dt: Optional[datetime]) -> Optional[str]:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(TZ).strftime("%Y-%m-%d %H:%M")


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _e1rm(kg: Optional[float], reps: Optional[int]) -> Optional[float]:
    """1RM estimado (Epley). Solo tiene sentido hasta ~12 reps."""
    if not kg or not reps or reps > 12:
        return None
    return round(kg * (1 + reps / 30), 1)


def _routine_out(r: Routine) -> dict:
    return {
        "rutina_id": r.id,
        "titulo": r.title,
        "notas": r.notes,
        "carpeta_id": r.folder_id,
        "actualizada": _fmt(r.updated_at),
        "ejercicios": [
            {
                "item_id": re.id,
                "orden": re.order_index + 1,
                "ejercicio_id": re.exercise_id,
                "ejercicio": re.exercise.name,
                "musculo": re.exercise.primary_muscle.value if re.exercise.primary_muscle else None,
                "descanso_seg": re.rest_seconds,
                "nota": re.note,
                "series": [
                    {"serie": s.set_number, "tipo": s.set_type.value, "kg": s.target_kg, "reps": s.target_reps}
                    for s in re.sets
                ],
            }
            for re in r.exercises
        ],
    }


def _session_out(ws: WorkoutSession, *, with_ids: bool = True) -> dict:
    vol = 0.0
    exercises = []
    for se in ws.exercises:
        sets = []
        for s in se.sets:
            if s.completed and s.kg and s.reps:
                vol += s.kg * s.reps
            item = {
                "serie": s.set_number,
                "tipo": s.set_type.value,
                "kg": s.kg,
                "reps": s.reps,
                "rpe": s.rpe,
                "esfuerzo": s.effort,
                "hecha": s.completed,
            }
            if with_ids:
                item["set_id"] = s.id
            sets.append(item)
        ex = {"ejercicio_id": se.exercise_id, "ejercicio": se.exercise.name, "nota": se.note, "series": sets}
        if with_ids:
            ex["item_sesion_id"] = se.id
        exercises.append(ex)

    dur = None
    if ws.finished_at:
        dur = int((_aware(ws.finished_at) - _aware(ws.started_at)).total_seconds() // 60)
    return {
        "sesion_id": ws.id,
        "titulo": ws.title,
        "rutina_id": ws.routine_id,
        "inicio": _fmt(ws.started_at),
        "fin": _fmt(ws.finished_at),
        "duracion_min": dur,
        "volumen_kg": round(vol, 1),
        "notas": ws.notes,
        "ejercicios": exercises,
    }


class SerieIn(BaseModel):
    kg: Optional[float] = Field(default=None, ge=0, description="Peso objetivo. null = sin peso (peso corporal)")
    reps: Optional[int] = Field(default=None, ge=0, description="Reps objetivo")
    tipo: SetType = Field(default=SetType.NORMAL, description="normal, warmup, dropset, failure, rest_pause")


def _sets_payload(series: list[SerieIn]) -> list[dict]:
    return [{"target_kg": s.kg, "target_reps": s.reps, "set_type": s.tipo} for s in series]


RO = ToolAnnotations(readOnlyHint=True)
WRITE = ToolAnnotations(readOnlyHint=False, destructiveHint=False)
DESTRUCTIVE = ToolAnnotations(readOnlyHint=False, destructiveHint=True)


# ============================================================
# tools
# ============================================================
def _register_tools(mcp: MCPServer) -> None:

    def tool(annotations: ToolAnnotations):
        """Como @mcp.tool pero los errores de dominio llegan a Claude con su mensaje
        (cualquier otra excepcion el SDK la oculta como 'Error executing tool')."""
        def deco(fn):
            @functools.wraps(fn)
            def wrapper(*args, **kwargs):
                try:
                    return fn(*args, **kwargs)
                except DomainError as e:
                    raise ToolError(str(e)) from e
            return mcp.tool(annotations=annotations)(wrapper)
        return deco

    # ---------------- lectura general ----------------
    @tool(RO)
    def resumen() -> dict:
        """Punto de partida: datos del usuario, notas de coach, rutinas, sesion activa,
        ultimas sesiones y frecuencia/volumen de las ultimas 4 semanas."""
        uid = _user_id()
        with _db() as db:
            user = db.get(User, uid)
            routines = crud.routines.list_routines(db, uid)
            recent = crud.sessions.list_sessions(db, uid, limit=10, only_finished=True)
            active = db.exec(
                select(WorkoutSession)
                .where(WorkoutSession.user_id == uid)
                .where(WorkoutSession.finished_at == None)  # noqa: E711
                .order_by(WorkoutSession.started_at.desc())
            ).first()

            now = datetime.now(timezone.utc)
            since = now - timedelta(weeks=4)
            rows = db.exec(
                select(WorkoutSession.started_at, SessionSet.kg, SessionSet.reps)
                .join(SessionExercise, SessionExercise.session_id == WorkoutSession.id)
                .join(SessionSet, SessionSet.session_exercise_id == SessionExercise.id)
                .where(WorkoutSession.user_id == uid)
                .where(WorkoutSession.finished_at != None)  # noqa: E711
                .where(WorkoutSession.started_at >= since)
                .where(SessionSet.completed == True)  # noqa: E712
            ).all()
            weeks: dict[int, dict] = {}
            for started, kg, reps in rows:
                if _aware(started) < since:
                    continue
                w = (now - _aware(started)).days // 7
                b = weeks.setdefault(w, {"series": 0, "volumen_kg": 0.0})
                b["series"] += 1
                b["volumen_kg"] += (kg or 0) * (reps or 0)
            all_recent = crud.sessions.list_sessions(db, uid, limit=200, only_finished=True)
            per_week = {}
            for ws in all_recent:
                w = (now - _aware(ws.started_at)).days // 7
                if w < 4:
                    per_week[w] = per_week.get(w, 0) + 1

            return {
                "usuario": user.username,
                "unidad": user.weight_unit.value,
                "hoy": now.astimezone(TZ).strftime("%Y-%m-%d %A"),
                "notas_coach": [{"nota_id": n.id, "texto": n.text, "fecha": _fmt(n.created_at)}
                                for n in crud.coach_notes.list_notes(db, uid)],
                "rutinas": [{"rutina_id": r.id, "titulo": r.title, "carpeta_id": r.folder_id} for r in routines],
                "sesion_activa": {"sesion_id": active.id, "titulo": active.title, "inicio": _fmt(active.started_at)}
                if active else None,
                "ultimas_sesiones": [
                    {"sesion_id": ws.id, "titulo": ws.title, "fecha": _fmt(ws.started_at),
                     "duracion_min": int((_aware(ws.finished_at) - _aware(ws.started_at)).total_seconds() // 60)}
                    for ws in recent
                ],
                "ultimas_4_semanas": [
                    {"hace_semanas": w, "sesiones": per_week.get(w, 0),
                     "series": weeks.get(w, {}).get("series", 0),
                     "volumen_kg": round(weeks.get(w, {}).get("volumen_kg", 0.0), 1)}
                    for w in range(4)
                ],
            }

    @tool(RO)
    def ver_rutina(rutina_id: int) -> dict:
        """Detalle de una rutina: ejercicios en orden con item_id, descanso, nota y series objetivo."""
        uid = _user_id()
        with _db() as db:
            return _routine_out(crud.routines.get_routine(db, rutina_id, uid))

    @tool(RO)
    def buscar_ejercicios(
        texto: Optional[str] = None,
        musculo: Optional[MuscleGroup] = None,
        equipo: Optional[Equipment] = None,
        limite: int = 30,
    ) -> list[dict]:
        """Busca en el catalogo (global + custom del usuario) para obtener ejercicio_id.
        `texto` busca por nombre parcial (los nombres pueden estar en ingles o espanol)."""
        uid = _user_id()
        with _db() as db:
            exs = crud.exercises.list_exercises(
                db, uid, muscle=musculo, equipment=equipo, search=texto, limit=min(limite, 100)
            )
            return [
                {"ejercicio_id": e.id, "nombre": e.name, "musculo": e.primary_muscle.value,
                 "equipo": e.equipment.value, "custom": e.is_custom}
                for e in exs
            ]

    @tool(RO)
    def historial_ejercicio(ejercicio_id: int, limite: int = 10) -> dict:
        """Ultimas sesiones finalizadas donde se hizo el ejercicio: series reales, mejor serie,
        1RM estimado por sesion y record personal."""
        uid = _user_id()
        with _db() as db:
            ex = crud.exercises.get_exercise(db, ejercicio_id, uid)
            hist = crud.sessions.history_for_exercise(db, uid, ejercicio_id, limit=min(limite, 50))
            out = []
            for se in hist:
                done = [s for s in se.sets if s.completed]
                best = max(done, key=lambda s: ((s.kg or 0), (s.reps or 0)), default=None)
                e1 = [v for v in (_e1rm(s.kg, s.reps) for s in done) if v]
                out.append({
                    "fecha": _fmt(se.session.started_at),
                    "sesion_id": se.session_id,
                    "series": [{"tipo": s.set_type.value, "kg": s.kg, "reps": s.reps, "rpe": s.rpe,
                                "esfuerzo": s.effort} for s in done],
                    "mejor_serie": {"kg": best.kg, "reps": best.reps} if best else None,
                    "e1rm_max": max(e1) if e1 else None,
                    "volumen_kg": round(sum((s.kg or 0) * (s.reps or 0) for s in done), 1),
                    "nota": se.note,
                })
            pr = crud.sessions.personal_record(db, uid, ejercicio_id)
            return {
                "ejercicio_id": ex.id,
                "ejercicio": ex.name,
                "record": {"kg": pr.kg, "reps": pr.reps} if pr else None,
                "sesiones": out,
            }

    @tool(RO)
    def analizar_progresion(rutina_id: int, sesiones: int = 6) -> list[dict]:
        """Para cada ejercicio de la rutina: serie top (mas pesada) de las ultimas sesiones vs reps objetivo.
        Marca `subir_peso` cuando las ultimas 2+ sesiones con el mismo peso llegaron a las reps objetivo
        (doble progresion) y `estancado` cuando lleva 4+ sesiones con el mismo peso sin llegar."""
        uid = _user_id()
        with _db() as db:
            r = crud.routines.get_routine(db, rutina_id, uid)
            result = []
            for re in r.exercises:
                normal = [s for s in re.sets if s.set_type != SetType.WARMUP]
                target_reps = max((s.target_reps or 0 for s in normal), default=0) or None
                hist = crud.sessions.history_for_exercise(db, uid, re.exercise_id, limit=min(sesiones, 20))
                tops = []
                for se in hist:
                    done = [s for s in se.sets if s.completed and s.set_type != SetType.WARMUP and s.kg]
                    if not done:
                        continue
                    top = max(done, key=lambda s: (s.kg, s.reps or 0))
                    tops.append({"fecha": _fmt(se.session.started_at), "kg": top.kg, "reps": top.reps})

                same = 0
                hit = 0
                if tops:
                    w = tops[0]["kg"]
                    for t in tops:
                        if t["kg"] != w:
                            break
                        same += 1
                        if target_reps and (t["reps"] or 0) >= target_reps:
                            hit += 1
                result.append({
                    "item_id": re.id,
                    "ejercicio_id": re.exercise_id,
                    "ejercicio": re.exercise.name,
                    "objetivo": [{"kg": s.target_kg, "reps": s.target_reps} for s in normal],
                    "series_top_recientes": tops,
                    "sesiones_mismo_peso": same,
                    "subir_peso": bool(target_reps) and same >= 2 and hit == same,
                    "estancado": same >= 4 and hit < same,
                })
            return result

    @tool(RO)
    def listar_sesiones(limite: int = 15, desde_dias: Optional[int] = None) -> list[dict]:
        """Sesiones finalizadas, mas recientes primero. `desde_dias` filtra a los ultimos N dias."""
        uid = _user_id()
        with _db() as db:
            items = crud.sessions.list_sessions(db, uid, limit=min(limite, 100), only_finished=True)
            if desde_dias:
                cut = datetime.now(timezone.utc) - timedelta(days=desde_dias)
                items = [ws for ws in items if _aware(ws.started_at) >= cut]
            return [
                {"sesion_id": ws.id, "titulo": ws.title, "rutina_id": ws.routine_id, "fecha": _fmt(ws.started_at),
                 "duracion_min": int((_aware(ws.finished_at) - _aware(ws.started_at)).total_seconds() // 60)}
                for ws in items
            ]

    @tool(RO)
    def ver_sesion(sesion_id: int) -> dict:
        """Detalle completo de una sesion: ejercicios y series reales (kg, reps, rpe, hecha)."""
        uid = _user_id()
        with _db() as db:
            return _session_out(crud.sessions.get_session(db, sesion_id, uid))

    @tool(RO)
    def sesion_activa() -> Optional[dict]:
        """Sesion en curso (sin finalizar) con set_id e item_sesion_id para registrar series. null si no hay."""
        uid = _user_id()
        with _db() as db:
            ws = db.exec(
                select(WorkoutSession)
                .where(WorkoutSession.user_id == uid)
                .where(WorkoutSession.finished_at == None)  # noqa: E711
                .order_by(WorkoutSession.started_at.desc())
            ).first()
            if not ws:
                return None
            return _session_out(crud.sessions.get_session(db, ws.id, uid))

    # ---------------- notas de coach ----------------
    @tool(WRITE)
    def guardar_nota_coach(texto: str) -> dict:
        """Guarda una nota persistente (objetivo, lesion, preferencia, decision de programacion).
        Se muestra en `resumen` en cada conversacion nueva."""
        uid = _user_id()
        with _db() as db:
            n = crud.coach_notes.add_note(db, uid, texto)
            return {"nota_id": n.id, "texto": n.text}

    @tool(DESTRUCTIVE)
    def borrar_nota_coach(nota_id: int) -> dict:
        """Borra una nota de coach (por ejemplo si quedo desactualizada)."""
        uid = _user_id()
        with _db() as db:
            crud.coach_notes.delete_note(db, nota_id, uid)
            return {"ok": True}

    # ---------------- edicion de rutinas ----------------
    @tool(WRITE)
    def crear_rutina(titulo: str, notas: Optional[str] = None) -> dict:
        """Crea una rutina vacia. Despues agregar ejercicios con `agregar_ejercicio_rutina`."""
        uid = _user_id()
        with _db() as db:
            r = crud.routines.create_routine(db, uid, titulo, notas)
            return {"rutina_id": r.id, "titulo": r.title}

    @tool(WRITE)
    def editar_rutina(rutina_id: int, titulo: Optional[str] = None, notas: Optional[str] = None) -> dict:
        """Cambia titulo y/o notas de una rutina."""
        uid = _user_id()
        with _db() as db:
            crud.routines.update_routine(db, rutina_id, uid, title=titulo, notes=notas)
            return _routine_out(crud.routines.get_routine(db, rutina_id, uid))

    @tool(DESTRUCTIVE)
    def borrar_rutina(rutina_id: int) -> dict:
        """Borra una rutina (el historial de sesiones se conserva). Confirmar antes con el usuario."""
        uid = _user_id()
        with _db() as db:
            crud.routines.delete_routine(db, rutina_id, uid)
            return {"ok": True}

    @tool(WRITE)
    def agregar_ejercicio_rutina(
        rutina_id: int,
        ejercicio_id: int,
        series: list[SerieIn],
        descanso_seg: int = 90,
        nota: Optional[str] = None,
        posicion: Optional[int] = None,
    ) -> dict:
        """Agrega un ejercicio a la rutina con sus series objetivo. `posicion` (1 = primero) es opcional;
        por defecto va al final."""
        uid = _user_id()
        with _db() as db:
            re = crud.routines.add_exercise_to_routine(
                db, rutina_id, ejercicio_id, uid, rest_seconds=descanso_seg, note=nota
            )
            crud.routines.set_routine_exercise_sets(db, re.id, uid, _sets_payload(series))
            if posicion is not None:
                r = crud.routines.get_routine(db, rutina_id, uid)
                ids = [x.id for x in r.exercises if x.id != re.id]
                ids.insert(max(0, min(posicion - 1, len(ids))), re.id)
                crud.routines.reorder_routine_exercises(db, rutina_id, uid, ids)
            return _routine_out(crud.routines.get_routine(db, rutina_id, uid))

    @tool(WRITE)
    def modificar_ejercicio_rutina(
        item_id: int,
        series: Optional[list[SerieIn]] = None,
        descanso_seg: Optional[int] = None,
        nota: Optional[str] = None,
    ) -> dict:
        """Modifica un ejercicio de la rutina (item_id de `ver_rutina`).
        `series` REEMPLAZA todas las series: pasar la lista completa que debe quedar
        (ej: 4x8 a 80kg = 4 elementos {kg:80, reps:8}). Para borrar la nota pasar nota="".
        Lo que no se pasa queda igual."""
        uid = _user_id()
        with _db() as db:
            if series is not None:
                crud.routines.set_routine_exercise_sets(db, item_id, uid, _sets_payload(series))
            if descanso_seg is not None or nota is not None:
                crud.routines.update_routine_exercise(db, item_id, uid, rest_seconds=descanso_seg, note=nota)
            re = crud.routines.get_routine_exercise(db, item_id, uid)
            return _routine_out(crud.routines.get_routine(db, re.routine_id, uid))

    @tool(WRITE)
    def reemplazar_ejercicio_rutina(item_id: int, nuevo_ejercicio_id: int) -> dict:
        """Cambia el ejercicio de un item por otro, manteniendo posicion, series, descanso y nota."""
        uid = _user_id()
        with _db() as db:
            re = crud.routines.replace_routine_exercise(db, item_id, nuevo_ejercicio_id, uid)
            return _routine_out(crud.routines.get_routine(db, re.routine_id, uid))

    @tool(DESTRUCTIVE)
    def quitar_ejercicio_rutina(item_id: int) -> dict:
        """Saca un ejercicio de la rutina (no afecta el historial)."""
        uid = _user_id()
        with _db() as db:
            re = crud.routines.get_routine_exercise(db, item_id, uid)
            rid = re.routine_id
            crud.routines.remove_exercise_from_routine(db, item_id, uid)
            return _routine_out(crud.routines.get_routine(db, rid, uid))

    @tool(WRITE)
    def reordenar_rutina(rutina_id: int, item_ids: list[int]) -> dict:
        """Reordena los ejercicios. `item_ids` debe tener TODOS los item_id de la rutina en el orden nuevo."""
        uid = _user_id()
        with _db() as db:
            return _routine_out(crud.routines.reorder_routine_exercises(db, rutina_id, uid, item_ids))

    @tool(WRITE)
    def crear_ejercicio(
        nombre: str,
        musculo: MuscleGroup,
        equipo: Equipment = Equipment.OTHER,
        instrucciones: Optional[str] = None,
    ) -> dict:
        """Crea un ejercicio custom cuando no existe en el catalogo (buscar antes con `buscar_ejercicios`)."""
        uid = _user_id()
        with _db() as db:
            ex = crud.exercises.create_custom_exercise(
                db, uid, nombre, musculo, equipment=equipo, instructions=instrucciones
            )
            return {"ejercicio_id": ex.id, "nombre": ex.name}

    # ---------------- entrenamiento en vivo ----------------
    @tool(WRITE)
    def iniciar_sesion(rutina_id: Optional[int] = None, titulo: Optional[str] = None) -> dict:
        """Arranca un entrenamiento. Con rutina_id copia ejercicios y series objetivo (sin marcar como hechas).
        Falla si ya hay una sesion activa."""
        uid = _user_id()
        with _db() as db:
            active = db.exec(
                select(WorkoutSession.id)
                .where(WorkoutSession.user_id == uid)
                .where(WorkoutSession.finished_at == None)  # noqa: E711
            ).first()
            if active:
                raise ValidationError(f"ya hay una sesion activa (sesion_id={active}); finalizala primero")
            ws = crud.sessions.start_session(db, uid, routine_id=rutina_id, title=titulo)
            return _session_out(crud.sessions.get_session(db, ws.id, uid))

    @tool(WRITE)
    def registrar_serie(
        set_id: int,
        kg: Optional[float] = None,
        reps: Optional[int] = None,
        rpe: Optional[float] = None,
        esfuerzo: Optional[Literal["easy", "normal", "hard"]] = None,
        hecha: bool = True,
    ) -> dict:
        """Registra el resultado real de una serie de la sesion activa (set_id de `sesion_activa`).
        Lo que no se pasa conserva el valor planificado."""
        uid = _user_id()
        with _db() as db:
            s = crud.sessions.log_set(db, set_id, uid, kg=kg, reps=reps, rpe=rpe, effort=esfuerzo, completed=hecha)
            return {"set_id": s.id, "serie": s.set_number, "kg": s.kg, "reps": s.reps, "rpe": s.rpe, "hecha": s.completed}

    @tool(WRITE)
    def agregar_serie_sesion(
        item_sesion_id: int,
        kg: Optional[float] = None,
        reps: Optional[int] = None,
        tipo: SetType = SetType.NORMAL,
        hecha: bool = True,
    ) -> dict:
        """Agrega una serie extra a un ejercicio de la sesion activa (por defecto ya marcada como hecha)."""
        uid = _user_id()
        with _db() as db:
            s = crud.sessions.add_session_set(db, item_sesion_id, uid, kg=kg, reps=reps, set_type=tipo)
            if hecha:
                s = crud.sessions.log_set(db, s.id, uid, completed=True)
            return {"set_id": s.id, "serie": s.set_number, "kg": s.kg, "reps": s.reps, "hecha": s.completed}

    @tool(WRITE)
    def agregar_ejercicio_sesion(sesion_id: int, ejercicio_id: int, nota: Optional[str] = None) -> dict:
        """Agrega un ejercicio a la sesion activa (sin series; agregarlas con `agregar_serie_sesion`)."""
        uid = _user_id()
        with _db() as db:
            se = crud.sessions.add_exercise_to_session(db, sesion_id, ejercicio_id, uid, note=nota)
            return {"item_sesion_id": se.id, "ejercicio_id": se.exercise_id}

    @tool(WRITE)
    def finalizar_sesion(sesion_id: int, notas: Optional[str] = None) -> dict:
        """Cierra la sesion. Devuelve el resumen final (duracion, volumen, series)."""
        uid = _user_id()
        with _db() as db:
            if notas is not None:
                ws = crud.sessions.get_session(db, sesion_id, uid, with_details=False)
                ws.notes = notas
                db.add(ws)
                db.commit()
            crud.sessions.finish_session(db, sesion_id, uid)
            return _session_out(crud.sessions.get_session(db, sesion_id, uid), with_ids=False)
