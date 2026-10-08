"""Rutina de 5 dias v3 para emiliano (user_id=3). Reemplaza a la carpeta
"5 dias - Hipertrofia v2" (folder 6), que queda como historial.

Por que se cambia (6 semanas de v2, sesiones 2026-08-31 a 2026-10-07):
  - Press de pecho en maquina estancado/en baja (90x8 -> 85x7), remo pecho
    apoyado clavado en 90x8, jalon neutro en 75x8, RDL Smith 4 semanas en 100x8.
  - Los ejercicios que progresan (hack, prensa, hip thrust, extension) se
    mantienen pero cambian de lugar o de rango de reps.

Cambios de fondo:
  - SIN SUPERSERIES (pedido de emiliano): cada ejercicio con su descanso propio.
    Para no pasarse de ~60 min se recorto un ejercicio por dia y los brazos salen
    del lunes.
  - Face pull en el lunes (pedido): deltoides posterior + espalda alta, bueno
    para el hombro adelantado.
  - Press de hombros en maquina 1x/semana (miercoles): emiliano lo hizo 2 veces
    en la v2 (hasta 90x8) sin dolor. Rango acotado y regla de dolor en la nota.
  - Siguen las restricciones de hombro: nada detras de la nuca, agarres neutros
    o semineutros, codos sin ir muy detras del torso.
  - Gemelos 1x/semana (jueves, 4 series) y sin aductores para que piernas entre en 60 min.
  - Abdomen: mismo calentamiento anti-extension/anti-rotacion en los dias de pierna.

El script estima la duracion de cada dia y aborta si alguno pasa de MAX_MIN.
Idempotente-ish: aborta si ya existe la carpeta.
"""
import sqlite3

DB = "data/gym.db"
OWNER = 3
FOLDER_NAME = "5 dias - Hipertrofia v3"
MAX_MIN = 60

# Supuestos para la estimacion (minutos)
CALENTAMIENTO = 6     # entrada en calor general + series de aproximacion del primero
SERIE = 0.75
SERIE_UNILATERAL = 1.25
CAMBIO = 1.5

INDICACIONES = (
    "SIN superseries: cada ejercicio con su descanso. "
    "RIR: basicos 2 / aislamientos 1-2. Descenso controlado 2-3 seg y rango completo. "
    "PROGRESION (doble progresion): quedate con el mismo peso hasta llegar al tope del rango "
    "de reps en TODAS las series; recien ahi subi el escalon minimo y volves al piso del rango. "
    "REGLA DE DOLOR (hombro derecho): si aparece dolor punzante, enganche, perdida de fuerza, "
    "no poder controlar el descenso o dolor nocturno nuevo, se suspende ese ejercicio ese dia. "
    "Molestia sorda que se va al calentar: seguis. Nada detras de la nuca."
)

CORE = (
    "CALENTAMIENTO DE ABDOMEN - 5 a 7 min, antes de las piernas. No busques fallo: "
    "es activacion del core para estabilizar la lumbar. Una vuelta de los tres y a la pierna."
)

# exercise_ids del catalogo de emiliano / global
DEAD_BUG, PLANCHA, PALLOF, PLANCHA_LAT, BIRD_DOG = 115, 23, 117, 116, 118
CHEST_PRESS_CONV = 28
REMO_BAJO_CERRADO = 57
REMO_MANCUERNA = 108
CRUCES_POLEA = 3
FACE_PULL = 66
PRENSA = 18
HACK = 46
ESTOCADAS_SMITH = 19
EXT_CUADRICEPS = 21
CURL_FEM_SENTADO = 89
PRESS_HOMBROS = 86
LATERALES_MANCUERNA = 10
REVERSE_PECK = 91
CURL_BARRA = 12
CURL_MARTILLO = 13
EXT_POLEA_BARRA = 16
TRICEPS_UNILATERAL = 43
RDL_SMITH = 112
HIP_THRUST = 44
CURL_FEM_ACOSTADO = 20
ABDUCTORES = 49
GEMELO_SENTADO = 48
TIRON_NEUTRO = 81
PRESS_INCL_MANC = 27
PULLOVER = 109
LATERALES_POLEA = 30
VUELOS_POST = 42
BICEPS_SOGA = 83
PUSHDOWN_CUERDA = 32


def sets(n, reps):
    return [(i + 1, "NORMAL", reps) for i in range(n)]


