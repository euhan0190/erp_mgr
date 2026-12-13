"""erpmgr 로컬 REST API(127.0.0.1 전용, X-Erpmgr-Token 필요).

화면(static)과 erpmgr MCP 서버가 같은 API 를 쓴다. MCP 쪽은 actor=claude 로 부른다(/api/mcp/*).
"""
import re

from fastapi import APIRouter, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from .. import __version__
from ..erp import catalog, client
from ..errors import NotFound, ValidationError
from ..service import approvals, claude_chat, gateway, reports
from ..store import sqlite as st

api = APIRouter(prefix="/api")


# ---------------------------------------------------------------- 상태
@api.get("/health")
def health():
    cat = catalog.load()
    s = client.current(required=False)
    return {"ok": True, "version": __version__, "catalog": cat["count"], "logged_in": bool(s and s.active)}


# ---------------------------------------------------------------- ERP 서버 목록
class ServerIn(BaseModel):
    name: str
    url: str
    is_prod: bool = False


@api.get("/servers")
def servers():
    return st.list_servers()


@api.post("/servers")
def add_server(b: ServerIn):
    return {"id": st.save_server(None, b.name.strip(), client.normalize_url(b.url), b.is_prod)}


@api.put("/servers/{sid}")
def upd_server(sid: int, b: ServerIn):
    st.save_server(sid, b.name.strip(), client.normalize_url(b.url), b.is_prod)
    return {"id": sid}


@api.delete("/servers/{sid}")
def del_server(sid: int):
    st.delete_server(sid)
    return {"ok": True}


# ---------------------------------------------------------------- 로그인
class LoginIn(BaseModel):
    server_id: int
    login_id: str
    password: str


class MfaIn(BaseModel):
    code: str


def _session_view() -> dict:
    s = client.current()
    me = s.me
    names = catalog.flatten_menus(me.get("menus"))
    counts = {c["code"]: c for c in catalog.menu_summary(me)}
    return {"server": s.server, "url": s.url, "loginId": s.login_id, "me": me, "menuIndex": names,
            "apiCounts": counts, "claudeWrite": gateway.write_mode()}


@api.post("/login")
def login(b: LoginIn):
    srv = st.get_server(b.server_id)
    if not srv:
        raise NotFound("ERP 서버를 찾지 못했습니다.")
    approvals.cancel_all()
    s = client.ErpSession(srv["url"], srv)
    r = s.login(b.login_id, b.password)
    client.set_current(s)
    st.set_last_login(srv["id"], b.login_id.strip())
    if r.get("mfaRequired"):
        return {"mfaRequired": True}
    return _session_view()


@api.post("/login/mfa")
def login_mfa(b: MfaIn):
    s = client.pending()
    if s is None:
        raise ValidationError("다시 로그인하세요.")
    s.verify_mfa(b.code)
    return _session_view()


@api.post("/logout")
def logout():
    approvals.cancel_all()
    client.set_current(None)
    return {"ok": True}


@api.get("/session")
def session(refresh: bool = False):
    s = client.current()
    if refresh:
        s.fetch_me()
    return _session_view()


class RespIn(BaseModel):
    role_code: str


@api.put("/session/responsibility")
def switch_resp(b: RespIn):
    client.current().switch_responsibility(b.role_code)
    return _session_view()


class CorpIn(BaseModel):
    corp_code: str = ""


@api.get("/session/org")
def session_org():
    return client.current().org()


@api.put("/session/corp")
def session_corp(b: CorpIn):
    return client.current().select_corp(b.corp_code)


# ---------------------------------------------------------------- 설정
class SettingsIn(BaseModel):
    claude_write: str | None = None
    claude_model: str | None = None
    claude_path: str | None = None
    theme: str | None = None                    # 화면 테마: light·dark·system
    result_windows: dict | None = None          # 결과 '창' 목록 {"current": id, "items": [{id, created, reports:[...]}]}


THEMES = ("light", "dark", "system")
MAX_WINDOWS = 50
MAX_WINDOW_REPORTS = 100


@api.get("/settings")
def get_settings():
    return {"claude_write": gateway.write_mode(), "claude_model": st.get_setting("claude_model", ""),
            "claude_path": st.get_setting("claude_path", ""), "claude_models": claude_chat.MODELS, "theme": st.get_setting("theme", "light"),
            "result_windows": st.get_setting("result_windows", {"current": None, "items": []})}


def _clean_windows(w: dict) -> dict:
    items = []
    for it in (w.get("items") or [])[-MAX_WINDOWS:]:
        if not isinstance(it, dict) or not isinstance(it.get("id"), str):
            continue
        reps = [r for r in (it.get("reports") or []) if isinstance(r, str) and re.fullmatch(r"[\w가-힣-]+", r)]
        items.append({"id": it["id"][:40], "created": float(it.get("created") or 0), "reports": reps[-MAX_WINDOW_REPORTS:]})
    cur = w.get("current")
    return {"current": cur if any(i["id"] == cur for i in items) else (items[-1]["id"] if items else None), "items": items}


@api.put("/settings")
def put_settings(b: SettingsIn):
    if b.claude_write is not None:
        if b.claude_write not in gateway.WRITE_MODES:
            raise ValidationError("claude_write 는 off·confirm·auto 중 하나입니다.")
        st.set_setting("claude_write", b.claude_write)
    if b.claude_model is not None:
        claude_chat.set_model(b.claude_model)
    if b.claude_path is not None:
        st.set_setting("claude_path", b.claude_path.strip())
    if b.theme is not None:
        if b.theme not in THEMES:
            raise ValidationError("theme 은 light·dark·system 중 하나입니다.")
        st.set_setting("theme", b.theme)
    if b.result_windows is not None:
        st.set_setting("result_windows", _clean_windows(b.result_windows))
    return get_settings()


