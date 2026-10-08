"""Rutina de 5 dias v2 para emiliano (user_id=3). Reemplaza a la carpeta
"5 dias - Hombro cuidado".

Cambios de fondo respecto de la v1:
  - Sin crunches. El abdomen pasa a ser un calentamiento corto (anti-extension /
    anti-rotacion) al inicio de los dos dias de pierna.
  - Sin sentadilla libre (nunca la hubo): hack y prensa como base de cuadriceps.
  - Hack squat se muda al dia de cuadriceps; el jueves queda cadena posterior pura.
  - Mas volumen de pecho, espalda y deltoides posterior; RIR mas agresivo
    (2 en basicos, 1-2 en aislamientos) porque el RIR 3 de la v1 dejaba estimulo
    sobre la mesa.
  - Deltoides posterior fijo 2x/semana: ayuda al balance del hombro derecho.
  - Progresion por doble progresion explicita en las notas de cada dia.

Convencion de SUPERSERIES (el modelo no las soporta nativamente):
  - Los ejercicios de una superserie van CONSECUTIVOS en el order_index.
  - El primero (A1) lleva rest_seconds=0 y la nota arranca con "SUPERSERIE A1".
  - El segundo (A2) lleva el descanso real del bloque y la nota "SUPERSERIE A2".

Reutiliza los exercise_id que emiliano ya venia usando para no cortar el
historial ni la deteccion de PRs. Crea solo los que faltan (core sin crunch).

Idempotente-ish: aborta si ya existe la carpeta.
"""
import sqlite3

DB = "data/gym.db"
OWNER = 3
FOLDER_NAME = "5 dias - Hipertrofia v2"

INDICACIONES = (
    "RIR: basicos 2 / aislamientos 1-2. Descenso controlado 2-3 seg y rango completo. "
    "PROGRESION (doble progresion): quedate con el mismo peso hasta llegar al tope del rango "
    "de reps en TODAS las series; recien ahi subi el escalon minimo y volves al piso del rango. "
    "REGLA DE DOLOR (hombro derecho): si aparece dolor punzante, enganche, perdida de fuerza, "
    "no poder controlar el descenso o dolor nocturno nuevo, se suspende ese ejercicio ese dia. "
    "Molestia sorda que se va al calentar: seguis. Nada por encima de la cabeza, nada detras de la nuca."
)

CORE = (
    "CALENTAMIENTO DE ABDOMEN - 5 a 7 min, antes de las piernas. No busques fallo: "
    "es activacion del core para estabilizar la lumbar en hack, prensa y RDL. Sin descanso "
    "entre los tres, una vuelta y a la pierna."
)

# Ejercicios que faltan en el catalogo: (name, primary_muscle, equipment)
NUEVOS = [
    ("Bicho muerto (dead bug)", "ABDOMINALS", "BODYWEIGHT"),
    ("Plancha lateral", "ABDOMINALS", "BODYWEIGHT"),
    ("Pallof press en polea", "ABDOMINALS", "CABLE"),
    ("Bird dog", "ABDOMINALS", "BODYWEIGHT"),
]


def sets(n, reps):
    return [(i + 1, "NORMAL", reps) for i in range(n)]


def ss(letra, pos, otro, descanso_txt=None):
    if pos == 1:
        return f"SUPERSERIE {letra}1 - seguido y sin descanso con {otro}. "
    return f"SUPERSERIE {letra}2 - viene de {otro}. Recien al terminar esta, descansar {descanso_txt}. "


con = sqlite3.connect(DB)
con.execute("PRAGMA foreign_keys=ON")
cur = con.cursor()

existe = cur.execute(
    "SELECT id FROM routine_folders WHERE owner_id=? AND name=?", (OWNER, FOLDER_NAME)
).fetchone()
if existe:
    raise SystemExit(f"ABORTADO: ya existe la carpeta '{FOLDER_NAME}' (id={existe[0]}).")

ids = {}
for name, muscle, equip in NUEVOS:
    row = cur.execute(
        "SELECT id FROM exercises WHERE owner_id=? AND name=?", (OWNER, name)
    ).fetchone()
    if row:
        ids[name] = row[0]
        print(f"  (ya existia) {name} -> id={row[0]}")
        continue
    cur.execute(
        """INSERT INTO exercises (name, primary_muscle, secondary_muscles, equipment,
                                  is_custom, owner_id, created_at)
           VALUES (?,?,?,?,1,?, datetime('now'))""",
        (name, muscle, "[]", equip, OWNER),
    )
    ids[name] = cur.lastrowid
    print(f"  Ejercicio creado: {name} -> id={ids[name]}")

