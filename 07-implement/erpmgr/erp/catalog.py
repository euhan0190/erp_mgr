"""API 카탈로그와 권한 정책 — "로그인한 ERP 사용자의 권한 안에서만" Claude 가 ERP 를 다루게 한다.

카탈로그(catalog/catalog.json)는 tools/gen_catalog.py 가 ERP 백엔드 소스에서 만든다:
  엔드포인트(메서드·경로)마다 ERP 서버가 검사하는 메뉴 코드(requireMenu/requireWrite)·역할(requireRole)·인자.

정책(check):
  1) 카탈로그에 있는 /api/** 엔드포인트만(모르는 경로는 거부)
  2) 인증·2단계 인증·SSO·비밀번호·API 인증키·개발자 도구 등 보안 API 는 늘 거부
  3) 메뉴 검사가 있는 API → 그 메뉴 중 하나가 로그인 사용자의 활성 권한 메뉴(me.menus)에 있어야 함
     (탭으로 흡수된 화면은 tabOf 로 상위 메뉴 권한을 따름 — ERP MenuAccess 와 같음)
  4) 메뉴 검사가 없는 API → 본인 업무(자가서비스·결재함·조직도 등). ERP 서버가 로그인 본인으로 범위를 정한다
  5) 역할 검사가 있는 API → 그 역할을 보유해야 함
  6) 쓰기(GET 외) → 읽기 전용 권한이면 거부, Claude 쓰기는 화면의 'Claude 저장 허용'이 켜져 있어야 함
ERP 서버도 같은 세션으로 다시 검사하므로 이 정책은 '이중 안전장치'다.
"""
import json
import re
from functools import lru_cache

from .. import config
from ..errors import PermissionDenied

DENY_PREFIXES = (
    "/api/auth", "/api/session", "/api/dev", "/api/public", "/api/system/sso", "/api/sso",
    "/api/system/api-credentials", "/api/api-credentials", "/api/mfa", "/api/ui",
)
DENY_WORDS = ("password", "/mfa", "credential", "/secret")


@lru_cache(maxsize=1)
def load() -> dict:
    d = json.loads(config.CATALOG_FILE.read_text(encoding="utf-8"))
    for e in d["endpoints"]:
        e["_re"] = re.compile("^" + re.sub(r"\\\{[^/]+?\\\}", r"[^/]+", re.escape(e["path"])) + "$")
        e["_static"] = e["path"].count("{")
    return d


def endpoints() -> list[dict]:
    return load()["endpoints"]


def tab_of() -> dict:
    return load().get("tabOf", {})


def screens() -> dict:
    """공통 화면(/api/screens/{code}) 목록 {메뉴코드: {title, readOnly, desc}}."""
    return load().get("screens", {})


def _param_value(e: dict, path: str, name: str) -> str | None:
    """템플릿 경로에서 {name} 자리의 실제 값."""
    t = e["path"].strip("/").split("/")
    a = path.split("?")[0].strip("/").split("/")
    for ts, av in zip(t, a):
        if ts == "{" + name + "}":
            return av
    return None


def effective_menus(e: dict, path: str | None) -> list[str]:
    if e.get("menuParam") and path:
        v = _param_value(e, path, e["menuParam"])
        return [v] if v else []
    return e.get("menus") or []


def allowed_screens(me: dict) -> dict:
    allowed, tabs = allowed_menu_codes(me), tab_of()
    return {c: s for c, s in screens().items() if tabs.get(c, c) in allowed}


def find(method: str, path: str) -> dict | None:
    """메서드·실제 경로 → 엔드포인트. 정적 경로가 더 많이 맞는 것을 고른다(/x/meta > /x/{id})."""
    method = method.upper()
    path = "/" + path.split("?")[0].strip("/")
    best = None
    for e in endpoints():
        if e["method"] == method and e["_re"].match(path):
            if best is None or e["_static"] < best["_static"]:
                best = e
    return best


def flatten_menus(tree: list | None) -> dict[str, dict]:
    out: dict[str, dict] = {}

    def walk(nodes, parents):
        for n in nodes or []:
            out[n["code"]] = {"code": n["code"], "name": n.get("name"), "path": n.get("path"),
                              "group": " > ".join(parents)}
            walk(n.get("children"), parents + [n.get("name") or n["code"]])
    walk(tree, [])
    return out


def allowed_menu_codes(me: dict) -> set[str]:
    return set(flatten_menus(me.get("menus")).keys())


def is_denied_path(path: str) -> bool:
    p = path.lower()
    return p.startswith(DENY_PREFIXES) or any(w in p for w in DENY_WORDS)


