"""ERP 호출 관문 — 화면·Claude 의 모든 ERP 데이터 호출이 여기를 지난다.

  권한 확인(catalog.check) → (Claude 쓰기면) 설정에 따라 차단·승인 대기·자동 → 사용자 세션으로 ERP 호출 → 이력 기록
"""
import json
import time

from .. import config
from ..erp import catalog, client
from ..errors import ConfirmRequired, NotLoggedIn, PermissionDenied, ValidationError
from ..store import sqlite as st
from . import approvals

WRITE_MODES = ("off", "confirm", "auto")


def write_mode() -> str:
    m = st.get_setting("claude_write", "confirm")
    return m if m in WRITE_MODES else "confirm"


def _clean_query(query) -> dict:
    if query is None or query == "":
        return {}
    if isinstance(query, str):
        try:
            query = json.loads(query)
        except ValueError:
            raise ValidationError("query 는 JSON 객체여야 합니다.") from None
    if not isinstance(query, dict):
        raise ValidationError("query 는 객체여야 합니다.")
    out = {}
    for k, v in query.items():
        if v is None or v == "":
            continue
        out[str(k)] = json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else str(v)
    return out


def _clean_body(body):
    if isinstance(body, str) and body.strip():
        try:
            return json.loads(body)
        except ValueError:
            raise ValidationError("body 는 JSON 이어야 합니다.") from None
    return body if body not in ("",) else None


def call(method: str, path: str, query=None, body=None, actor: str = "user", note: str = "") -> dict:
    s = client.current()
    me = s.me or {}
    method = (method or "GET").upper()
    if method not in ("GET", "POST", "PUT", "DELETE", "PATCH"):
        raise ValidationError(f"지원하지 않는 메서드입니다: {method}")
    path = "/" + (path or "").strip().lstrip("/")
    if "?" in path:
        raise ValidationError("쿼리 문자열은 path 에 넣지 말고 query 인자(객체)로 넘기세요.")
    params = _clean_query(query)
    body = _clean_body(body)
    mode = write_mode()
    try:
        ep = catalog.check(method, path, me, actor, claude_write=(mode != "off"))
    except PermissionDenied as e:
        _log(actor, s, method, path, None, 0, False, None, "차단: " + e.message)
        raise
    menus = catalog.effective_menus(ep, path)
    idx = catalog.flatten_menus(me.get("menus"))
    op = {"actor": actor, "method": method, "path": path, "query": params, "body": body, "menus": menus,
          "menuNames": [(idx.get(catalog.tab_of().get(m, m)) or {}).get("name") or m for m in menus],
          "server": s.server.get("name"), "isProd": bool(s.server.get("is_prod")), "note": note[:300]}
    if method != "GET" and actor == "claude" and mode == "confirm":
        ok, why = approvals.request(op)
        if not ok:
            _log(actor, s, method, path, None, 0, False, menus, "거부: " + why)
            raise ConfirmRequired(f"사용자가 저장을 승인하지 않았습니다: {why}")
    t0 = time.time()
    r = s.raw(method, path, params=params, body=body)
    ms = int((time.time() - t0) * 1000)
    if r.status_code == 401:
        s.me = None
        _log(actor, s, method, path, 401, ms, False, menus, "세션 만료")
        raise NotLoggedIn("ERP 세션이 끝났습니다. erpmgr 에서 다시 로그인하세요.")
    ctype = r.headers.get("content-type", "")
    data, text = None, None
    if "json" in ctype and r.content:
        try:
            data = r.json()
        except ValueError:
            text = r.text
    elif r.content:
        if ctype.startswith("text/") or "xml" in ctype:
            text = r.text
        else:
            text = f"(바이너리 응답 {len(r.content):,} bytes, {ctype or '형식 모름'} — erpmgr 에서는 내려받지 않습니다)"
    ok = r.status_code < 400
    err = None
    if not ok:
        err = (data.get("message") or data.get("error")) if isinstance(data, dict) else (text or f"HTTP {r.status_code}")
    _log(actor, s, method, path, r.status_code, ms, ok, menus, err or note)
    return {"ok": ok, "status": r.status_code, "method": method, "path": path, "query": params, "ms": ms,
            "data": data, "text": text, "error": err, "menus": menus, "write": method != "GET"}


def _log(actor, s, method, path, status, ms, ok, menus, note):
    try:
        me = s.me or {}
        st.add_history(actor, s.server.get("name"), s.login_id, me.get("activeRole"), method, path, status, ms, ok,
                       menus, note)
    except Exception:
        pass


def as_text(res: dict, max_chars: int | None = None) -> str:
    """Claude 에게 돌려줄 텍스트(MCP 결과)."""
    max_chars = max_chars or config.MAX_RESULT_CHARS
    q = ("?" + "&".join(f"{k}={v}" for k, v in res["query"].items())) if res.get("query") else ""
    head = f"HTTP {res['status']} {res['method']} {res['path']}{q} ({res['ms']}ms)"
    if res["data"] is not None:
        body = json.dumps(res["data"], ensure_ascii=False, indent=1, default=str)
    else:
        body = res.get("text") or ("처리되었습니다(본문 없음)" if res["ok"] else "")
    if len(body) > max_chars:
        body = body[:max_chars] + "\n… (응답이 길어 잘렸습니다. size·조건을 줄여 다시 조회하세요)"
    return head + "\n" + body
