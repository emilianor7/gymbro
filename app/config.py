import os
import secrets
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENV_FILE = ROOT / ".env"


def _load_env():
    """Carga .env si existe, sin dependencias externas."""
    if not ENV_FILE.exists():
        return
    for line in ENV_FILE.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k = k.strip()
        v = v.strip().strip('"').strip("'")
        os.environ.setdefault(k, v)


def _ensure_secret():
    """Si no hay JWT_SECRET, genera uno y lo persiste en .env."""
    if os.environ.get("JWT_SECRET"):
        return
    secret = secrets.token_urlsafe(48)
    os.environ["JWT_SECRET"] = secret
    with open(ENV_FILE, "a") as f:
        f.write(f"\nJWT_SECRET={secret}\n")
    print(f"[config] JWT_SECRET generado y guardado en {ENV_FILE}")


def _ensure_vapid():
    """Claves VAPID para Web Push: si faltan, se generan y persisten en .env."""
    if os.environ.get("VAPID_PRIVATE_KEY") and os.environ.get("VAPID_PUBLIC_KEY"):
        return
    try:
        from py_vapid import Vapid01, b64urlencode
        from cryptography.hazmat.primitives import serialization
    except ImportError:
        print("[config] pywebpush no instalado: avisos push deshabilitados")
        return
    v = Vapid01()
    v.generate_keys()
    priv = b64urlencode(v.private_key.private_numbers().private_value.to_bytes(32, "big"))
    pub = b64urlencode(v.public_key.public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint))
    os.environ["VAPID_PRIVATE_KEY"] = priv
    os.environ["VAPID_PUBLIC_KEY"] = pub
    with open(ENV_FILE, "a") as f:
        f.write(f"\nVAPID_PRIVATE_KEY={priv}\nVAPID_PUBLIC_KEY={pub}\n")
    print(f"[config] claves VAPID generadas y guardadas en {ENV_FILE}")


_load_env()
_ensure_secret()
_ensure_vapid()

JWT_SECRET: str = os.environ["JWT_SECRET"]
JWT_ALGORITHM: str = os.environ.get("JWT_ALGORITHM", "HS256")
JWT_EXPIRE_DAYS: int = int(os.environ.get("JWT_EXPIRE_DAYS", "30"))

API_HOST: str = os.environ.get("API_HOST", "0.0.0.0")
API_PORT: int = int(os.environ.get("API_PORT", "5999"))

# CORS: por defecto abierto a LAN. Si lo expones a internet poner una lista.
CORS_ORIGINS: list[str] = os.environ.get("CORS_ORIGINS", "*").split(",")

# Web Push (aviso de fin de descanso). El "sub" identifica al emisor ante
# los servicios de push (FCM, Mozilla...).
VAPID_PRIVATE_KEY: str = os.environ.get("VAPID_PRIVATE_KEY", "")
VAPID_PUBLIC_KEY: str = os.environ.get("VAPID_PUBLIC_KEY", "")
VAPID_SUB: str = os.environ.get("VAPID_SUB", "https://gymbro.lat")

# ============================================================
# MCP / Coach Claude
# ============================================================
# URL publica con la que Claude llega al server (sin barra final).
# En la Pi: PUBLIC_URL=https://gymbro.lat
PUBLIC_URL: str = os.environ.get("PUBLIC_URL", f"http://localhost:{API_PORT}").rstrip("/")
# Apagar el endpoint MCP sin tocar codigo: MCP_ENABLED=0
MCP_ENABLED: bool = os.environ.get("MCP_ENABLED", "1").lower() not in ("0", "false", "no")
# Zona horaria para mostrar fechas a Claude
APP_TZ: str = os.environ.get("APP_TZ", "America/Argentina/Buenos_Aires")
