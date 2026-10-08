"""Rutina de 3 dias v3 para marina (user_id=9): maximo 50 min por dia, 2 min de descanso.

Contexto real de su semana: 2 clases de GAP (gluteo, abdomen, piernas) + 1 funcional
el sabado. GAP ya le da volumen liviano de pierna/gluteo/abdomen, asi que el gym
aporta lo que la clase no da (carga pesada) y equilibra con tren superior:
  - Dia 1: gluteo + femoral (hip thrust, RDL, bulgaras) - pesado.
  - Dia 2: tren superior completo, todo en superseries (lo unico de la semana que
    trabaja arriba con carga, ademas del funcional).
  - Dia 3: cuadriceps + gluteo (sentadilla, prensa, estocadas) - pesado.
Sin abdomen en el gym: lo cubre GAP.

Tiempo: descanso de 2 min entre series (en superseries, 2 min al final de cada vuelta).
El script estima la duracion de cada dia y aborta si alguno pasa de 50 min.

Reconstruye in-place las rutinas 47-49 (carpeta 7) y borra el resto de las rutinas y
carpetas de marina, y los ejercicios custom que no usa ni la rutina nueva ni su historial.
El historial de sesiones NO se toca.
"""
import sqlite3

DB = "data/gym.db"
OWNER = 9
FOLDER_ID = 7
FOLDER_NAME = "Plan 3 dias - Gym (complemento GAP)"
ROUTINE_IDS = [47, 48, 49]
MAX_MIN = 50

DESCANSO = 120
# Supuestos para la estimacion de tiempo (minutos)
CALENTAMIENTO = 8     # 5 min bici/eliptico + series de aproximacion del primer ejercicio
SERIE = 0.75          # serie normal
SERIE_POR_PIERNA = 1.25
CAMBIO = 1.5          # armar la maquina/barra y pasar al siguiente bloque

INDICACIONES = (
    "Descanso 2 min entre series; en las superseries, 2 min al terminar la vuelta completa. "
    "RIR: basicos 2 (te quedan 2 reps en el tanque) / aislamientos 1 (casi al fallo). "
    "Bajada controlada 2-3 seg y rango completo. "
    "PROGRESION (doble progresion): mismo peso hasta llegar al tope del rango de reps en TODAS "
    "las series; recien ahi subi el escalon minimo y volves al piso del rango. "
    "Antes del primer ejercicio: 5 min de bici/eliptico + 2 series livianas de aproximacion (no cuentan)."
)

HIP_THRUST = 94
ABD_MAQUINA = 96
BULGARAS = 102
ESTOCADAS_CAMINANDO = 103
PRESS_HOMBROS = 104
FACE_PULL = 106
CURL_FEM_SENTADO = 107
RDL_BARRA = 120
PRESS_INCLINADO = 2
JALON = 5
REMO = 6
LATERALES = 10
CURL_BARRA = 12
EXT_POLEA = 16
SENTADILLA = 17
PRENSA = 18
EXTENSION = 21
GEMELOS = 22


def sets(n, reps):
    return [(i + 1, "NORMAL", reps) for i in range(n)]


def ss(letra, pos, otro):
    if pos == 1:
        return f"SUPERSERIE {letra}1 - seguido y sin descanso con {otro}. "
    return f"SUPERSERIE {letra}2 - viene de {otro}. Recien al terminar esta, descansar 2 min. "


