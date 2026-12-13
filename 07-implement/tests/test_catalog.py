"""카탈로그·권한 정책(실제 ERP 소스에서 만든 catalog.json 기준)."""
import pytest

from conftest import MENUS, make_me
from erpmgr.erp import catalog
from erpmgr.errors import PermissionDenied


def test_catalog_loaded_and_has_screens():
    d = catalog.load()
    assert d["count"] > 400
    assert "10-10" in catalog.screens()
    assert catalog.tab_of().get("10-20") == "10-10"


def test_find_prefers_static_segment():
    e = catalog.find("GET", "/api/hr/certificates/meta")
    assert e["path"] == "/api/hr/certificates/meta"
    e = catalog.find("GET", "/api/hr/certificates/emp/E001")
    assert e["path"] == "/api/hr/certificates/emp/{empNo}"
    assert catalog.find("GET", "/api/nope/x") is None


def test_menu_guard_allows_only_users_menus():
    me = make_me()
    catalog.check("GET", "/api/hr/certificates", me, "user", True)            # 10-90 있음
    with pytest.raises(PermissionDenied):
        catalog.check("POST", "/api/hr/certificates/approve", me, "user", True)   # 10-92 없음


def test_screens_by_path_code_and_tab_inheritance():
    me = make_me()
    catalog.check("GET", "/api/screens/10-10/rows", me, "claude", True)
    catalog.check("GET", "/api/screens/10-20/rows", me, "claude", True)          # 10-20 탭 → 10-10 권한
    with pytest.raises(PermissionDenied):
        catalog.check("GET", "/api/screens/20-10/rows", me, "claude", True)      # 급여항목 마스터: 권한 없음
    with pytest.raises(PermissionDenied):
        catalog.check("POST", "/api/screens/10-50/rows", me, "claude", True)     # 메뉴 없음


def test_read_only_and_claude_write_switch():
    me = make_me(read_only=True)
    with pytest.raises(PermissionDenied, match="읽기 전용"):
        catalog.check("POST", "/api/screens/10-62/rows", me, "user", True)
    me = make_me()
    with pytest.raises(PermissionDenied, match="Claude 저장이 꺼져"):
        catalog.check("POST", "/api/screens/10-62/rows", me, "claude", False)
    catalog.check("POST", "/api/screens/10-62/rows", me, "user", False)          # 사용자 직접 호출은 스위치와 무관


def test_security_apis_always_denied():
    me = make_me(menus=MENUS + [{"code": "99", "name": "시스템", "path": None, "children": [
        {"code": "99-95", "name": "API 인증키", "path": "/x", "children": []}]}])
    for m, p in [("POST", "/api/auth/password"), ("PUT", "/api/session/responsibility"), ("GET", "/api/v1/employees")]:
        with pytest.raises(PermissionDenied):
            catalog.check(m, p, me, "claude", True)


def test_search_and_summary():
    me = make_me()
    rows = catalog.search(me, "certificates")
    assert rows and all("/certificates" in r["path"] for r in rows)
    assert all(r["path"] != "/api/hr/certificates/approve" for r in rows)
    summ = {c["code"]: c for c in catalog.menu_summary(me)}
    assert summ["10-10"]["read"] > 0 and summ["10-10"]["write"] > 0


def test_read_only_screen_rejects_write():
    with pytest.raises(PermissionDenied, match="조회 전용"):
        catalog.check("POST", "/api/screens/10-10/rows", make_me(), "user", True)