def classify(e: dict, me: dict, path: str | None = None) -> tuple[bool, str]:
    """(허용, 사유). path(실제 경로)를 주면 경로 속 메뉴 코드(공통 화면 API)까지 확인한다."""
    if is_denied_path(e["path"]):
        return False, "보안 API(인증·세션·인증키·개발자 도구)는 erpmgr 에서 쓸 수 없습니다."
    roles = set(me.get("roles") or [])
    if e.get("roles") and not roles.intersection(e["roles"]):
        return False, f"이 API 는 역할 {', '.join(e['roles'])} 이(가) 필요합니다."
    if e.get("menuParam"):
        if path is None:
            if not allowed_screens(me):
                return False, "현재 권한에 공통 화면 메뉴가 없습니다."
        else:
            code = (effective_menus(e, path) or [""])[0]
            if code not in screens() and not e["path"].endswith("/{code}"):
                return False, f"공통 화면 {code} 이(가) 없습니다. erp_whoami 의 '공통 화면' 목록에서 고르세요."
            if tab_of().get(code, code) not in allowed_menu_codes(me):
                return False, f"현재 권한({me.get('activeRole')})에 메뉴 {code} 이(가) 없습니다."
            if e["method"] != "GET" and (screens().get(code) or {}).get("readOnly"):
                return False, f"화면 {code} 은(는) 조회 전용입니다."
    elif e.get("menus"):
        allowed = allowed_menu_codes(me)
        tabs = tab_of()
        if not any(tabs.get(m, m) in allowed for m in e["menus"]):
            return False, f"현재 권한({me.get('activeRole')})에 메뉴 {', '.join(e['menus'])} 이(가) 없습니다."
    if e["method"] != "GET" and me.get("readOnly"):
        return False, "읽기 전용 권한이라 저장·수정·삭제를 할 수 없습니다."
    return True, ""


def check(method: str, path: str, me: dict, actor: str, claude_write: bool) -> dict:
    """호출 가능한지 확인하고 엔드포인트를 돌려준다. 안 되면 PermissionDenied."""
    if not path.startswith("/api/"):
        raise PermissionDenied("ERP API 경로는 /api/ 로 시작해야 합니다.")
    if path.startswith("/api/v1/"):
        raise PermissionDenied("/api/v1(Open API)은 인증키 전용입니다. 사용자 로그인으로는 내부 API 를 씁니다.")
    if ".." in path or "//" in path:
        raise PermissionDenied("경로 형식이 잘못되었습니다.")
    e = find(method, path)
    if e is None:
        raise PermissionDenied(f"알 수 없는 API 입니다: {method.upper()} {path} — erp_find_apis 로 쓸 수 있는 API 를 찾으세요.")
    ok, why = classify(e, me, path)
    if not ok:
        raise PermissionDenied(why, menus=effective_menus(e, path))
    if actor == "claude" and e["method"] != "GET" and not claude_write:
        raise PermissionDenied("Claude 저장이 꺼져 있습니다. erpmgr 화면 왼쪽 아래 'Claude 저장 허용'을 켠 뒤 다시 요청하세요.",
                               code_hint="CLAUDE_WRITE_OFF")
    return e


def public_view(e: dict, menu_names: dict[str, dict] | None = None) -> dict:
    v = {k: e[k] for k in ("method", "path", "menus", "write", "params", "body", "bodyFields", "multipart") if k in e}
    v["write"] = e["method"] != "GET"
    v["kind"] = "screen" if e.get("menuParam") else "menu" if e.get("menus") else "self"
    if menu_names:
        tabs = tab_of()
        v["menuNames"] = ([f"공통 화면({{code}} = 메뉴 코드)"] if e.get("menuParam") else
                          [(menu_names.get(tabs.get(m, m)) or {}).get("name") or m for m in e.get("menus") or []])
    return v


def allowed_endpoints(me: dict) -> list[dict]:
    return [e for e in endpoints() if classify(e, me)[0] and not e.get("multipart")]


def _under(code: str, menu: str) -> bool:
    """메뉴 code 가 menu(자신 또는 상위 그룹) 아래인지. 10 → 10-10, 10-6 → 10-61."""
    return code == menu or code.startswith(menu + "-") or ("-" in menu and code.startswith(menu))


def search(me: dict, query: str = "", menu: str | None = None, method: str | None = None, limit: int = 60) -> list[dict]:
    names = flatten_menus(me.get("menus"))
    tabs = tab_of()
    words = [w for w in (query or "").lower().split() if w]
    out = []
    for e in allowed_endpoints(me):
        if method and e["method"] != method.upper():
            continue
        if menu:
            codes = {tabs.get(m, m) for m in e.get("menus") or []}
            if e.get("menuParam"):
                codes = {tabs.get(c, c) for c in allowed_screens(me)}
            if menu == "self":
                if e.get("menus") or e.get("menuParam"):
                    continue
            elif not any(_under(c, menu) for c in codes):
                continue
        v = public_view(e, names)
        hay = " ".join([e["path"], e.get("handler", ""), e.get("controller", ""), " ".join(v.get("menuNames") or []),
                        " ".join(names.get(tabs.get(m, m), {}).get("group", "") for m in e.get("menus") or [])]).lower()
        if words and not all(w in hay for w in words):
            continue
        out.append(v)
        if len(out) >= limit:
            break
    return out


def menu_summary(me: dict) -> list[dict]:
    """좌측 권한 트리용: 메뉴마다 조회/저장 API 수."""
    tabs = tab_of()
    counts: dict[str, list[int]] = {}
    scr = allowed_screens(me)
    for e in allowed_endpoints(me):
        if e.get("menuParam"):
            for code, sd in scr.items():
                if e["method"] != "GET" and sd.get("readOnly"):
                    continue
                c = counts.setdefault(tabs.get(code, code), [0, 0])
                c[0 if e["method"] == "GET" else 1] += 1
            continue
        for m in e.get("menus") or ["self"]:
            c = counts.setdefault(tabs.get(m, m), [0, 0])
            c[0 if e["method"] == "GET" else 1] += 1
    return [{"code": k, "read": v[0], "write": v[1]} for k, v in counts.items()]