# Cada ejercicio: (exercise_id, rest_seconds, nota, sets, por_pierna)
# rest_seconds=0 marca el A1 de una superserie (va pegado al siguiente).
DIAS = [
    {
        "title": "Dia 1 - Gluteo + femoral (pesado)",
        "notes": "El dia mas importante para el gluteo. El hip thrust es el ejercicio a progresar: "
                 "anota bien la carga. Evita hacerlo al dia siguiente de GAP si podes. " + INDICACIONES,
        "ejercicios": [
            (HIP_THRUST, DESCANSO, "4x8-10, RIR 2. Referencia: venias con 95 kg x10, arranca ahi y progresa. "
                                   "Escapulas en el banco, menton metido, tibias verticales arriba. Pausa 2 seg "
                                   "arriba apretando gluteo, costillas abajo, sin arquear la lumbar. "
                                   "Este es el ejercicio a progresar del dia.", sets(4, 9), False),
            (RDL_BARRA, DESCANSO, "3x8-10, RIR 2. NUEVO: reemplaza al rumano con mancuernas. Arranca con la barra "
                                  "sola o 20-30 kg para agarrar la tecnica. Rodillas semiflexionadas y fijas, "
                                  "cadera bien atras, barra pegada a las piernas. Baja hasta sentir el femoral "
                                  "estirado sin perder la curva lumbar. Bajada 3 seg.", sets(3, 9), False),
            (BULGARAS, DESCANSO, "3x10-12 POR PIERNA, RIR 2. Version gluteo: torso inclinado adelante ~30 grados "
                                 "y pie delantero bien adelantado. Baja profundo, empuja con todo el pie. "
                                 "Referencia: 9 kg por mano. Empeza con la pierna mas debil.", sets(3, 11), True),
            (CURL_FEM_SENTADO, 0, ss("A", 1, "los abductores") +
                                  "3x10-12, RIR 1. Pausa 1 seg en la contraccion, bajada 3 seg. "
                                  "Referencia: 45 kg x12, subi un escalon.", sets(3, 11), False),
            (ABD_MAQUINA, DESCANSO, ss("A", 2, "el curl femoral") +
                                    "3x15-20, RIR 1. Torso inclinado adelante (sesga gluteo medio/superior). "
                                    "Pausa 1 seg abierta, vuelta lenta. Referencia: 60 kg x15.", sets(3, 17), False),
        ],
    },
    {
        "title": "Dia 2 - Tren superior completo",
        "notes": "Todo en superseries de musculos opuestos para entrar en 50 min. Espalda y hombro "
                 "son la prioridad (postura y forma de la parte de arriba). " + INDICACIONES,
        "ejercicios": [
            (JALON, 0, ss("A", 1, "el press inclinado") +
                       "3x10-12, RIR 2. Pecho afuera, jala con los codos hacia los bolsillos y lleva la barra "
                       "al esternon. Arriba estira completo sin soltar la tension. Referencia: 30 kg x10.", sets(3, 11), False),
            (PRESS_INCLINADO, DESCANSO, ss("A", 2, "el jalon") +
                                        "3x10-12, RIR 2. Banco a 30 grados, omoplatos juntos y pecho afuera. "
                                        "Mancuernas bajan a los costados del pecho en 2-3 seg. "
                                        "Referencia: 9 kg x12, proba 10.", sets(3, 11), False),
            (REMO, 0, ss("B", 1, "el press de hombros") +
                      "3x10-12, RIR 2. Torso quieto, jala con el codo hacia el ombligo y aprieta omoplatos 1 seg. "
                      "Referencia: 20 kg x12, subi carga.", sets(3, 11), False),
            (PRESS_HOMBROS, DESCANSO, ss("B", 2, "el remo") +
                                      "3x10-12, RIR 2. Respaldo firme, abdomen apretado. Empuja sin trabar el codo, "
                                      "baja hasta que el codo quede a la altura del hombro. "
                                      "Referencia: 30 kg x12, subi un escalon.", sets(3, 11), False),
            (LATERALES, 0, ss("C", 1, "el face pull") +
                           "3x12-15, RIR 1. Codo apenas flexionado, subi hasta la altura del hombro llevando el "
                           "codo, sin encoger el trapecio ni balancear. Referencia: 5 kg x15.", sets(3, 13), False),
            (FACE_PULL, DESCANSO, ss("C", 2, "las elevaciones laterales") +
                                  "3x12-15, RIR 1-2. Polea a la altura de la cara, soga. Tira hacia la frente "
                                  "abriendo los codos y rotando los punos hacia atras. Aprieta 1 seg. "
                                  "Liviano: es postura y deltoides posterior.", sets(3, 13), False),
            (CURL_BARRA, 0, ss("D", 1, "el triceps en polea") +
                            "2x10-12, RIR 1. Codos pegados al torso, sin balanceo, bajada 2 seg. "
                            "Referencia: 12.5 kg x12.", sets(2, 11), False),
            (EXT_POLEA, DESCANSO, ss("D", 2, "el curl") +
                                  "2x12-15, RIR 1. Codos pegados y fijos, extension completa con 1 seg de pausa. "
                                  "Referencia: 20 kg x12.", sets(2, 13), False),
        ],
    },
    {
        "title": "Dia 3 - Cuadriceps + gluteo (pesado)",
        "notes": "Dominante de rodilla con el gluteo trabajando en rango profundo. La sentadilla es "
                 "el ejercicio a progresar. " + INDICACIONES,
        "ejercicios": [
            (SENTADILLA, DESCANSO, "4x6-8, RIR 2. Referencia: venias con 55 kg x10, asi que en 6-8 reps tenes "
                                   "margen para subir (proba 60 kg). Pies ancho de hombros, puntas levemente "
                                   "afuera, baja profundo con el torso firme. Rodillas siguen la linea de los pies. "
                                   "Este es el ejercicio a progresar del dia.", sets(4, 7), False),
            (PRENSA, DESCANSO, "3x10-12, RIR 2. Pies ALTOS y un poco abiertos en la plataforma (mas gluteo y "
                               "aductor). Baja profundo sin despegar la cola del asiento, sin trabar la rodilla. "
                               "Referencia: 60 kg x12, subi carga.", sets(3, 11), False),
            (ESTOCADAS_CAMINANDO, DESCANSO, "3x10-12 POR PIERNA, RIR 2. Pasos LARGOS y torso levemente inclinado "
                                            "(mas gluteo). Controla la bajada, sin golpear la rodilla en el piso. "
                                            "Si no hay espacio para caminar, hacelas en el lugar hacia atras.", sets(3, 11), True),
            (EXTENSION, 0, ss("A", 1, "los gemelos") +
                           "3x12-15, RIR 1. Pausa 1 seg arriba con el cuadriceps duro, bajada 3 seg. "
                           "Referencia: 40 kg x15, subi un escalon.", sets(3, 13), False),
            (GEMELOS, DESCANSO, ss("A", 2, "la extension de cuadriceps") +
                                "3x12-15, RIR 1. Estiramiento completo abajo con pausa 1 seg, subida alta, "
                                "sin rebote. Referencia: 30 kg x15.", sets(3, 13), False),
        ],
    },
]


