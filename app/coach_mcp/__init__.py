"""
Conector MCP para usar Claude como personal trainer sobre los datos de GymBro.

build_mcp_app() devuelve (app_starlette, router_login) o None si el SDK `mcp`
no esta instalado o MCP_ENABLED=0, asi la app sigue andando sin el.
"""
import logging

from ..config import MCP_ENABLED

log = logging.getLogger("gymbro.mcp")


def build_mcp_app():
    if not MCP_ENABLED:
        return None
    try:
        from mcp.server.transport_security import TransportSecuritySettings
        from .oauth import router as login_router
        from .server import build_server
    except ImportError as e:
        log.warning("MCP deshabilitado: falta el paquete mcp (%s)", e)
        return None

    server = build_server()
    starlette_app = server.streamable_http_app(
        streamable_http_path="/mcp",
        # stateless + JSON: sin estado en memoria entre requests, sobrevive a restarts del servicio
        stateless_http=True,
        json_response=True,
        # La proteccion anti DNS-rebinding valida Host/Origin; el endpoint ya exige Bearer token
        # y detras de Caddy el Host es el dominio publico, asi que no aporta.
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    )
    return starlette_app, login_router
