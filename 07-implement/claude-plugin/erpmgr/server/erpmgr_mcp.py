"""erpmgr MCP 서버 — Claude 가 '로그인한 ERP 사용자의 권한 안에서' SigmaERP 데이터를 조회·저장하고 결과를 HTML 로 보여 준다.

표준 라이브러리만 쓴다(stdio JSON-RPC). 실행 중인 erpmgr(데스크톱 프로그램)의 로컬 API 에 붙는다.
  주소·토큰: 환경변수 ERPMGR_URL·ERPMGR_TOKEN → %APPDATA%\\erpmgr\\server.json(erpmgr 가 실행 중일 때 기록)
권한: 모든 호출은 erpmgr 가 로그인 사용자의 활성 권한(메뉴)으로 확인한 뒤 그 사용자의 ERP 세션으로 보낸다.
저장: Claude 의 등록·수정·삭제는 erpmgr 설정에 따라 화면 승인 후 실행(기본)·차단·자동.
"""
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

VERSION = "1.0.0"
PROTOCOL = "2025-06-18"


# ------------------------------------------------------------------ erpmgr API
def endpoint() -> tuple[str, str]:
    url, tok = os.environ.get("ERPMGR_URL"), os.environ.get("ERPMGR_TOKEN")
    if url and tok:
        return url.rstrip("/"), tok
    cand = []
    if os.environ.get("ERPMGR_DATA_DIR"):
        cand.append(Path(os.environ["ERPMGR_DATA_DIR"]) / "server.json")
    if os.environ.get("APPDATA"):
        cand.append(Path(os.environ["APPDATA"]) / "erpmgr" / "server.json")
    for p in cand:
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            return d["url"].rstrip("/"), d["token"]
        except Exception:
            continue
    raise ApiError("OFFLINE", "erpmgr 가 실행 중이 아닙니다. erpmgr 를 실행하고 ERP 에 로그인한 뒤 다시 요청하세요.")


class ApiError(Exception):
    def __init__(self, code, message, data=None):
        super().__init__(message)
        self.code, self.message, self.data = code, message, data or {}


def api(method: str, path: str, body=None, params: dict | None = None, timeout=400):
    base, tok = endpoint()
    url = base + "/api" + path
    if params:
        url += "?" + urllib.parse.urlencode({k: v for k, v in params.items() if v not in (None, "")})
    data = None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=data, method=method,
                                 headers={"Content-Type": "application/json", "X-Erpmgr-Token": tok})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read()
            return json.loads(raw) if raw else None
    except urllib.error.HTTPError as e:
        try:
            d = json.loads(e.read())
        except Exception:
            d = {"code": "HTTP", "message": f"HTTP {e.code}"}
        raise ApiError(d.get("code"), d.get("message"), d) from None
    except urllib.error.URLError as e:
        raise ApiError("OFFLINE", f"erpmgr 에 연결할 수 없습니다({base}). erpmgr 를 실행하세요. ({e.reason})") from None


def _hint(e: ApiError) -> str:
    if e.code == "NOT_LOGGED_IN":
        return "\n→ 사용자에게 erpmgr 에서 ERP 로그인을 해 달라고 하세요."
    if e.code == "PERMISSION_DENIED":
        if (e.data or {}).get("code_hint") == "CLAUDE_WRITE_OFF":
            return "\n→ 저장이 꺼져 있습니다. 사용자에게 erpmgr 왼쪽 아래 'Claude 저장'을 '확인 후 저장'으로 바꿔 달라고 하세요."
        return "\n→ 로그인 사용자의 현재 권한 밖입니다. 다른 권한(Responsibility)이 필요하면 사용자가 erpmgr 왼쪽에서 권한을 바꿔야 합니다. 권한을 우회하려 하지 마세요."
    if e.code == "CONFIRM_REQUIRED":
        return "\n→ 사용자가 승인하지 않았습니다. 같은 저장을 다시 시도하지 말고 사용자에게 무엇을 바꿀지 물으세요."
    return ""


# ------------------------------------------------------------------ 도구
WRITE_LABEL = {"off": "꺼짐(조회만)", "confirm": "화면 승인 후 저장", "auto": "자동 저장"}


