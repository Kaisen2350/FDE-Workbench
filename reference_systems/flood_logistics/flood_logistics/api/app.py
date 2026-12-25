"""HTTP layer: authentication, transport and error mapping. No business rules live here."""

import os
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import Depends, FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel, Field

from flood_logistics.application import csv_io, queries, report, synthetic_gate
from flood_logistics.application.commands import Operation
from flood_logistics.application.service import Actor, Service
from flood_logistics.domain.errors import DomainError
from flood_logistics.domain.policies import Policy
from flood_logistics.infrastructure import users
from flood_logistics.infrastructure.database import Database

WEB = Path(__file__).resolve().parent.parent / "web"
COOKIE = "flood_session"
MAX_BODY = 2_000_000
STATUS = {"NOT_AUTHORIZED": 403, "WRONG_USER": 403, "NOT_YOUR_DISPATCH": 403, "NOT_YOUR_REQUEST": 403, "LOGIN_FAILED": 401,
          "LOGIN_REQUIRED": 401, "NOT_FOUND": 404, "INVALID_DATA": 422}
HEADERS = {
    "Content-Security-Policy": "default-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
    "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "X-Frame-Options": "DENY",
}
ASSETS = {"app.js": "text/javascript", "store.js": "text/javascript", "sw.js": "text/javascript", "style.css": "text/css",
          "manifest.webmanifest": "application/manifest+json", "icon.svg": "image/svg+xml"}


class Login(BaseModel):
    username: str = Field(max_length=80, pattern=r"^[\w-]+$")
    password: str = Field(max_length=200)


class SyncBatch(BaseModel):
    operations: List[Dict[str, Any]] = Field(max_length=200)  # each is validated on its own