# Cada ejercicio: (exercise_id, rest_seconds, nota, sets, unilateral)
DIAS = [
    {
        "title": "Lunes - Upper A (pecho y espalda horizontal)",
        "notes": "Empuje horizontal + tiron horizontal. Chest press y remo bajo son los que progresan: "
                 "anota bien la carga. " + INDICACIONES,
        "ejercicios": [
            (CHEST_PRESS_CONV, 150, "4x8-10, RIR 2. NUEVO: reemplaza al press de pecho en maquina, que se "
                                    "estanco en 85-90 kg. Agarre neutro, codos a 30-45 grados del cuerpo. "
                                    "Frena cuando las manos llegan a la linea del pecho (no mas atras: ahi se "
                                    "pinza el hombro). Bajada 3 seg. Ejercicio a progresar.", sets(4, 9), False),
            (REMO_BAJO_CERRADO, 120, "4x10-12, RIR 2. NUEVO: reemplaza al remo pecho apoyado (clavado en "
                                     "90x8). Polea baja, agarre cerrado neutro (triangulo). Torso quieto, jala "
                                     "con el codo hacia el ombligo y frena con el codo a la altura del torso. "
                                     "Al volver estira bien adelante dejando abrir el omoplato.", sets(4, 11), False),
            (REMO_MANCUERNA, 90, "3x10-12 POR BRAZO, RIR 2. Rodilla y mano en el banco, espalda plana. Lleva "
                                 "la mancuerna hacia la cadera (no al pecho) y frena con el codo a la altura "
                                 "del torso. Empeza con el brazo derecho para no compensar.", sets(3, 11), True),
            (CRUCES_POLEA, 75, "3x12-15, RIR 1-2. Poleas a la altura del hombro o un poco mas abajo. "
                               "Recorrido CORTO atras: abri hasta que las manos queden a la linea del torso, "
                               "no mas. Junta adelante con pausa 1 seg.", sets(3, 13), False),
            (FACE_PULL, 75, "3x12-15, RIR 1-2. NUEVO. Polea a la altura del pecho/menton (no mas alta por el "
                            "hombro), soga con agarre martillo. Tira hacia la cara abriendo los codos y "
                            "separando las puntas de la soga, aprieta los omoplatos 1 seg. Liviano y prolijo: "
                            "es deltoides posterior y espalda alta, no un remo.", sets(3, 13), False),
        ],
    },
    {
        "title": "Martes - Piernas A (cuadriceps)",
        "notes": "Cuadriceps. Los tres primeros del listado son el calentamiento de abdomen. Ahora la prensa "
                 "va primero y pesada; el hack pasa a segundo con pausa. " + CORE + " " + INDICACIONES,
        "ejercicios": [
            (DEAD_BUG, 0, "CALENTAMIENTO 1/3. 2x10 POR LADO. Lumbar pegada al piso, baja brazo y pierna opuestos "
                          "lento, exhalando.", sets(2, 10), False),
            (PLANCHA, 0, "CALENTAMIENTO 2/3. 2x40 SEGUNDOS (el numero de reps son segundos). Gluteo y abdomen "
                         "apretados, pelvis metida.", sets(2, 40), False),
            (PALLOF, 60, "CALENTAMIENTO 3/3. 2x12 POR LADO. Resisti la rotacion, pausa 2 seg afuera. "
                         "Descansa 60 seg y arranca con la prensa.", sets(2, 12), False),
            (PRENSA, 150, "4x8-10, RIR 2. Ahora es el ejercicio a progresar del dia (venias 180x8). Pies medios "
                          "a bajos, ancho de cadera: mas cuadriceps. Rango completo sin despegar la cola y sin "
                          "trabar la rodilla arriba. Bajada 3 seg.", sets(4, 9), False),
            (HACK, 120, "3x10-12, RIR 2. Pasa a segundo: arranca en ~120 kg. Pausa de 1 seg ABAJO en cada rep "
                        "(sin rebote), espalda pegada al respaldo, profundo hasta donde la pelvis no se enrolle.",
             sets(3, 11), False),
            (ESTOCADAS_SMITH, 90, "3x10-12 POR PIERNA, RIR 2. NUEVO. Paso atras en Smith, torso derecho para "
                                  "cargar cuadriceps. Baja hasta casi tocar la rodilla atrasada. La barra no "
                                  "se mueve: el hombro solo la sostiene.", sets(3, 11), True),
            (EXT_CUADRICEPS, 75, "3x12-15, RIR 1. Pausa 1 seg arriba apretando, bajada 3 seg. Venias 90x12: "
                                 "subi un escalon.", sets(3, 13), False),
            (CURL_FEM_SENTADO, 75, "3x10-12, RIR 1. Se muda del jueves al martes (el jueves va el acostado). "
                                   "Pausa 1 seg en la contraccion, bajada 3 seg. Venias 85x12.", sets(3, 11), False),
        ],
    },
    {
        "title": "Miercoles - Hombros y brazos",
        "notes": "Deltoides y brazos, sin superseries. El press de hombros va primero y es el unico "
                 "por encima de la cabeza de la semana: rango comodo y regla de dolor estricta. " + INDICACIONES,
        "ejercicios": [
            (PRESS_HOMBROS, 120, "3x10-12, RIR 2. Lo hiciste 2 veces en la v2 sin dolor (hasta 90x8): entra 1 vez "
                                 "por semana. Agarre neutro si la maquina lo tiene. Baja SOLO hasta que las "
                                 "manos queden a la altura del menton/orejas, no mas abajo. Respaldo firme, sin "
                                 "arquear. Arranca en 80 kg. Si aparece cualquier senal de la regla de dolor, "
                                 "se saca y vuelve un tercer ejercicio de vuelos.", sets(3, 11), False),
            (LATERALES_MANCUERNA, 60, "3x15-20, RIR 2. Con mancuernas (el miercoles), polea el viernes. Brazo "
                                      "ligeramente adelantado (plano escapular), subi hasta la altura del hombro "
                                      "sin impulso ni encoger trapecio.", sets(3, 17), False),
            (REVERSE_PECK, 60, "3x15-20, RIR 1-2. Deltoides posterior. Codos casi fijos, empuja con el codo hacia "
                               "atras, frena con los brazos en linea con el torso.", sets(3, 17), False),
            (CURL_BARRA, 90, "3x8-10, RIR 1-2. NUEVO: reemplaza al predicador. Barra recta o Z, codos pegados, "
                             "sin balanceo. Bajada 3 seg.", sets(3, 9), False),
            (CURL_MARTILLO, 75, "3x10-12, RIR 1. Mancuernas, agarre martillo, alternado o simultaneo. "
                                "Braquial y antebrazo.", sets(3, 11), False),
            (EXT_POLEA_BARRA, 75, "3x10-12, RIR 1-2. NUEVO: reemplaza a la extension en maquina. Barra recta o V "
                                  "en polea alta, codos pegados y fijos, extension completa.", sets(3, 11), False),
            (TRICEPS_UNILATERAL, 60, "3x12-15 POR BRAZO, RIR 1. Polea alta, brazo junto al cuerpo, extension "
                                     "completa con pausa 1 seg. Nada de extensiones por encima de la cabeza.",
             sets(3, 13), True),
        ],
    },
    {
        "title": "Jueves - Piernas B (femorales y gluteos)",
        "notes": "Cadena posterior. Los tres primeros del listado son el calentamiento de abdomen. "
                 "RDL con descansos de hasta 3 min. " + CORE + " " + INDICACIONES,
        "ejercicios": [
            (PLANCHA_LAT, 0, "CALENTAMIENTO 1/3. 2x30 SEGUNDOS POR LADO (el numero de reps son segundos). "
                             "Apoya en el antebrazo, no en la mano, para no cargar el hombro.", sets(2, 30), False),
            (BIRD_DOG, 0, "CALENTAMIENTO 2/3. 2x10 POR LADO. Brazo y pierna opuestos sin que la cadera rote. "
                          "Pausa 2 seg.", sets(2, 10), False),
            (PALLOF, 60, "CALENTAMIENTO 3/3. 2x12 POR LADO. Resisti la rotacion, pausa 2 seg afuera. "
                         "Descansa 60 seg y arranca con el RDL.", sets(2, 12), False),
            (RDL_SMITH, 180, "4x6-8, RIR 2. CAMBIA EL RANGO: 4 semanas clavado en 100x8, ahora mas pesado y menos "
                             "reps (proba 110). Straps: los brazos SOLO sostienen. Bisagra de cadera, espalda "
                             "neutra, baja hasta el estiramiento del femoral. Ejercicio a progresar.", sets(4, 7), False),
            (HIP_THRUST, 120, "3x10-12, RIR 1-2. CAMBIA EL RANGO: venias 130x10/8; quedate en 120-130 y busca 12. "
                              "Banco a la altura de las escapulas, menton metido para no forzar los hombros. "
                              "Pausa 2 seg arriba.", sets(3, 11), False),
            (CURL_FEM_ACOSTADO, 75, "3x10-12, RIR 1. Se muda del martes al jueves. Cadera pegada al banco, sin "
                                    "arquear la lumbar. Pausa 1 seg arriba, bajada 3 seg.", sets(3, 11), False),
            (ABDUCTORES, 60, "3x15-20, RIR 1. Torso levemente adelantado, abri con control y volve sin que la "
                             "maquina te cierre de golpe.", sets(3, 17), False),
            (GEMELO_SENTADO, 60, "4x15-20, RIR 1. Soleo. Estiramiento completo abajo con pausa 1 seg, subida "
                                 "alta. Venias 40x17: subi un escalon.", sets(4, 17), False),
        ],
    },
    {
        "title": "Viernes - Upper B (espalda vertical y pecho inclinado)",
        "notes": "Segundo upper: tiron vertical + empuje inclinado, todo en rango comodo. " + INDICACIONES,
        "ejercicios": [
            (TIRON_NEUTRO, 120, "4x8-10, RIR 2. NUEVO: reemplaza al jalon neutro (clavado en 75x8). Maquina de "
                                "tiron con agarre neutro, de frente. Pecho afuera, jala con el codo hacia la "
                                "cadera. Arriba estira sin colgarte. Ejercicio a progresar.", sets(4, 9), False),
            (PRESS_INCL_MANC, 120, "4x8-10, RIR 2. NUEVO: reemplaza a la maquina convergente inclinada. Banco a "
                                   "30 grados, agarre neutro (palmas enfrentadas). Mancuernas bajan a los "
                                   "costados del pecho hasta donde el hombro este comodo. Bajada 3 seg.", sets(4, 9), False),
            (PULLOVER, 75, "3x12-15, RIR 1-2. NUEVO. Polea alta, brazos casi rectos, baja la barra/soga hasta los "
                           "muslos con el dorsal. Arriba frena con las manos a la altura de la cara (no mas "
                           "arriba por el hombro).", sets(3, 13), False),
            (LATERALES_POLEA, 60, "3x15-20, RIR 2. Polea baja, de costado, un brazo a la vez o los dos. Brazo "
                                  "ligeramente adelantado, hasta la altura del hombro.", sets(3, 17), False),
            (VUELOS_POST, 60, "3x15-20, RIR 1-2. Deltoides posterior en polea cruzada o maquina. Codos casi fijos, "
                              "frena con los brazos en linea con el torso.", sets(3, 17), False),
            (BICEPS_SOGA, 60, "2x12-15, RIR 1. Curl martillo con soga en polea baja, codos pegados.", sets(2, 13), False),
            (PUSHDOWN_CUERDA, 60, "2x12-15, RIR 1. Codos quietos al costado, abri la soga abajo.", sets(2, 13), False),
        ],
    },
]


