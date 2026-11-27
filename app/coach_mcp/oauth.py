"""
Servidor de autorizacion OAuth 2.1 minimo para el conector MCP de Claude.

Flujo:
  1. claude.ai se registra solo (Dynamic Client Registration, /register).
  2. Redirige al usuario a /authorize -> lo mandamos a /oauth/login (form propio).
  3. El usuario pone su user/password de GymBro -> emitimos un code y volvemos a claude.ai.
  4. claude.ai cambia el code por access + refresh token en /token (PKCE lo valida el SDK).

Clientes y tokens se guardan en SQLite (solo el sha256 de cada token).
Los pedidos de login pendientes y los codes viven en memoria: duran minutos.
"""
import hashlib
import html
import secrets
import threading
import time
from dataclasses import dataclass
from typing import Optional

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlmodel import Session, select

from mcp.server.auth.provider import (
    AccessToken,
    AuthorizationCode,
    AuthorizationParams,
    OAuthAuthorizationServerProvider,
    RefreshToken,
    TokenError,
    construct_redirect_uri,
)
from mcp.shared.auth import OAuthClientInformationFull, OAuthToken as OAuthTokenOut

from ..config import PUBLIC_URL
from ..crud import users as users_crud
from ..database import engine
from ..models import OAuthClient, OAuthToken

ACCESS_TTL = 24 * 3600          # 1 dia
REFRESH_TTL = 180 * 24 * 3600   # 6 meses, rota en cada refresh
CODE_TTL = 300
PENDING_TTL = 600

# anti fuerza bruta del form de login: por IP
MAX_FAILS = 8
FAIL_WINDOW = 900


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


@dataclass
class _Pending:
    client_id: str
    params: AuthorizationParams
    expires_at: float