DEAD_BUG = ids["Bicho muerto (dead bug)"]
PLANCHA_LAT = ids["Plancha lateral"]
PALLOF = ids["Pallof press en polea"]
BIRD_DOG = ids["Bird dog"]

PLANCHA = 23  # del catalogo global

DIAS = [
    {
        "title": "Lunes - Upper A (pecho y espalda horizontal)",
        "notes": "Empuje horizontal + tiron horizontal, todo en linea comoda de hombro. "
                 "Los dos primeros son los que progresan: anota bien la carga. " + INDICACIONES,
        "ejercicios": [
            (52, 150, "4x8-10, RIR 2. Agarre neutro o semineutro, codos a 30-45 grados del cuerpo. "
                      "No bajes hasta que los codos queden muy detras del torso: ahi se pinza el hombro. "
                      "Bajada 3 seg, sin rebote en el pecho. Este es el ejercicio a progresar del dia.", sets(4, 9)),
            (38, 120, "4x10-12, RIR 2. Jala con el codo, aprieta omoplato 1 seg y vuelve controlado "
                      "hasta el estiramiento completo del dorsal. Codos cerca del cuerpo, sin llevarlos "
                      "exageradamente detras del torso.", sets(4, 11)),
            (41, 0, ss("A", 1, "el vuelo posterior") +
                    "3x12-15, RIR 1-2. Recorrido CORTO y controlado: freno cuando las manos llegan a la "
                    "linea del torso, no busques abrir mas. Aprieta 1 seg en el cierre.", sets(3, 13)),
            (91, 90, ss("A", 2, "las aperturas", "90 seg") +
                     "3x15-20, RIR 1-2. Deltoides posterior. Codos casi fijos, empuja con el codo hacia atras, "
                     "sin encoger el trapecio. Peso liviano y muchas reps: esto le hace bien al hombro.", sets(3, 17)),
            (32, 0, ss("B", 1, "el vuelo lateral") +
                    "3x12-15, RIR 1-2. Codos quietos al costado, extension completa y vuelta controlada "
                    "sin abrir los codos.", sets(3, 13)),
            (77, 75, ss("B", 2, "el pushdown", "75 seg") +
                     "3x15-20, RIR 2. SOLO si no duele. Brazo ligeramente adelantado (plano escapular), "
                     "sin superar el rango comodo y sin impulso. Peso chico, es un deltoides no un ego lift.", sets(3, 17)),
        ],
    },
    {
        "title": "Martes - Piernas A (cuadriceps)",
        "notes": "Cuadriceps. Los tres primeros del listado son el calentamiento de abdomen. "
                 "En hack y prensa descansos largos: aca podes apretar. " + CORE + " " + INDICACIONES,
        "ejercicios": [
            (DEAD_BUG, 0, "CALENTAMIENTO 1/3. 2x10 POR LADO, sin descanso. Lumbar pegada al piso todo el tiempo, "
                          "baja brazo y pierna opuestos lento, exhalando. Si la lumbar se despega, acorta el recorrido.", sets(2, 10)),
            (PLANCHA, 0, "CALENTAMIENTO 2/3. 2x40 SEGUNDOS (el numero de reps son segundos). "
                         "Gluteo y abdomen apretados, pelvis metida, sin hundir la cadera. Cortala si pierde la forma.", sets(2, 40)),
            (PALLOF, 60, "CALENTAMIENTO 3/3. 2x12 POR LADO. De costado a la polea, manos al pecho y extendes "
                         "al frente resistiendo la rotacion. Pausa 2 seg afuera. Descansa 60 seg y arranca la pierna.", sets(2, 12)),
            (46, 180, "4x8-10, RIR 2. Descanso 2-3 min. Bajada 3 seg, profundo hasta donde la pelvis no se enrolle, "
                      "espalda pegada al respaldo. Las series livianas de entrada NO cuentan. "
                      "Este es el ejercicio a progresar del dia.", sets(4, 9)),
            (18, 150, "3x10-12, RIR 2. Pies medios, ancho de hombros. Rango completo sin despegar la cola del respaldo "
                      "y sin trancar la rodilla arriba. Bajada controlada.", sets(3, 11)),
            (21, 0, ss("A", 1, "el curl femoral acostado") +
                    "3x12-15, RIR 1. Pausa 1 seg arriba apretando, bajada 3 seg. Podes terminar la ultima serie "
                    "con 4-5 parciales en la parte de abajo.", sets(3, 13)),
            (20, 90, ss("A", 2, "la extension de cuadriceps", "90 seg") +
                     "3x12-15, RIR 1-2. Cadera pegada al banco, sin arquear la lumbar para levantar mas. "
                     "Bajada lenta hasta el estiramiento completo.", sets(3, 13)),
            (36, 90, "4x12-15, RIR 1. Estiramiento profundo abajo con pausa de 1 seg, subida alta. "
                     "Sin rebote: el rebote del tendon te ahorra el trabajo que buscas.", sets(4, 13)),
        ],
    },
    {
        "title": "Miercoles - Brazos y deltoides",
        "notes": "Dia amable para la articulacion: todo codo y deltoides, en superseries. "
                 "Aca si vas cerca del fallo (RIR 1). El vuelo lateral entra SOLO si el lunes fue indoloro. " + INDICACIONES,
        "ejercicios": [
            (14, 0, ss("A", 1, "la extension de triceps en maquina") +
                    "3x10-12, RIR 1-2. Si hay predicador en maquina, mejor que la barra Z. Codos apoyados y fijos, "
                    "no despegues los hombros del apoyo. Baja hasta el estiramiento completo.", sets(3, 11)),
            (88, 90, ss("A", 2, "el curl predicador", "90 seg") +
                     "3x10-12, RIR 1-2. Codos quietos, extension completa, vuelta controlada.", sets(3, 11)),
            (83, 0, ss("B", 1, "el triceps a una mano") +
                    "3x12-15, RIR 1-2. Curl martillo con soga: agarre neutro, codos pegados, cero balanceo. "
                    "Es el que mas te engrosa el braquial y el antebrazo.", sets(3, 13)),
            (80, 90, ss("B", 2, "el curl martillo", "90 seg") +
                     "3x12-15 POR BRAZO, RIR 1-2. Brazo junto al cuerpo. Nada de extensiones por encima de la cabeza.", sets(3, 13)),
            (77, 0, ss("C", 1, "el vuelo posterior") +
                    "3x15-20, RIR 2. Solo si el lunes fue indoloro. Brazo ligeramente adelantado, sin impulso.", sets(3, 17)),
            (91, 75, ss("C", 2, "el vuelo lateral", "75 seg") +
                     "3x15-20, RIR 1-2. Deltoides posterior. Este NO se saca aunque el lateral moleste: "
                     "es el que te compensa el hombro adelantado.", sets(3, 17)),
            (31, 75, "2x10-12, RIR 1. Curl inclinado o en polea por detras del cuerpo: el biceps trabaja en "
                     "estiramiento, que es donde mas crece. Si el banco muy inclinado te tira del hombro, "
                     "subi el respaldo o hacelo en polea. Codos fijos.", sets(2, 11)),
        ],
    },
    {
        "title": "Jueves - Piernas B (femorales y gluteos)",
        "notes": "Cadena posterior. Los tres primeros del listado son el calentamiento de abdomen. "
                 "RDL con descansos de hasta 3 min. " + CORE + " " + INDICACIONES,
        "ejercicios": [
            (PLANCHA_LAT, 0, "CALENTAMIENTO 1/3. 2x30 SEGUNDOS POR LADO (el numero de reps son segundos). "
                             "Cadera bien alta, cuerpo en linea. Apoya en el antebrazo, no en la mano, "
                             "para no cargar el hombro.", sets(2, 30)),
            (BIRD_DOG, 0, "CALENTAMIENTO 2/3. 2x10 POR LADO. En cuatro apoyos, extendes brazo y pierna opuestos "
                          "sin que la cadera rote. Pausa 2 seg. Movimiento lento.", sets(2, 10)),
            (PALLOF, 60, "CALENTAMIENTO 3/3. 2x12 POR LADO. Resisti la rotacion, pausa 2 seg afuera. "
                         "Descansa 60 seg y arranca con el RDL.", sets(2, 12)),
            (112, 180, "4x8-10, RIR 2. Descanso 2-3 min. Usa straps: los brazos SOLO sostienen la carga, "
                       "no tires con los hombros. Bisagra de cadera, espalda neutra, baja hasta el estiramiento "
                       "del femoral sin perder la curva lumbar. Este es el ejercicio a progresar del dia.", sets(4, 9)),
            (44, 120, "3x8-10, RIR 1-2. Acomoda el banco a la altura de las escapulas y meti el menton para que "
                      "los hombros no queden forzados hacia atras. Pausa 1 seg arriba apretando el gluteo, "
                      "sin hiperextender la lumbar.", sets(3, 9)),
            (34, 120, "3x10-12 POR PIERNA, RIR 2. En Smith, con el torso inclinado adelante y el pie adelantado: "
                      "asi se lleva el gluteo en estiramiento. Empuja con el talon. Bajada controlada.", sets(3, 11)),
            (89, 0, ss("A", 1, "los abductores") +
                    "3x12-15, RIR 1. Curl femoral SENTADO (mejor que acostado: el femoral trabaja estirado desde la cadera). "
                    "Pausa 1 seg en la contraccion, bajada 3 seg.", sets(3, 13)),
            (49, 90, ss("A", 2, "el curl femoral sentado", "90 seg") +
                     "3x15-20, RIR 1. Torso levemente adelantado, abri con control y volve sin dejar que la maquina "
                     "te cierre de golpe.", sets(3, 17)),
            (48, 75, "4x15-20, RIR 1. Gemelo sentado (apunta al soleo). Estiramiento completo abajo con pausa 1 seg, "
                     "subida alta, sin rebote.", sets(4, 17)),
        ],
    },
    {
        "title": "Viernes - Upper B (espalda vertical y pecho inclinado)",
        "notes": "Segundo upper: jalon vertical + empuje inclinado, todo en maquina y en rango comodo. " + INDICACIONES,
        "ejercicios": [
            (5, 120, "4x10-12, RIR 2. Agarre neutro cerrado, NUNCA detras de la nuca. Arriba manten tension: "
                     "no te dejes colgar del todo al final del recorrido. Jala con el codo hacia la cadera. "
                     "Este es el ejercicio a progresar del dia.", sets(4, 11)),
            (111, 120, "4x10-12, RIR 2. Inclinacion moderada (30 grados; mas alto castiga el hombro). "
                       "Agarre neutro o semineutro. Estimulo limpio, no cargas maximas.", sets(4, 11)),
            (29, 120, "4x10-12, RIR 2. Agarre neutro, codos cerca del cuerpo. Estira bien adelante al volver "
                      "(deja que el omoplato se abra) y aprieta 1 seg atras.", sets(4, 11)),
            (84, 0, ss("A", 1, "la extension de triceps en maquina") +
                    "3x10-12, RIR 1-2. Alternado sentado. Codos pegados al torso, sin balanceo, bajada 3 seg.", sets(3, 11)),
            (88, 90, ss("A", 2, "el curl alternado", "90 seg") +
                     "3x12-15, RIR 1-2. Codos pegados, extension completa y vuelta controlada.", sets(3, 13)),
            (77, 75, "2x15-20, RIR 2. SOLO si fue indoloro durante TODA la semana. Brazo ligeramente adelantado, "
                     "sin impulso. Si aparece molestia, se elimina del plan y lo hablamos.", sets(2, 17)),
        ],
    },
]