def t_whoami(a):
    d = api("GET", "/mcp/whoami")
    lines = [f"ERP: {d['erp']} ({d['url']}){' [운영]' if d.get('isProd') else ''}",
             f"사용자: {d['user']['name']} ({d['user']['loginId']}) · 회사: {(d.get('company') or {}).get('name')}",
             f"활성 권한: {d['activeRole']}" + (" (읽기 전용)" if d.get("readOnly") else ""),
             "보유 권한: " + ", ".join(f"{r['code']}({r['name']})" for r in d.get("responsibilities") or []),
             f"허용 법인: {', '.join(d['allowedCorps']) if d.get('allowedCorps') else '전체'}",
             "Claude 저장: " + WRITE_LABEL.get(d["claudeWrite"], d["claudeWrite"]),
             f"본인 업무 API: 조회 {d['selfApis']['read']} · 저장 {d['selfApis']['write']} (menu='self')",
             "", "쓸 수 있는 메뉴(code | 메뉴 | 위치 | 조회API/저장API):"]
    for m in d["menus"]:
        if m["read"] or m["write"]:
            lines.append(f"{m['code']} | {m['name']} | {m['group']} | {m['read']}/{m['write']}")
    if d.get("screens"):
        lines += ["", "공통 화면(같은 API 로 조회·저장: GET /api/screens/{code} 메타·컬럼, GET /api/screens/{code}/rows?q=&page=0&size=50, "
                  "POST /api/screens/{code}/rows 등록, PUT /api/screens/{code}/rows/{id} 수정, DELETE …/rows/{id} 삭제):"]
        for sc in d["screens"]:
            lines.append(f"{sc['code']} | {sc['title']}{' (조회 전용)' if sc.get('readOnly') else ''}")
    return "\n".join(lines)


def _fmt_api(v):
    ps = ", ".join(f"{p['name']}{'*' if p.get('required') else ''}({p['in']})" for p in v.get("params") or [])
    mn = ",".join(v.get("menuNames") or []) or "본인 업무"
    s = f"{v['method']} {v['path']}  [{mn}]"
    if ps:
        s += f"  인자: {ps}"
    if v.get("body"):
        s += f"  body: {v['body']}"
        if v.get("bodyFields"):
            s += " {" + ", ".join(v["bodyFields"]) + "}"
    return s


def t_find(a):
    rows = api("GET", "/mcp/apis", params={"q": a.get("query", ""), "menu": a.get("menu"), "method": a.get("method"),
                                            "limit": a.get("limit") or 60})
    if not rows:
        return "조건에 맞는(그리고 현재 권한으로 쓸 수 있는) API 가 없습니다. 검색어를 바꾸거나 menu 를 지정하세요."
    return f"{len(rows)}개 (* 필수)\n" + "\n".join(_fmt_api(v) for v in rows)


def t_describe(a):
    v = api("GET", "/mcp/describe", params={"method": a.get("method", "GET"), "path": a["path"]})
    out = _fmt_api(v) + f"\n처리: {v.get('handler')}\n허용: {'예' if v['allowed'] else '아니오 — ' + v['reason']}"
    if v.get("write"):
        out += "\n(저장 API — 사용자가 명시적으로 요청했을 때만 호출)"
    return out


def t_get(a):
    r = api("POST", "/mcp/call", {"method": "GET", "path": a["path"], "query": a.get("query")})
    return r["text"]


def t_save(a):
    method = (a.get("method") or "POST").upper()
    if method == "GET":
        raise ApiError("VALIDATION", "조회는 erp_get 을 쓰세요.")
    r = api("POST", "/mcp/call", {"method": method, "path": a["path"], "query": a.get("query"), "body": a.get("body"),
                                  "note": a.get("reason") or ""})
    return r["text"]


def t_html(a):
    r = api("POST", "/mcp/html", {"title": a.get("title") or "결과", "html": a["html"]})
    return r["message"]