class GymBroOAuthProvider(OAuthAuthorizationServerProvider[AuthorizationCode, RefreshToken, AccessToken]):
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._pending: dict[str, _Pending] = {}
        self._codes: dict[str, AuthorizationCode] = {}
        self._fails: dict[str, list[float]] = {}

    # ---------------- housekeeping ----------------
    def _gc(self) -> None:
        now = time.time()
        with self._lock:
            for k in [k for k, v in self._pending.items() if v.expires_at < now]:
                del self._pending[k]
            for k in [k for k, v in self._codes.items() if v.expires_at < now]:
                del self._codes[k]
            for ip in list(self._fails):
                self._fails[ip] = [t for t in self._fails[ip] if now - t < FAIL_WINDOW]
                if not self._fails[ip]:
                    del self._fails[ip]

    def is_blocked(self, ip: str) -> bool:
        self._gc()
        return len(self._fails.get(ip, [])) >= MAX_FAILS

    def register_fail(self, ip: str) -> None:
        with self._lock:
            self._fails.setdefault(ip, []).append(time.time())

    # ---------------- clientes ----------------
    async def get_client(self, client_id: str) -> Optional[OAuthClientInformationFull]:
        with Session(engine) as db:
            row = db.get(OAuthClient, client_id)
            if not row:
                return None
            return OAuthClientInformationFull.model_validate_json(row.data)

    async def register_client(self, client_info: OAuthClientInformationFull) -> None:
        with Session(engine) as db:
            db.merge(OAuthClient(client_id=client_info.client_id, data=client_info.model_dump_json()))
            db.commit()

    # ---------------- authorize -> login propio ----------------
    async def authorize(self, client: OAuthClientInformationFull, params: AuthorizationParams) -> str:
        self._gc()
        req_id = secrets.token_urlsafe(24)
        with self._lock:
            self._pending[req_id] = _Pending(
                client_id=client.client_id,
                params=params,
                expires_at=time.time() + PENDING_TTL,
            )
        return f"{PUBLIC_URL}/oauth/login?req={req_id}"

    def get_pending(self, req_id: str) -> Optional[_Pending]:
        self._gc()
        return self._pending.get(req_id)

    def complete_login(self, req_id: str, user_id: int) -> str:
        """Emite el authorization code y devuelve la URL de vuelta al cliente."""
        with self._lock:
            pending = self._pending.pop(req_id, None)
        if pending is None:
            raise KeyError("pedido vencido")
        p = pending.params
        code = secrets.token_urlsafe(32)
        with self._lock:
            self._codes[code] = AuthorizationCode(
                code=code,
                scopes=p.scopes or [],
                expires_at=time.time() + CODE_TTL,
                client_id=pending.client_id,
                code_challenge=p.code_challenge,
                redirect_uri=p.redirect_uri,
                redirect_uri_provided_explicitly=p.redirect_uri_provided_explicitly,
                resource=p.resource,
                subject=str(user_id),
            )
        return construct_redirect_uri(str(p.redirect_uri), code=code, state=p.state)

    def deny(self, req_id: str) -> Optional[str]:
        with self._lock:
            pending = self._pending.pop(req_id, None)
        if pending is None:
            return None
        p = pending.params
        return construct_redirect_uri(
            str(p.redirect_uri), error="access_denied", error_description="cancelado por el usuario", state=p.state
        )

    # ---------------- codes ----------------
    async def load_authorization_code(
        self, client: OAuthClientInformationFull, authorization_code: str
    ) -> Optional[AuthorizationCode]:
        self._gc()
        code = self._codes.get(authorization_code)
        if code and code.client_id == client.client_id:
            return code
        return None

    async def exchange_authorization_code(
        self, client: OAuthClientInformationFull, authorization_code: AuthorizationCode
    ) -> OAuthTokenOut:
        with self._lock:
            code = self._codes.pop(authorization_code.code, None)
        if code is None:
            raise TokenError("invalid_grant", "code ya usado o vencido")
        return self._issue(client.client_id, int(code.subject), code.scopes, code.resource)

    # ---------------- tokens ----------------
    def _issue(self, client_id: str, user_id: int, scopes: list[str], resource: Optional[str]) -> OAuthTokenOut:
        access = secrets.token_urlsafe(32)
        refresh = secrets.token_urlsafe(48)
        now = int(time.time())
        ah, rh = _hash(access), _hash(refresh)
        scope_str = " ".join(scopes)
        with Session(engine) as db:
            db.add(OAuthToken(token_hash=ah, kind="access", client_id=client_id, user_id=user_id,
                              scopes=scope_str, resource=resource, expires_at=now + ACCESS_TTL, pair_hash=rh))
            db.add(OAuthToken(token_hash=rh, kind="refresh", client_id=client_id, user_id=user_id,
                              scopes=scope_str, resource=resource, expires_at=now + REFRESH_TTL, pair_hash=ah))
            # limpieza de vencidos
            for old in db.exec(select(OAuthToken).where(OAuthToken.expires_at < now)).all():
                db.delete(old)
            db.commit()
        return OAuthTokenOut(
            access_token=access,
            token_type="Bearer",
            expires_in=ACCESS_TTL,
            refresh_token=refresh,
            scope=scope_str or None,
        )

    def _load(self, token: str, kind: str) -> Optional[OAuthToken]:
        with Session(engine) as db:
            row = db.get(OAuthToken, _hash(token))
            if not row or row.kind != kind or row.expires_at < time.time():
                return None
            return row

    async def load_access_token(self, token: str) -> Optional[AccessToken]:
        row = self._load(token, "access")
        if not row:
            return None
        return AccessToken(
            token=token,
            client_id=row.client_id,
            scopes=row.scopes.split() if row.scopes else [],
            expires_at=row.expires_at,
            resource=row.resource,
            subject=str(row.user_id),
        )

    async def load_refresh_token(self, client: OAuthClientInformationFull, refresh_token: str) -> Optional[RefreshToken]:
        row = self._load(refresh_token, "refresh")
        if not row or row.client_id != client.client_id:
            return None
        return RefreshToken(
            token=refresh_token,
            client_id=row.client_id,
            scopes=row.scopes.split() if row.scopes else [],
            expires_at=row.expires_at,
            resource=row.resource,
            subject=str(row.user_id),
        )

    async def exchange_refresh_token(
        self, client: OAuthClientInformationFull, refresh_token: RefreshToken, scopes: list[str]
    ) -> OAuthTokenOut:
        row = self._load(refresh_token.token, "refresh")
        if not row:
            raise TokenError("invalid_grant", "refresh token invalido")
        user_id = row.user_id
        self._revoke_hash(_hash(refresh_token.token))  # rotacion
        return self._issue(client.client_id, user_id, scopes or refresh_token.scopes, refresh_token.resource)

    def _revoke_hash(self, h: str) -> None:
        with Session(engine) as db:
            row = db.get(OAuthToken, h)
            if not row:
                return
            if row.pair_hash:
                pair = db.get(OAuthToken, row.pair_hash)
                if pair:
                    db.delete(pair)
            db.delete(row)
            db.commit()

    async def revoke_token(self, token: AccessToken | RefreshToken) -> None:
        self._revoke_hash(_hash(token.token))


