"""Agrega un Dia 4 enfocado en gluteo al plan de marina (user_id=9, carpeta 7).

El Dia 1 ya es el gluteo pesado (hip thrust 8-10, RDL, bulgaras). Este dia lo
complementa con otro estimulo para no repetir lo mismo:
  - Hiperextension 45 con sesgo gluteo: extension de cadera con el gluteo estirado
    (el hip thrust del Dia 1 lo carga en contraccion; aca el estimulo es otro).
  - Trabajo unilateral y gluteo medio/superior (estocada atras en Smith, patada,
    abduccion en polea).
  - Nada de carga axial pesada: con GAP x2 + funcional + 3 dias de gym, la
    recuperacion de la zona lumbar y de la pierna es el limite.

Misma regla de 50 min / 2 min de descanso que el resto del plan; el script estima
la duracion y aborta si se pasa. Idempotente: si el Dia 4 ya existe, lo reconstruye.
"""
import sqlite3

DB = "data/gym.db"
OWNER = 9
FOLDER_ID = 7
FOLDER_NAME = "Plan 4 dias - Gym (complemento GAP)"
TITLE = "Dia 4 - Gluteo (volumen + gluteo medio)"
MAX_MIN = 50

DESCANSO = 120
CALENTAMIENTO = 8
SERIE = 0.75
SERIE_POR_PIERNA = 1.25
CAMBIO = 1.5

INDICACIONES = (
    "Descanso 2 min entre series; en las superseries, 2 min al terminar la vuelta completa. "
    "RIR: basicos 2 (te quedan 2 reps en el tanque) / aislamientos 1 (casi al fallo). "
    "Bajada controlada 2-3 seg y rango completo. "
    "PROGRESION (doble progresion): mismo peso hasta llegar al tope del rango de reps en TODAS "
    "las series; recien ahi subi el escalon minimo y volves al piso del rango. "
    "Antes del primer ejercicio: 5 min de bici/eliptico + 2 series livianas de aproximacion (no cuentan)."
)

HIPEREXTENSION = "Hiperextension 45 (sesgo gluteo)"
ESTOCADAS_SMITH = 19
PATADA_POLEA = 98
ABD_POLEA = 97
CURL_FEM_ACOSTADO = 20


def sets(n, reps):
    return [(i + 1, "NORMAL", reps) for i in range(n)]


def ss(letra, pos, otro):
    if pos == 1:
        return f"SUPERSERIE {letra}1 - seguido y sin descanso con {otro}. "
    return f"SUPERSERIE {letra}2 - viene de {otro}. Recien al terminar esta, descansar 2 min. "


# (exercise_id, rest_seconds, nota, sets, por_pierna); rest 0 = A1 de superserie
EJERCICIOS = [
    (HIPEREXTENSION, DESCANSO, "3x12-15, RIR 2. Banco de hiperextension a 45 grados con el borde del "
                               "apoyo justo debajo de la cadera (la cadera tiene que poder doblarse). "
                               "Pies abiertos y puntas afuera, espalda alta redondeada y menton metido: "
                               "sube apretando el gluteo hasta quedar en linea con las piernas, SIN "
                               "arquear la lumbar. Pausa 2 seg arriba, bajada 3 seg. Cuando 15 reps "
                               "salgan facil, agarra un disco contra el pecho (2.5, 5, 10 kg).", sets(3, 13), False),
    (ESTOCADAS_SMITH, DESCANSO, "3x10-12 POR PIERNA, RIR 2. Estocada hacia ATRAS en Smith: paso largo, "
                                "torso levemente inclinado adelante y el peso en el talon de la pierna "
                                "de adelante (asi trabaja gluteo y no cuadriceps). Baja hasta casi tocar "
                                "la rodilla. Empeza con la pierna mas debil.", sets(3, 11), True),
    (PATADA_POLEA, DESCANSO, "3x12-15 POR PIERNA, RIR 1. Tobillera en la polea baja, torso inclinado "
                             "y agarrada a la maquina. Patea hacia atras y un poco hacia afuera, sin "
                             "arquear la lumbar: el movimiento sale de la cadera. Pausa 1 seg arriba. "
                             "Liviano y prolijo.", sets(3, 13), True),
    (ABD_POLEA, 0, ss("A", 1, "el curl femoral") +
                   "3x15-20 POR PIERNA, RIR 1. Polea baja con tobillera, parada de costado. Lleva la "
                   "pierna hacia afuera y apenas atras, sin inclinar el torso para compensar. "
                   "Gluteo medio: es el que redondea la parte de arriba/costado.", sets(3, 17), True),
    (CURL_FEM_ACOSTADO, DESCANSO, ss("A", 2, "la abduccion") +
                                  "3x12-15, RIR 1. Cadera pegada al banco, sin levantar la cola. "
                                  "Pausa 1 seg arriba, bajada 3 seg.", sets(3, 13), False),
]