row = cur.execute(
    "SELECT COALESCE(MAX(order_index),-1)+1 FROM routine_folders WHERE owner_id=?", (OWNER,)
).fetchone()
folder_order = row[0]

cur.execute(
    "INSERT INTO routine_folders (name, owner_id, order_index, created_at) VALUES (?,?,?, datetime('now'))",
    (FOLDER_NAME, OWNER, folder_order),
)
folder_id = cur.lastrowid
print(f"Carpeta creada: id={folder_id}  '{FOLDER_NAME}'")

for dia in DIAS:
    cur.execute(
        """INSERT INTO routines (title, notes, owner_id, created_at, updated_at, folder_id)
           VALUES (?,?,?, datetime('now'), datetime('now'), ?)""",
        (dia["title"], dia["notes"], OWNER, folder_id),
    )
    rid = cur.lastrowid
    n_series = sum(len(s) for _, _, _, s in dia["ejercicios"])
    print(f"  Rutina id={rid}: {dia['title']}  ({len(dia['ejercicios'])} ej / {n_series} series)")
    for order_index, (ex_id, rest, nota, set_list) in enumerate(dia["ejercicios"]):
        cur.execute(
            """INSERT INTO routine_exercises (routine_id, exercise_id, order_index, rest_seconds, note)
               VALUES (?,?,?,?,?)""",
            (rid, ex_id, order_index, rest, nota),
        )
        re_id = cur.lastrowid
        for set_number, set_type, target_reps in set_list:
            cur.execute(
                """INSERT INTO routine_sets (routine_exercise_id, set_number, set_type, target_kg, target_reps)
                   VALUES (?,?,?,?,?)""",
                (re_id, set_number, set_type, None, target_reps),
            )

con.commit()
con.close()
print("OK - rutina '5 dias - Hipertrofia v2' creada para emiliano.")