def create_app(service: Service, secure_cookie: bool = True) -> FastAPI:
    app = FastAPI(title="Logística de inundaciones", docs_url=None, redoc_url=None, openapi_url=None)

    @app.middleware("http")
    async def guard(request: Request, call_next: Any) -> Response:
        if request.method not in ("GET", "HEAD"):
            # Browsers cannot add this header from another site without permission, which is never given.
            if request.headers.get("x-flood-client") != "1":
                return JSONResponse({"code": "BAD_CLIENT", "message": "Solicitud no válida."}, 403)
            length = request.headers.get("content-length", "")
            if not length.isdigit() or int(length) > MAX_BODY:
                return JSONResponse({"code": "TOO_LARGE", "message": "El envío es demasiado grande."}, 413)
        response = await call_next(request)
        response.headers.update(HEADERS)
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(DomainError)
    def refused(_: Request, error: DomainError) -> JSONResponse:
        return JSONResponse({"code": error.code, "message": error.message}, STATUS.get(error.code, 409))

    @app.exception_handler(RequestValidationError)
    def malformed(_: Request, __: RequestValidationError) -> JSONResponse:
        return JSONResponse({"code": "INVALID_DATA", "message": "La solicitud no tiene el formato esperado."}, 422)

    def current(request: Request) -> Actor:
        actor = users.actor_for(service.db, service.clock(), request.cookies.get(COOKIE))
        if actor is None:
            raise DomainError("LOGIN_REQUIRED", "Inicie sesión.")
        return actor

    @app.get("/api/health")
    def health() -> Dict[str, Any]:
        with service.db.reading() as tx:
            tx.one("SELECT 1")
        return {"ok": True}

    @app.post("/api/login")
    def login(data: Login) -> Response:
        token = users.log_in(service.db, service.clock(), data.username, data.password)
        actor = users.actor_for(service.db, service.clock(), token)
        assert actor
        response = JSONResponse({"username": actor.username, "roles": sorted(r.value for r in actor.roles)})
        response.set_cookie(COOKIE, token, max_age=int(users.SESSION.total_seconds()), httponly=True, samesite="strict", secure=secure_cookie)
        return response

    @app.post("/api/logout")
    def logout(request: Request) -> Response:
        users.log_out(service.db, request.cookies.get(COOKIE) or "")
        response = JSONResponse({"ok": True})
        response.delete_cookie(COOKIE)
        return response

    @app.get("/api/snapshot")
    def snapshot(actor: Actor = Depends(current)) -> Dict[str, Any]:
        return queries.snapshot(service, actor)

    @app.post("/api/commands")
    def command(op: Operation, actor: Actor = Depends(current)) -> Dict[str, Any]:
        return service.execute(actor, op)

    @app.post("/api/sync")
    def sync(batch: SyncBatch, actor: Actor = Depends(current)) -> Dict[str, Any]:
        return {"results": service.sync(actor, batch.operations)}

    @app.get("/api/history/{record_id}")
    def history(record_id: str, actor: Actor = Depends(current)) -> List[Dict[str, Any]]:
        if not re.fullmatch(r"[A-Za-z0-9._:-]{1,80}", record_id):
            raise DomainError("NOT_FOUND", "No hay historial para ese registro.")
        return queries.history(service, actor, record_id)

    @app.get("/api/report")
    def get_report(actor: Actor = Depends(current)) -> Dict[str, Any]:
        return report.build(service, actor)

    @app.get("/api/report.zip")
    def get_report_zip(actor: Actor = Depends(current)) -> Response:
        name = f"informe-{service.clock().strftime('%Y%m%d-%H%M')}.zip"
        return Response(report.export_zip(service, actor), media_type="application/zip",
                        headers={"Content-Disposition": f'attachment; filename="{name}"'})

    @app.get("/api/template/{kind}.csv")
    def template(kind: str, actor: Actor = Depends(current)) -> Response:
        if kind not in csv_io.COLUMNS:
            raise DomainError("NOT_FOUND", "Tipo de importación desconocido.")
        return Response(csv_io.write_csv(csv_io.COLUMNS[kind], []), media_type="text/csv",
                        headers={"Content-Disposition": f'attachment; filename="plantilla-{kind}.csv"'})

    @app.post("/api/import/{kind}")
    async def import_file(kind: str, request: Request, commit: bool = False, actor: Actor = Depends(current)) -> Dict[str, Any]:
        try:
            text = (await request.body()).decode("utf-8")
        except UnicodeDecodeError:
            raise DomainError("WRONG_ENCODING", "Guarde el archivo como CSV UTF-8.")
        return await run_in_threadpool(csv_io.import_csv, service, actor, kind, text, commit)

    @app.get("/")
    def index() -> Response:
        return FileResponse(WEB / "index.html", headers={"Cache-Control": "no-cache"})

    @app.get("/{name}")
    def asset(name: str) -> Response:
        if name not in ASSETS:
            raise DomainError("NOT_FOUND", "No existe esa página.")
        return FileResponse(WEB / name, media_type=ASSETS[name], headers={"Cache-Control": "no-cache"})

    return app


def from_environment() -> FastAPI:
    """Settings come from the environment, so none is stored in the repository."""
    policy = Policy(
        site_check_hours=int(os.environ.get("FLOOD_SITE_CHECK_HOURS", 12)),
        route_report_hours=int(os.environ.get("FLOOD_ROUTE_REPORT_HOURS", 6)),
        require_two_people=os.environ.get("FLOOD_REQUIRE_TWO_PEOPLE", "yes") != "no")
    if os.environ.get("FLOOD_REAL_DATA_LEGALLY_REVIEWED", "no") != "no":
        # An earlier version had this setting. Nobody should believe that it still does something.
        raise DomainError("SYNTHETIC_ONLY", "FLOOD_REAL_DATA_LEGALLY_REVIEWED ya no existe. Esta versión solo acepta datos inventados.")
    service = Service(Database(os.environ.get("FLOOD_DATABASE", "flood.sqlite3")), policy)
    synthetic_gate.check_database(service.db)
    return create_app(service, secure_cookie=os.environ.get("FLOOD_INSECURE_COOKIE", "no") != "yes")