S = {"type": "string"}
TOOLS = [
    ("erp_whoami",
     "로그인한 ERP 사용자·활성 권한·허용 법인·Claude 저장 모드와, 현재 권한으로 쓸 수 있는 메뉴 목록(조회/저장 API 수)을 본다. 대화 처음에 한 번 호출하라.",
     {}, [], t_whoami, True),
    ("erp_find_apis",
     "현재 권한으로 부를 수 있는 ERP API 를 찾는다. query: 경로·메뉴명 검색어(공백=AND, 예: 'employees', '급여 대장', 'departments'). "
     "menu: 메뉴 코드(10, 10-10 등 하위 포함) 또는 'self'(본인 업무). method: GET·POST·PUT·DELETE.",
     {"query": S, "menu": S, "method": S, "limit": {"type": "integer"}}, [], t_find, True),
    ("erp_describe_api", "API 하나의 인자·본문 필드·허용 여부를 본다.",
     {"method": S, "path": {"type": "string", "description": "예: /api/hr/employees/{empNo} 또는 실제 값 /api/hr/employees/E001"}},
     ["path"], t_describe, True),
    ("erp_get",
     "ERP 데이터를 조회한다(GET). path 에 경로 변수는 실제 값으로 넣고, 쿼리 인자는 query 객체로 넘긴다. 결과는 JSON 텍스트.",
     {"path": {"type": "string", "description": "예: /api/hr/employees"},
      "query": {"type": "object", "description": "쿼리 인자 {이름: 값}"}}, ["path"], t_get, True),
    ("erp_save",
     "ERP 데이터를 등록·수정·삭제한다(POST·PUT·DELETE·PATCH). 사용자가 명시적으로 요청했을 때만 호출하라. "
     "호출 전 erp_get 으로 현재 값을 확인하고, reason 에 무엇을 왜 바꾸는지 한 줄로 적어라(승인 카드에 표시). "
     "erpmgr 설정이 '확인 후 저장'이면 사용자가 화면에서 승인할 때까지 기다린다.",
     {"method": {"type": "string", "enum": ["POST", "PUT", "DELETE", "PATCH"]}, "path": S,
      "query": {"type": "object"}, "body": {"description": "요청 본문(JSON 객체 또는 배열)"},
      "reason": {"type": "string", "description": "변경 내용 요약(사용자 승인 화면에 표시)"}},
     ["method", "path"], t_save, False),
    ("erp_show_html",
     "조회·분석 결과를 HTML 로 erpmgr 화면 '결과' 영역에 보기 좋게 띄운다(파일로도 저장). "
     "html 은 <body> 안 내용만 줘도 된다 — 기본 스타일 제공: table/th/td(td.num 오른쪽 정렬), .cards>.card>.k/.v(숫자 카드), "
     ".badge(.ok/.bad/.warn), .bar(막대, style=width:%), h1·h2·.sub. 외부 CSS·JS·이미지는 차단되니 인라인 style/script·SVG 만 써라.",
     {"title": S, "html": S}, ["html"], t_html, False),
]
HANDLERS = {n: fn for n, _, _, _, fn, _ in TOOLS}


def tool_list():
    return [{"name": n, "description": d, "inputSchema": {"type": "object", "properties": p, "required": r},
             "annotations": {"readOnlyHint": ro, "destructiveHint": n == "erp_save", "openWorldHint": False}}
            for n, d, p, r, _, ro in TOOLS]


INSTRUCTIONS = (
    "erpmgr(SigmaERP 관리 프로그램) 연동. 사용자가 erpmgr 에서 자기 ERP 계정으로 로그인한 세션을 쓴다 — "
    "그 사용자의 현재 권한(메뉴) 안의 API 만 부를 수 있다. erp_whoami 로 시작 → erp_find_apis 로 API 찾기 → erp_get 조회 → "
    "결과는 erp_show_html 로 표·카드로 보여 주기. 저장(erp_save)은 사용자가 요청했을 때만, 현재 값을 확인한 뒤.")


# ------------------------------------------------------------------ JSON-RPC(stdio)
def handle(msg: dict):
    mid, method, params = msg.get("id"), msg.get("method"), msg.get("params") or {}
    if method == "initialize":
        return {"protocolVersion": params.get("protocolVersion") or PROTOCOL,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "erpmgr", "version": VERSION}, "instructions": INSTRUCTIONS}
    if method == "ping":
        return {}
    if method == "tools/list":
        return {"tools": tool_list()}
    if method == "tools/call":
        name, args = params.get("name"), params.get("arguments") or {}
        fn = HANDLERS.get(name)
        if not fn:
            raise LookupError(f"없는 도구: {name}")
        try:
            return {"content": [{"type": "text", "text": fn(args)}]}
        except ApiError as e:
            return {"content": [{"type": "text", "text": f"[{e.code}] {e.message}{_hint(e)}"}], "isError": True}
        except KeyError as e:
            return {"content": [{"type": "text", "text": f"인자가 빠졌습니다: {e}"}], "isError": True}
    if mid is None:
        return None
    raise LookupError(f"Method not found: {method}")


def main():
    stdin = sys.stdin.buffer
    stdout = sys.stdout.buffer
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        mid = msg.get("id")
        try:
            res = handle(msg)
            if mid is None:
                continue
            out = {"jsonrpc": "2.0", "id": mid, "result": res}
        except LookupError as e:
            if mid is None:
                continue
            out = {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": str(e)}}
        except Exception as e:
            if mid is None:
                continue
            out = {"jsonrpc": "2.0", "id": mid, "error": {"code": -32603, "message": f"{type(e).__name__}: {e}"}}
        stdout.write(json.dumps(out, ensure_ascii=False).encode("utf-8") + b"\n")
        stdout.flush()


if __name__ == "__main__":
    main()