def estimar_minutos(ejercicios):
    total = CALENTAMIENTO
    for _, rest, _, set_list, unilateral in ejercicios:
        n = len(set_list)
        total += n * (SERIE_UNILATERAL if unilateral else SERIE) + (n - 1) * rest / 60 + CAMBIO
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

existe = cur.execute("SELECT id FROM routine_folders WHERE owner_id=? AND name=?", (OWNER, FOLDER_NAME)).fetchone()
if existe:
    raise SystemExit(f"ABORTADO: ya existe la carpeta '{FOLDER_NAME}' (id={existe[0]}).")

ids = {e[0] for dia in DIAS for e in dia["ejercicios"]}
validos = {r[0] for r in cur.execute(
    f"SELECT id FROM exercises WHERE (owner_id IS NULL OR owner_id=?) AND id IN ({','.join('?' * len(ids))})",
    (OWNER, *ids))}
if ids - validos:
    raise SystemExit(f"ABORTADO: exercise_ids inexistentes o ajenos: {sorted(ids - validos)}")

folder_order = cur.execute(
    "SELECT COALESCE(MAX(order_index),-1)+1 FROM routine_folders WHERE owner_id=?", (OWNER,)).fetchone()[0]
cur.execute("INSERT INTO routine_folders (name, owner_id, order_index, created_at) VALUES (?,?,?, datetime('now'))",
            (FOLDER_NAME, OWNER, folder_order))
