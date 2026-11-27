"""Smoke test E2E del conector MCP (OAuth + tools).

Asume la API corriendo en BASE con PUBLIC_URL=BASE, catalogo seeded y un usuario
con ai_enabled. Uso:
    python test_mcp.py <username> <password>
No borra nada salvo lo que crea (rutina y nota de prueba). Deja una sesion finalizada de prueba.
"""
import base64
import hashlib
import json
import secrets
import sys
from urllib.parse import parse_qs, urlparse

import requests

BASE = "http://127.0.0.1:5999"
USER, PWD = sys.argv[1], sys.argv[2]
REDIRECT = "http://127.0.0.1:9/callback"


def ok(r, code=None):
    if code:
        assert r.status_code == code, f"esperado {code}, recibido {r.status_code}: {r.text[:500]}"
    else:
        assert r.ok, f"{r.status_code}: {r.text[:500]}"
    return r


# ---------------- discovery ----------------
r = requests.get(f"{BASE}/mcp", headers={"Accept": "application/json, text/event-stream"})
assert r.status_code == 401, r.status_code
print("OK /mcp sin token -> 401:", r.headers.get("www-authenticate"))
prm = ok(requests.get(f"{BASE}/.well-known/oauth-protected-resource/mcp")).json()
asm = ok(requests.get(f"{BASE}/.well-known/oauth-authorization-server")).json()
print("OK metadata:", prm["resource"], asm["authorization_endpoint"], asm["token_endpoint"])

# ---------------- DCR ----------------
client = ok(requests.post(asm["registration_endpoint"], json={
    "client_name": "smoke", "redirect_uris": [REDIRECT],
    "grant_types": ["authorization_code", "refresh_token"], "response_types": ["code"],
    "token_endpoint_auth_method": "none",
}), 201).json()
cid = client["client_id"]
print("OK register client", cid)

# ---------------- authorize + login ----------------
verifier = secrets.token_urlsafe(48)
challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
r = ok(requests.get(asm["authorization_endpoint"], params={
    "response_type": "code", "client_id": cid, "redirect_uri": REDIRECT, "state": "xyz",
    "code_challenge": challenge, "code_challenge_method": "S256", "resource": prm["resource"],
}, allow_redirects=False), 302)
login_url = r.headers["location"]
req_id = parse_qs(urlparse(login_url).query)["req"][0]
ok(requests.get(login_url))
r = ok(requests.post(f"{BASE}/oauth/login", data={"req": req_id, "username": USER, "password": "mal"}))
assert "incorrectos" in r.text
print("OK login con password incorrecto rechazado")
r = ok(requests.post(f"{BASE}/oauth/login", data={"req": req_id, "username": USER, "password": PWD},
                     allow_redirects=False), 302)
q = parse_qs(urlparse(r.headers["location"]).query)
assert q["state"] == ["xyz"]
code = q["code"][0]
print("OK login -> code")

tok = ok(requests.post(asm["token_endpoint"], data={
    "grant_type": "authorization_code", "code": code, "redirect_uri": REDIRECT,
    "client_id": cid, "code_verifier": verifier, "resource": prm["resource"],
})).json()
r = requests.post(asm["token_endpoint"], data={
    "grant_type": "authorization_code", "code": code, "redirect_uri": REDIRECT,
    "client_id": cid, "code_verifier": verifier,
})
assert r.status_code == 400, "el code no debe poder reusarse"
print("OK token; code no reutilizable")

# ---------------- JSON-RPC ----------------
H = {"Authorization": f"Bearer {tok['access_token']}", "Accept": "application/json, text/event-stream",
     "Content-Type": "application/json"}
_id = 0


def rpc(method, params=None, headers=None):
    global _id
    _id += 1
    r = ok(requests.post(f"{BASE}/mcp", headers=headers or H,
                         json={"jsonrpc": "2.0", "id": _id, "method": method, "params": params or {}}))
    body = r.json()
    assert "error" not in body, body
    return body["result"]


init = rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                          "clientInfo": {"name": "smoke", "version": "0"}})
H["MCP-Protocol-Version"] = init["protocolVersion"]
print("OK initialize", init["serverInfo"]["name"], init["protocolVersion"])
tools = [t["name"] for t in rpc("tools/list")["tools"]]
print(f"OK {len(tools)} tools:", ", ".join(tools))