provider = GymBroOAuthProvider()


# ============================================================
# Pantalla de login (HTML minimo, sin depender de la SPA)
# ============================================================
router = APIRouter(prefix="/oauth", tags=["oauth"], include_in_schema=False)


def _client_ip(request: Request) -> str:
    # detras de Caddy el cliente real viene en X-Forwarded-For
    fwd = request.headers.get("x-forwarded-for")
    if fwd:
        return fwd.split(",")[0].strip()
    return request.client.host if request.client else "?"


def _page(req_id: str, error: str = "") -> HTMLResponse:
    err = f'<p class="err">{html.escape(error)}</p>' if error else ""
    rid = html.escape(req_id)
    body = f"""<!doctype html>
<html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>GymBro - Conectar Claude</title>
<style>
:root {{ color-scheme: dark; }}
body {{ margin:0; min-height:100vh; display:grid; place-items:center; background:#0d0f12; color:#e8eaed;
       font-family:system-ui,-apple-system,sans-serif; }}
form {{ width:min(360px,92vw); background:#171a1f; padding:28px; border-radius:16px; box-sizing:border-box; }}
h1 {{ font-size:20px; margin:0 0 6px; }}
p {{ color:#9aa0a6; font-size:14px; margin:0 0 20px; }}
label {{ display:block; font-size:13px; color:#9aa0a6; margin:12px 0 6px; }}
input {{ width:100%; box-sizing:border-box; padding:12px; border-radius:10px; border:1px solid #2a2f37;
        background:#0d0f12; color:#e8eaed; font-size:16px; }}
button {{ width:100%; padding:12px; margin-top:20px; border:0; border-radius:10px; font-size:16px;
         font-weight:600; cursor:pointer; background:#3b82f6; color:#fff; }}
button.sec {{ background:transparent; color:#9aa0a6; margin-top:8px; }}
.err {{ color:#f87171; margin:0 0 8px; }}
</style></head><body>
<form method="post" action="/oauth/login">
  <h1>Conectar Claude con GymBro</h1>
  <p>Claude va a poder leer y modificar tus rutinas, sesiones e historial.</p>
  {err}
  <input type="hidden" name="req" value="{rid}">
  <label for="u">Usuario</label>
  <input id="u" name="username" autocomplete="username" autocapitalize="none" required>
  <label for="p">Password</label>
  <input id="p" name="password" type="password" autocomplete="current-password" required>
  <button type="submit" name="action" value="allow">Autorizar</button>
  <button type="submit" name="action" value="deny" class="sec" formnovalidate>Cancelar</button>
</form></body></html>"""
    return HTMLResponse(body, headers={"Cache-Control": "no-store", "X-Frame-Options": "DENY"})


def _expired() -> HTMLResponse:
    return HTMLResponse(
        "<p style='font-family:system-ui'>El pedido de autorizacion vencio. Volve a conectar desde Claude.</p>",
        status_code=400,
    )


@router.get("/login")
def login_form(req: str = ""):
    if not provider.get_pending(req):
        return _expired()
    return _page(req)


@router.post("/login")
def login_submit(
    request: Request,
    req: str = Form(...),
    action: str = Form("allow"),
    username: str = Form(""),
    password: str = Form(""),
):
    if not provider.get_pending(req):
        return _expired()

    if action == "deny":
        url = provider.deny(req)
        return RedirectResponse(url, status_code=302) if url else _expired()

    ip = _client_ip(request)
    if provider.is_blocked(ip):
        return _page(req, "Demasiados intentos. Proba de nuevo en 15 minutos.")

    with Session(engine) as db:
        user = users_crud.authenticate(db, username, password)
        if not user:
            provider.register_fail(ip)
            return _page(req, "Usuario o password incorrectos.")
        if not user.ai_enabled:
            return _page(req, "Tu cuenta no tiene habilitado el Coach IA (premium).")
        user_id = user.id

    try:
        url = provider.complete_login(req, user_id)
    except KeyError:
        return _expired()
    return RedirectResponse(url, status_code=302)
