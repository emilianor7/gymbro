"""Rutina de 3 dias v2 para marina (user_id=9): pierna y gluteo, hipertrofia.

Contexto: los otros 2 dias de la semana hace funcional (buen estado fisico,
el tren superior y el acondicionamiento ya lo cubre ahi). Por eso los 3 dias
de gym priorizan el tren inferior, con un poco de tren superior en el dia 2:
  - Dia 1: gluteo pesado (hip thrust + bisagra).
  - Dia 2: cuadriceps + tren superior (basicos de pierna solos, superseries
    de jalon/press inclinado y remo/laterales intercaladas).
  - Dia 3: gluteo + femoral (sumo, unilaterales, abductores, gemelo).
Gluteo ~3x/semana, cuadriceps y femoral ~2x/semana.

No toca la carpeta anterior "Plan 3 dias (Pierna + Gluteo)": se crea una nueva.
Reutiliza los exercise_id que marina ya venia usando (historial y PRs intactos).
Crea solo "Peso Muerto Rumano con Barra" (para progresar mas alla de las mancuernas).

Superseries: misma convencion que la v2 de emiliano (A1 con rest 0, A2 con el
descanso real del bloque).

Idempotente-ish: aborta si ya existe la carpeta.
"""
import sqlite3

DB = "data/gym.db"
OWNER = 9
FOLDER_NAME = "Plan 3 dias v2 - Pierna y Gluteo (hipertrofia)"

INDICACIONES = (
    "RIR: basicos 2 (te quedan 2 reps en el tanque) / aislamientos 1 (casi al fallo). "
    "Bajada controlada 2-3 seg y rango completo. "
    "PROGRESION (doble progresion): mismo peso hasta llegar al tope del rango de reps en TODAS "
    "las series; recien ahi subi el escalon minimo y volves al piso del rango. "
    "Antes del primer ejercicio: 5 min de bici/eliptico + 2 series livianas de aproximacion (no cuentan)."
)