def call(name, **args):
    res = rpc("tools/call", {"name": name, "arguments": args})
    if res.get("isError"):
        raise AssertionError(f"{name}: {res['content']}")
    if "structuredContent" in res:
        sc = res["structuredContent"]
        return sc.get("result", sc) if isinstance(sc, dict) and set(sc) == {"result"} else sc
    return json.loads(res["content"][0]["text"])


res = call("resumen")
print("OK resumen:", res["usuario"], res["unidad"], len(res["rutinas"]), "rutinas")

bench = call("buscar_ejercicios", texto="press banca")
assert bench, "no hay 'press banca' en el catalogo (correr seed.py)"
ex1 = bench[0]["ejercicio_id"]
squat = call("buscar_ejercicios", texto="sentadilla")[0]["ejercicio_id"]

r = call("crear_rutina", titulo="SMOKE MCP")
rid = r["rutina_id"]
r = call("agregar_ejercicio_rutina", rutina_id=rid, ejercicio_id=ex1,
         series=[{"kg": 60, "reps": 10}] * 3, descanso_seg=120)
item = r["ejercicios"][0]["item_id"]
r = call("agregar_ejercicio_rutina", rutina_id=rid, ejercicio_id=squat,
         series=[{"kg": 80, "reps": 8}] * 3, posicion=1)
assert r["ejercicios"][0]["ejercicio_id"] == squat
r = call("modificar_ejercicio_rutina", item_id=item, series=[{"kg": 20, "reps": 12, "tipo": "warmup"}]
         + [{"kg": 70, "reps": 8}] * 4, nota="bajar controlado")
e = next(x for x in r["ejercicios"] if x["item_id"] == item)
assert len(e["series"]) == 5 and e["series"][1]["kg"] == 70 and e["nota"] == "bajar controlado"
r = call("modificar_ejercicio_rutina", item_id=item, series=[{"kg": 72.5, "reps": 6}] * 2)
e = next(x for x in r["ejercicios"] if x["item_id"] == item)
assert [s["kg"] for s in e["series"]] == [72.5, 72.5]
print("OK crear/agregar/modificar rutina")

# error de dominio -> isError
res = rpc("tools/call", {"name": "ver_rutina", "arguments": {"rutina_id": 999999}})
assert res.get("isError"), res
print("OK error de dominio:", res["content"][0]["text"][:80])

s = call("iniciar_sesion", rutina_id=rid)
sid = s["sesion_id"]
for ex in s["ejercicios"]:
    for st in ex["series"]:
        call("registrar_serie", set_id=st["set_id"], reps=(st["reps"] or 0), rpe=8)
call("agregar_serie_sesion", item_sesion_id=s["ejercicios"][0]["item_sesion_id"], kg=60, reps=12)
act = call("sesion_activa")
assert act["sesion_id"] == sid
fin = call("finalizar_sesion", sesion_id=sid, notas="smoke test")
assert fin["fin"] and fin["volumen_kg"] > 0
print("OK sesion en vivo, volumen", fin["volumen_kg"])

h = call("historial_ejercicio", ejercicio_id=ex1)
assert h["sesiones"] and h["record"]
p = call("analizar_progresion", rutina_id=rid)
print("OK historial / progresion:", h["record"], p[0]["ejercicio"], p[0]["series_top_recientes"][:1])

n = call("guardar_nota_coach", texto="smoke: objetivo hipertrofia")
assert any(x["nota_id"] == n["nota_id"] for x in call("resumen")["notas_coach"])
call("borrar_nota_coach", nota_id=n["nota_id"])
call("borrar_rutina", rutina_id=rid)
print("OK notas + borrar rutina")

# ---------------- refresh + revoke ----------------
tok2 = ok(requests.post(asm["token_endpoint"], data={
    "grant_type": "refresh_token", "refresh_token": tok["refresh_token"], "client_id": cid,
})).json()
r = requests.post(asm["token_endpoint"], data={
    "grant_type": "refresh_token", "refresh_token": tok["refresh_token"], "client_id": cid,
})
assert r.status_code == 400, "el refresh viejo debe quedar invalidado (rotacion)"
r = requests.post(f"{BASE}/mcp", headers=H, json={"jsonrpc": "2.0", "id": 99, "method": "tools/list"})
assert r.status_code == 401, "el access viejo debe quedar revocado al rotar"
H["Authorization"] = f"Bearer {tok2['access_token']}"
rpc("tools/list")
print("OK refresh con rotacion")

print("\nTODO OK")
