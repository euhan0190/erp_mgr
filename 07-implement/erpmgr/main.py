"""erpmgr — FastAPI 앱(데스크톱 실행기 안에서 127.0.0.1 로만 뜬다)."""
import os
import secrets
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import config
from .api.routes import api
from .erp import catalog, client
from .errors import AppError
from .service import approvals
from .store import sqlite as st

# 로컬 API 토큰: 같은 PC 의 다른 프로그램·웹페이지가 로그인된 ERP 세션을 쓰지 못하게 한다.
# 화면은 index.html 에 넣어 주고, MCP 서버는 server.json(데스크톱이 기록)·ERPMGR_TOKEN 으로 받는다.
API_TOKEN = os.environ.get("ERPMGR_TOKEN") or secrets.token_urlsafe(32)


@asynccontextmanager
async def lifespan(app: FastAPI):
    st.db()
    catalog.load()
    yield
    approvals.cancel_all("프로그램 종료")
    client.set_current(None)


app = FastAPI(title="erpmgr", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.include_router(api)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=config.ALLOWED_HOSTS)


@app.middleware("http")
async def token_guard(request: Request, call_next):
    p = request.url.path
    if p.startswith("/api/") and p != "/api/health":
        if not secrets.compare_digest(request.headers.get("x-erpmgr-token", ""), API_TOKEN):
            return JSONResponse({"code": "TOKEN", "message": "erpmgr 로컬 토큰이 맞지 않습니다."}, status_code=401)
    return await call_next(request)


@app.exception_handler(AppError)
async def app_error(_: Request, e: AppError):
    return JSONResponse({"code": e.code, "message": e.message, **e.extra}, status_code=e.status)


@app.exception_handler(Exception)
async def any_error(_: Request, e: Exception):
    return JSONResponse({"code": "ERROR", "message": f"{type(e).__name__}: {e}"}, status_code=500)


@app.get("/", include_in_schema=False)
def index():
    html = (config.STATIC_DIR / "index.html").read_text(encoding="utf-8").replace("__ERPMGR_TOKEN__", API_TOKEN)
    return HTMLResponse(html, headers={"Cache-Control": "no-store"})


app.mount("/static", StaticFiles(directory=config.STATIC_DIR), name="static")