NUEVOS = [
    # (name, primary_muscle, secondary_muscles, equipment, image_path)
    ("Peso Muerto Rumano con Barra", "HAMSTRINGS", '["glutes", "lower_back"]', "BARBELL",
     "/static/exercise_media/rR0LJzx.gif"),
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
for name, muscle, secondary, equip, img in NUEVOS:
    row = cur.execute(
        "SELECT id FROM exercises WHERE owner_id=? AND name=?", (OWNER, name)
    ).fetchone()
    if row:
        ids[name] = row[0]
        print(f"  (ya existia) {name} -> id={row[0]}")
        continue
    cur.execute(
        """INSERT INTO exercises (name, primary_muscle, secondary_muscles, equipment,
                                  is_custom, owner_id, image_path, created_at)
           VALUES (?,?,?,?,1,?,?, datetime('now'))""",
        (name, muscle, secondary, equip, OWNER, img),
    )
    ids[name] = cur.lastrowid
    print(f"  Ejercicio creado: {name} -> id={ids[name]}")

RDL_BARRA = ids["Peso Muerto Rumano con Barra"]

HIP_THRUST = 94
HIP_THRUST_UNI = 95
ABD_MAQUINA = 96
ABD_POLEA = 97
PATADA_POLEA = 98
SUMO = 101
BULGARAS = 102
ESTOCADAS_CAMINANDO = 103
CURL_FEM_SENTADO = 107
SPLIT_SMITH = 119
SENTADILLA = 17
PRENSA = 18
EXTENSION = 21
CURL_FEM_ACOSTADO = 20
GEMELOS = 22
JALON = 5
PRESS_INCLINADO = 2
REMO = 6
LATERALES = 10

DIAS = [
    {
        "title": "Dia 1 - Gluteo pesado (hip thrust + bisagra)",
        "notes": "El dia mas importante para el gluteo. El hip thrust es el ejercicio a progresar: "
                 "anota bien la carga. Si la semana tuvo funcional pesado de piernas el dia anterior, "
                 "mantene la carga y no busques record. " + INDICACIONES,
        "ejercicios": [
            (HIP_THRUST, 150, "4x8-10, RIR 2. Descanso 2-3 min. Referencia: venias con 95 kg x10, arranca ahi "
                              "y progresa. Escapulas en el banco, menton metido, tibias verticales arriba. "
                              "Pausa 2 seg arriba apretando gluteo, pelvis en retroversion (costillas abajo), "
                              "sin arquear la lumbar. Este es el ejercicio a progresar del dia.", sets(4, 9)),
            (RDL_BARRA, 120, "3x8-10, RIR 2. NUEVO: reemplaza al rumano con mancuernas. Arranca con la barra "
                             "sola o 20-30 kg para agarrar la tecnica. Rodillas semiflexionadas y fijas, "
                             "cadera bien atras, barra pegada a las piernas. Baja hasta sentir el femoral "
                             "estirado (mitad de tibia aprox.) sin perder la curva lumbar. Bajada 3 seg.", sets(3, 9)),
            (BULGARAS, 90, "3x10-12 POR PIERNA, RIR 2. Version gluteo: torso inclinado adelante ~30 grados "
                           "y pie delantero bien adelantado. Baja profundo, empuja con todo el pie (talon). "
                           "Referencia: 9 kg por mano. Empeza siempre con la pierna mas debil.", sets(3, 11)),
            (ABD_MAQUINA, 0, ss("A", 1, "la patada de gluteo") +
                             "3x15-20, RIR 1. Torso inclinado adelante (sesga gluteo medio/superior). "
                             "Pausa 1 seg abierta, vuelta lenta sin que la maquina te cierre de golpe.", sets(3, 17)),
            (PATADA_POLEA, 75, ss("A", 2, "los abductores", "75 seg") +
                               "3x12-15 POR LADO, RIR 1. Torso inclinado apoyado, pierna casi extendida "
                               "hacia atras y un poco afuera. El movimiento sale del gluteo, NO de la lumbar. "
                               "Pausa 1 seg arriba.", sets(3, 13)),
        ],
    },
    {
        "title": "Dia 2 - Cuadriceps + tren superior",
        "notes": "Dia mixto: los basicos de pierna van solos y pesados; el tren superior se intercala "
                 "en superseries para que las piernas descansen mientras trabajas arriba. "
                 "Si el funcional del dia anterior fue fuerte de brazos/espalda, baja un escalon en el "
                 "tren superior (la prioridad es la pierna). " + INDICACIONES,
        "ejercicios": [
            (SENTADILLA, 150, "4x6-8, RIR 2. Descanso 2-3 min. Referencia: venias con 55 kg x10, asi que en "
                              "6-8 reps tenes margen para subir (proba 60 kg). Pies ancho de hombros, puntas "
                              "levemente afuera, baja profundo manteniendo el torso firme. Rodillas siguen la "
                              "linea de los pies. Este es el ejercicio a progresar del dia.", sets(4, 7)),
            (PRENSA, 120, "3x10-12, RIR 2. Pies ALTOS y un poco abiertos en la plataforma (mas gluteo y "
                          "aductor). Baja profundo sin despegar la cola del asiento, sin trabar la rodilla "
                          "arriba. Referencia: 60 kg x12, subi carga.", sets(3, 11)),
            (JALON, 0, ss("A", 1, "el press inclinado") +
                       "3x10-12, RIR 2. Pecho afuera, jala con los codos hacia los bolsillos y lleva la barra "
                       "al esternon. Arriba estira completo sin soltar la tension. Referencia: 30 kg x10.", sets(3, 11)),
            (PRESS_INCLINADO, 90, ss("A", 2, "el jalon", "90 seg") +
                                  "3x10-12, RIR 2. Banco a 30 grados, omoplatos juntos y pecho afuera. Mancuernas "
                                  "bajan a los costados del pecho en 2-3 seg. Referencia: 9 kg x12, proba 10.", sets(3, 11)),
            (SPLIT_SMITH, 90, "3x10-12 POR PIERNA, RIR 2. Paso largo, bajada vertical controlada hasta que la "
                              "rodilla de atras casi toque el piso. Empuja con el talon delantero.", sets(3, 11)),
            (REMO, 0, ss("B", 1, "las elevaciones laterales") +
                      "3x10-12, RIR 2. Torso quieto, jala con el codo hacia el ombligo y aprieta omoplatos 1 seg. "
                      "Vuelta controlada hasta estirar la espalda. Referencia: 20 kg x12, subi carga.", sets(3, 11)),
            (LATERALES, 75, ss("B", 2, "el remo", "75 seg") +
                            "3x12-15, RIR 1. Codo apenas flexionado, subi hasta la altura del hombro llevando el codo, "
                            "sin encoger el trapecio ni balancear. Peso chico, calidad.", sets(3, 13)),
            (EXTENSION, 60, "3x12-15, RIR 1. Pausa 1 seg arriba con el cuadriceps duro, bajada 3 seg. "
                            "Referencia: 40 kg x15, subi un escalon.", sets(3, 13)),
        ],
    },
    {
        "title": "Dia 3 - Gluteo + femoral",
        "notes": "Cadena posterior y trabajo unilateral. El sumo es el pesado del dia; despues, "
                 "volumen de gluteo con descansos mas cortos. " + INDICACIONES,
        "ejercicios": [
            (SUMO, 150, "3x8-10, RIR 2. Descanso 2-3 min. Postura ancha, puntas afuera, rodillas empujan "
                        "hacia afuera. Pecho arriba, barra pegada al cuerpo, empuja el piso y cerra con el "
                        "gluteo arriba sin hiperextender. Arranca conservadora (40-50 kg) y progresa. "
                        "Este es el ejercicio a progresar del dia.", sets(3, 9)),
            (HIP_THRUST_UNI, 90, "3x10-12 POR PIERNA, RIR 1-2. Con mancuerna/disco sobre la cadera o peso corporal "
                                 "si recien empezas. Pierna libre flexionada arriba. Pausa 2 seg arriba sin "
                                 "rotar la pelvis.", sets(3, 11)),
            (ESTOCADAS_CAMINANDO, 90, "3x12 POR PIERNA, RIR 2. Pasos LARGOS y torso levemente inclinado "
                                      "(mas gluteo). Controla la bajada, sin golpear la rodilla en el piso.", sets(3, 12)),
            (CURL_FEM_SENTADO, 75, "4x10-12, RIR 1. Mejor que el acostado para crecer: el femoral trabaja estirado "
                                   "desde la cadera. Pausa 1 seg en la contraccion, bajada 3 seg. "
                                   "Referencia: 45 kg x12, subi un escalon.", sets(4, 11)),
            (ABD_MAQUINA, 0, ss("A", 1, "los gemelos") +
                             "3x20 + parciales, RIR 0-1. Torso erguido esta vez. Cuando no salgan mas completas, "
                             "segui con 5-8 parciales abiertas.", sets(3, 20)),
            (GEMELOS, 60, ss("A", 2, "los abductores", "60 seg") +
                          "3x12-15, RIR 1. Estiramiento completo abajo con pausa 1 seg, subida alta, "
                          "sin rebote. Referencia: 30 kg x15, subi carga.", sets(3, 13)),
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
    print(f"  Rutina id={rid}: {dia['title']}")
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
print("OK - rutina de 3 dias v2 creada para marina.")