def estimar_minutos(ejercicios):
    total = CALENTAMIENTO
    bloque = []
    for ex in ejercicios:
        bloque.append(ex)
        if ex[1] == 0:  # A1: sigue la superserie
            continue
        vueltas = max(len(e[3]) for e in bloque)
        trabajo = sum((SERIE_POR_PIERNA if e[4] else SERIE) for e in bloque) + 0.25 * (len(bloque) - 1)
        total += vueltas * trabajo + (vueltas - 1) * DESCANSO / 60 + CAMBIO
        bloque = []
    return total


for dia in DIAS:
    mins = estimar_minutos(dia["ejercicios"])
    dia["notes"] = f"Duracion estimada: ~{round(mins)} min. " + dia["notes"]
    print(f"{dia['title']}: ~{mins:.0f} min")
    if mins > MAX_MIN:
        raise SystemExit(f"ABORTADO: '{dia['title']}' supera los {MAX_MIN} min.")

con = sqlite3.connect(DB)
con.execute("PRAGMA foreign_keys=ON")
cur = con.cursor()

propias = [r[0] for r in cur.execute(
    "SELECT id FROM routines WHERE owner_id=? AND folder_id=? ORDER BY id", (OWNER, FOLDER_ID))]
if propias != ROUTINE_IDS:
    raise SystemExit(f"ABORTADO: la carpeta {FOLDER_ID} tiene rutinas {propias}, se esperaba {ROUTINE_IDS}.")


def vaciar_rutina(rid):
    cur.execute("""DELETE FROM routine_sets WHERE routine_exercise_id IN
                   (SELECT id FROM routine_exercises WHERE routine_id=?)""", (rid,))
    cur.execute("DELETE FROM routine_exercises WHERE routine_id=?", (rid,))


# 1) Reconstruir los 3 dias in-place
cur.execute("UPDATE routine_folders SET name=?, order_index=0 WHERE id=?", (FOLDER_NAME, FOLDER_ID))
for rid, dia in zip(ROUTINE_IDS, DIAS):
    vaciar_rutina(rid)
    cur.execute("UPDATE routines SET title=?, notes=?, updated_at=datetime('now') WHERE id=?",
                (dia["title"], dia["notes"], rid))
    for order_index, (ex_id, rest, nota, set_list, _) in enumerate(dia["ejercicios"]):
        cur.execute("""INSERT INTO routine_exercises (routine_id, exercise_id, order_index, rest_seconds, note)
                       VALUES (?,?,?,?,?)""", (rid, ex_id, order_index, rest, nota))
        re_id = cur.lastrowid
        for set_number, set_type, target_reps in set_list:
            cur.execute("""INSERT INTO routine_sets (routine_exercise_id, set_number, set_type, target_kg, target_reps)
                           VALUES (?,?,?,?,?)""", (re_id, set_number, set_type, None, target_reps))
    print(f"  Rutina id={rid} reconstruida: {dia['title']}")

# 2) Borrar el resto de sus rutinas y carpetas (las sesiones quedan con routine_id NULL)
viejas = [r[0] for r in cur.execute(
    f"SELECT id FROM routines WHERE owner_id=? AND id NOT IN ({','.join('?' * len(ROUTINE_IDS))})",
    (OWNER, *ROUTINE_IDS))]
for rid in viejas:
    cur.execute("DELETE FROM routine_share_links WHERE routine_id=?", (rid,))
    vaciar_rutina(rid)
    cur.execute("DELETE FROM routines WHERE id=?", (rid,))
print(f"  Rutinas borradas: {viejas}")
cur.execute("DELETE FROM routine_folders WHERE owner_id=? AND id<>?", (OWNER, FOLDER_ID))
print(f"  Carpetas borradas: {cur.rowcount}")

# 3) Borrar ejercicios custom que no usa ni la rutina nueva ni el historial
cur.execute("""DELETE FROM exercises WHERE owner_id=?
               AND id NOT IN (SELECT exercise_id FROM routine_exercises)
               AND id NOT IN (SELECT exercise_id FROM session_exercises)""", (OWNER,))
print(f"  Ejercicios custom sin uso borrados: {cur.rowcount}")

con.commit()
con.close()
print("OK - rutina de 3 dias v3 (50 min) aplicada para marina.")
