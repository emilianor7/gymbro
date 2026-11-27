import json
import mimetypes
import re
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, FileResponse, HTMLResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from pathlib import Path

from ..config import CORS_ORIGINS
from ..database import init_db
from ..exceptions import NotFoundError, PermissionDeniedError, ValidationError, ConflictError
from .routers import auth, exercises, routines, folders, share, push
from .routers.sessions_router import router as sessions_router
from .routers.stats import router as stats_router
from ..ai.router import router as ai_router
from ..coach_mcp import build_mcp_app

STATIC_DIR = Path(__file__).resolve().parent.parent.parent / "static"

# StaticFiles adivina el content-type con mimetypes, que no conoce .webmanifest
mimetypes.add_type("application/manifest+json", ".webmanifest")


# MCP (Coach Claude): None si no esta instalado o esta apagado
_mcp = build_mcp_app()


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    if _mcp is None:
        yield
        return
    mcp_app, _ = _mcp
    # el session manager del transporte streamable HTTP necesita su lifespan
    async with mcp_app.router.lifespan_context(mcp_app):
        yield


app = FastAPI(
    title="GymBro API",
    version="0.1.0",
    description="API de rutinas y workouts",
    lifespan=lifespan,
)


# ============================================================
# CORS
# ============================================================
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ============================================================
# Excepciones de dominio -> HTTP status codes
# ============================================================
@app.exception_handler(NotFoundError)
async def not_found_handler(request: Request, exc: NotFoundError):
    return JSONResponse(status_code=404, content={"detail": str(exc)})


@app.exception_handler(PermissionDeniedError)
async def permission_handler(request: Request, exc: PermissionDeniedError):
    return JSONResponse(status_code=403, content={"detail": str(exc)})


@app.exception_handler(ValidationError)
async def validation_handler(request: Request, exc: ValidationError):
    return JSONResponse(status_code=400, content={"detail": str(exc)})


@app.exception_handler(ConflictError)
async def conflict_handler(request: Request, exc: ConflictError):
    return JSONResponse(status_code=409, content={"detail": str(exc)})


# ============================================================
# Routers
# ============================================================
app.include_router(auth.router)
app.include_router(exercises.router)
app.include_router(routines.router)
app.include_router(folders.router)
app.include_router(share.router)
app.include_router(sessions_router)
app.include_router(stats_router)
app.include_router(ai_router)
app.include_router(push.router)
if _mcp is not None:
    app.include_router(_mcp[1])  # /oauth/login


@app.get("/health", tags=["meta"])
def health():
    return {"status": "ok"}


# ============================================================
# Static / SPA
# ============================================================
if STATIC_DIR.exists():
    # StaticFiles que fuerza revalidacion via ETag en cada request,
    # asi cambios en JS/CSS se ven sin cache stale.
    class NoCacheStaticFiles(StaticFiles):
        async def get_response(self, path, scope):
            resp = await super().get_response(path, scope)
            resp.headers["Cache-Control"] = "no-cache, must-revalidate"
            return resp

    app.mount("/static", NoCacheStaticFiles(directory=STATIC_DIR), name="static")

    def _static_version() -> str:
        # mtime mas reciente de cualquier .js/.css como version global
        candidates = list((STATIC_DIR / "js").rglob("*.js")) + list((STATIC_DIR / "css").rglob("*.css"))
        if not candidates:
            return "0"
        return str(int(max(p.stat().st_mtime for p in candidates)))

    _STATIC_REF_RE = re.compile(r'(["\'])(/static/[^"\']+?)\1')

    @app.get("/", include_in_schema=False)
    def root():
        html = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
        v = _static_version()
        # Cache-bust de las referencias /static/... directas en el HTML.
        # Los imports relativos dentro de los JS se revalidan via ETag.
        html = _STATIC_REF_RE.sub(
            lambda m: f'{m.group(1)}{m.group(2)}?v={v}{m.group(1)}',
            html,
        )
        return HTMLResponse(content=html, headers={"Cache-Control": "no-store"})

    @app.get("/favicon.ico", include_in_schema=False)
    def favicon():
        ico = STATIC_DIR / "favicon.ico"
        if ico.exists():
            return FileResponse(ico)
        png = STATIC_DIR / "icons" / "favicon-32.png"
        if png.exists():
            return FileResponse(png, media_type="image/png")
        return JSONResponse(status_code=404, content={"detail": "no favicon"})

    # Service worker de la PWA: tiene que servirse desde la raiz para
    # controlar todo el scope "/". Se inyecta la version y la lista de
    # archivos a precachear, asi cada deploy de JS/CSS actualiza el SW.
    @app.get("/sw.js", include_in_schema=False)
    def service_worker():
        files = sorted(
            "/static/" + p.relative_to(STATIC_DIR).as_posix()
            for p in list((STATIC_DIR / "js").rglob("*.js")) + list((STATIC_DIR / "css").rglob("*.css"))
        )
        files += ["/static/manifest.webmanifest", "/static/icons/icon-192.png"]
        js = (STATIC_DIR / "sw.js").read_text(encoding="utf-8")
        js = js.replace("__VERSION__", _static_version()).replace("__PRECACHE__", json.dumps(files))
        return Response(
            content=js,
            media_type="application/javascript",
            headers={"Cache-Control": "no-cache"},
        )


# ============================================================
# MCP: /mcp, /authorize, /token, /register, /revoke, /.well-known/*
# Montado al final en "/" para que solo atienda lo que no matchea arriba.
# ============================================================
if _mcp is not None:
    app.mount("/", _mcp[0])