folder_id = cur.lastrowid
print(f"Carpeta creada: id={folder_id}  '{FOLDER_NAME}'")

for dia in DIAS:
    cur.execute("""INSERT INTO routines (title, notes, owner_id, created_at, updated_at, folder_id)
                   VALUES (?,?,?, datetime('now'), datetime('now'), ?)""",
                (dia["title"], dia["notes"], OWNER, folder_id))
    rid = cur.lastrowid
    n_series = sum(len(e[3]) for e in dia["ejercicios"])
    print(f"  Rutina id={rid}: {dia['title']}  ({len(dia['ejercicios'])} ej / {n_series} series)")
    for order_index, (ex_id, rest, nota, set_list, _) in enumerate(dia["ejercicios"]):
        cur.execute("""INSERT INTO routine_exercises (routine_id, exercise_id, order_index, rest_seconds, note)
                       VALUES (?,?,?,?,?)""", (rid, ex_id, order_index, rest, nota))
        re_id = cur.lastrowid
        for set_number, set_type, target_reps in set_list:
            cur.execute("""INSERT INTO routine_sets (routine_exercise_id, set_number, set_type, target_kg, target_reps)
                           VALUES (?,?,?,?,?)""", (re_id, set_number, set_type, None, target_reps))

con.commit()
con.close()
print(f"OK - rutina '{FOLDER_NAME}' creada para emiliano.")