# ---------------------------------------------------------------- API 목록·호출(화면)
@api.get("/apis")
def apis(q: str = "", menu: str | None = None, method: str | None = None, limit: int = 100):
    return catalog.search(client.current().me, q, menu, method, min(limit, 500))


class CallIn(BaseModel):
    method: str = "GET"
    path: str
    query: dict | str | None = None
    body: object | None = None
    note: str = ""


@api.post("/call")
async def call(b: CallIn):
    return await run_in_threadpool(gateway.call, b.method, b.path, b.query, b.body, "user", b.note)


@api.get("/history")
def history(limit: int = 200, actor: str | None = None):
    return st.list_history(min(limit, 2000), actor)


# ---------------------------------------------------------------- 저장 승인
@api.get("/approvals")
def approvals_list():
    return approvals.pending()


class DecideIn(BaseModel):
    approve: bool
    reason: str = ""


@api.post("/approvals/{aid}")
def approvals_decide(aid: str, b: DecideIn):
    if not approvals.decide(aid, b.approve, b.reason):
        raise NotFound("이미 처리되었거나 시간이 지난 요청입니다.")
    return {"ok": True}


# ---------------------------------------------------------------- 결과 보고서(HTML)
@api.get("/reports")
def reports_list():
    return {"items": reports.list_reports(300), "latest": reports.latest()}


@api.get("/reports/{rid}", response_class=HTMLResponse)
def report_get(rid: str):
    return HTMLResponse(reports.get(rid), headers={"Content-Security-Policy": reports.CSP, "Cache-Control": "no-store"})


# ---------------------------------------------------------------- MCP(Claude) 전용
class McpCallIn(BaseModel):
    method: str = "GET"
    path: str
    query: dict | str | None = None
    body: object | None = None
    note: str = ""


class HtmlIn(BaseModel):
    title: str = "결과"
    html: str


@api.get("/mcp/whoami")
def mcp_whoami():
    s = client.current()
    me = s.me
    names = catalog.flatten_menus(me.get("menus"))
    counts = {c["code"]: c for c in catalog.menu_summary(me)}
    menus = [{"code": k, "name": v["name"], "group": v["group"], "read": counts.get(k, {}).get("read", 0),
              "write": counts.get(k, {}).get("write", 0)} for k, v in names.items() if v.get("path")]
    return {"erp": s.server.get("name"), "url": s.url, "isProd": bool(s.server.get("is_prod")),
            "user": {"loginId": me.get("loginId"), "name": me.get("userName")},
            "company": me.get("company"), "activeRole": me.get("activeRole"),
            "responsibilities": me.get("responsibilities"), "readOnly": me.get("readOnly"),
            "allowedCorps": me.get("allowedCorps"), "claudeWrite": gateway.write_mode(),
            "menus": menus, "selfApis": counts.get("self", {"read": 0, "write": 0}),
            "screens": [{"code": c, "title": v["title"], "readOnly": v.get("readOnly"), "desc": v.get("desc")}
                        for c, v in catalog.allowed_screens(me).items()]}


@api.get("/mcp/apis")
def mcp_apis(q: str = "", menu: str | None = None, method: str | None = None, limit: int = 60):
    return catalog.search(client.current().me, q, menu, method, min(limit, 200))


@api.get("/mcp/describe")
def mcp_describe(method: str, path: str):
    me = client.current().me
    e = catalog.find(method, path)
    if not e:
        raise NotFound(f"알 수 없는 API 입니다: {method} {path}")
    ok, why = catalog.classify(e, me, path if "{" not in path else None)
    v = catalog.public_view(e, catalog.flatten_menus(me.get("menus")))
    v.update({"allowed": ok, "reason": why, "handler": f"{e.get('controller')}.{e.get('handler')}"})
    return v


@api.post("/mcp/call")
async def mcp_call(b: McpCallIn):
    res = await run_in_threadpool(gateway.call, b.method, b.path, b.query, b.body, "claude", b.note)
    return {"ok": res["ok"], "status": res["status"], "text": gateway.as_text(res), "data": res["data"]}


@api.post("/mcp/html")
def mcp_html(b: HtmlIn):
    item = reports.save(b.title, b.html)
    return {"ok": True, "id": item["id"], "file": item["file"],
            "message": f"erpmgr 화면 '결과' 영역에 '{item['title']}' 을(를) 띄웠습니다. 파일: {item['file']}"}


# ---------------------------------------------------------------- Claude 대화 패널
class ChatIn(BaseModel):
    message: str
    session: str | None = None


@api.get("/claude/status")
async def claude_status():
    return await run_in_threadpool(claude_chat.status)


@api.post("/claude/install")
async def claude_install():
    return await run_in_threadpool(claude_chat.install_plugin)


@api.post("/claude/chat")
def claude_chat_start(b: ChatIn, request: Request):
    from .. import main
    client.current()
    return claude_chat.start(b.message, b.session, str(request.base_url), main.API_TOKEN)


@api.get("/claude/chat/{rid}")
def claude_chat_poll(rid: str, after: int = 0):
    return claude_chat.poll(rid, after)


@api.post("/claude/chat/{rid}/stop")
def claude_chat_stop(rid: str):
    return claude_chat.stop(rid)