def estimar_minutos(ejercicios):
    total = CALENTAMIENTO
    bloque = []
    for ex in ejercicios:
        bloque.append(ex)
        if ex[1] == 0:
            continue
        vueltas = max(len(e[3]) for e in bloque)
        trabajo = sum((SERIE_POR_PIERNA if e[4] else SERIE) for e in bloque) + 0.25 * (len(bloque) - 1)
        total += vueltas * trabajo + (vueltas - 1) * DESCANSO / 60 + CAMBIO
        bloque = []
    return total


mins = estimar_minutos(EJERCICIOS)
print(f"{TITLE}: ~{mins:.0f} min")
if mins > MAX_MIN:
    raise SystemExit(f"ABORTADO: supera los {MAX_MIN} min.")

NOTES = (f"Duracion estimada: ~{round(mins)} min. Segundo dia de gluteo de la semana, distinto al Dia 1: "
         "sin hip thrust, menos carga, mas pausa y mas gluteo medio. Dejalo al menos 48 h despues del Dia 1 y, si podes, "
         "no lo pegues a una clase de GAP. " + INDICACIONES)

con = sqlite3.connect(DB)
con.execute("PRAGMA foreign_keys=ON")
cur = con.cursor()

# Ejercicio custom de marina (si no existe). Enums por NAME, como los guarda SQLModel.
row = cur.execute("SELECT id FROM exercises WHERE owner_id=? AND name=?", (OWNER, HIPEREXTENSION)).fetchone()
if row:
    hiper_id = row[0]
else:
    cur.execute("""INSERT INTO exercises (name, primary_muscle, secondary_muscles, equipment,
                                          is_custom, owner_id, image_path, created_at)
                   VALUES (?, 'GLUTES', '["hamstrings", "lower_back"]', 'BODYWEIGHT', 1, ?, NULL, datetime('now'))""",
                (HIPEREXTENSION, OWNER))
    hiper_id = cur.lastrowid
    print(f"  Ejercicio creado: {HIPEREXTENSION} -> id={hiper_id}")
EJERCICIOS = [(hiper_id if e[0] == HIPEREXTENSION else e[0], *e[1:]) for e in EJERCICIOS]

if not cur.execute("SELECT 1 FROM routine_folders WHERE id=? AND owner_id=?", (FOLDER_ID, OWNER)).fetchone():
    raise SystemExit(f"ABORTADO: la carpeta {FOLDER_ID} no es de marina.")

cur.execute("UPDATE routine_folders SET name=? WHERE id=?", (FOLDER_NAME, FOLDER_ID))

row = cur.execute("SELECT id FROM routines WHERE owner_id=? AND folder_id=? AND title=?",
                  (OWNER, FOLDER_ID, TITLE)).fetchone()
if row:
    rid = row[0]
    cur.execute("""DELETE FROM routine_sets WHERE routine_exercise_id IN
                   (SELECT id FROM routine_exercises WHERE routine_id=?)""", (rid,))
    cur.execute("DELETE FROM routine_exercises WHERE routine_id=?", (rid,))
    cur.execute("UPDATE routines SET notes=?, updated_at=datetime('now') WHERE id=?", (NOTES, rid))
else:
    cur.execute("""INSERT INTO routines (title, notes, owner_id, created_at, updated_at, folder_id)
                   VALUES (?,?,?, datetime('now'), datetime('now'), ?)""", (TITLE, NOTES, OWNER, FOLDER_ID))
    rid = cur.lastrowid

for order_index, (ex_id, rest, nota, set_list, _) in enumerate(EJERCICIOS):
    cur.execute("""INSERT INTO routine_exercises (routine_id, exercise_id, order_index, rest_seconds, note)
                   VALUES (?,?,?,?,?)""", (rid, ex_id, order_index, rest, nota))
    re_id = cur.lastrowid
    for set_number, set_type, target_reps in set_list:
        cur.execute("""INSERT INTO routine_sets (routine_exercise_id, set_number, set_type, target_kg, target_reps)
                       VALUES (?,?,?,?,?)""", (re_id, set_number, set_type, None, target_reps))

con.commit()
con.close()
print(f"OK - rutina id={rid} '{TITLE}' en carpeta {FOLDER_ID}.")
