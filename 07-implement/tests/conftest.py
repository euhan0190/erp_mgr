"""테스트 공통: 임시 데이터 폴더 + 가짜 ERP(httpx MockTransport)."""
import json
import os
import sys
import tempfile
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ["ERPMGR_DATA_DIR"] = tempfile.mkdtemp(prefix="erpmgr-test-")
os.environ["ERPMGR_TOKEN"] = "test-token"

MENUS = [
    {"code": "10", "name": "인사관리", "path": None, "children": [
        {"code": "10-10", "name": "사원 통합관리", "path": "/app/hr/employees", "children": []},
        {"code": "10-90", "name": "증명서 신청/조회", "path": "/app/hr/certificates", "children": []},
        {"code": "10-62", "name": "직급(Grade)", "path": "/app/hr/grades", "children": []},
    ]},
    {"code": "90", "name": "기준정보", "path": None, "children": [
        {"code": "90-10", "name": "조직", "path": "/app/org", "children": []},
    ]},
]


def make_me(role="HR_MANAGER", read_only=False, menus=None):
    return {"userId": 1, "loginId": "hong", "userName": "홍길동", "role": role, "roles": [role], "activeRole": role,
            "responsibilities": [{"code": "HR_MANAGER", "name": "인사담당"}, {"code": "VIEWER", "name": "조회자"}],
            "allowedCorps": ["C01"], "readOnly": read_only, "company": {"id": 1, "code": "DEMO", "name": "데모"},
            "plan": {}, "menus": MENUS if menus is None else menus, "ui": {}}


class FakeErp:
    """ERP 서버 흉내: 로그인·MFA·me·권한 전환·임의 API 응답·호출 기록."""

    def __init__(self):
        self.calls = []
        self.logged_in = False
        self.mfa = False
        self.role = "HR_MANAGER"

    def handler(self, req: httpx.Request) -> httpx.Response:
        p = req.url.path
        self.calls.append((req.method, p, dict(req.url.params), req.headers.get("x-xsrf-token"),
                           req.content.decode() if req.content else None))
        ck = {"set-cookie": "HCM_XSRF=xsrf-1; Path=/"}
        if p == "/api/auth/me":
            if not self.logged_in:
                return httpx.Response(401, json={"error": "로그인이 필요합니다"}, headers=ck)
            return httpx.Response(200, json=make_me(self.role, self.role == "VIEWER",
                                                    MENUS if self.role != "VIEWER" else MENUS[:1]))
        if p == "/api/auth/login":
            b = json.loads(req.content)
            if b["password"] != "pw":
                return httpx.Response(401, json={"error": "아이디 또는 비밀번호가 올바르지 않습니다"})
            if self.mfa:
                return httpx.Response(200, json={"mfaRequired": True})
            self.logged_in = True
            return httpx.Response(200, json=make_me(self.role), headers={"set-cookie": "HCM_SID=s1; Path=/; HttpOnly"})
        if p == "/api/auth/mfa/verify":
            if json.loads(req.content)["code"] != "123456":
                return httpx.Response(400, json={"error": "코드가 맞지 않습니다"})
            self.logged_in = True
            return httpx.Response(200, json=make_me(self.role))
        if p == "/api/auth/logout":
            self.logged_in = False
            return httpx.Response(204)
        if p == "/api/session/responsibility" and req.method == "PUT":
            self.role = json.loads(req.content)["roleCode"]
            return httpx.Response(200, json={"active": self.role})
        if not self.logged_in:
            return httpx.Response(401, json={"error": "로그인이 필요합니다"})
        if (p.startswith("/api/hr/employees") or p.endswith("/rows")) and req.method == "GET":
            return httpx.Response(200, json={"content": [{"empNo": "E001", "name": "김철수", "salary": 3000000}],
                                             "total": 1})
        if req.method in ("POST", "PUT", "DELETE"):
            return httpx.Response(200, json={"ok": True, "echo": json.loads(req.content) if req.content else None})
        return httpx.Response(200, json={"path": p})


@pytest.fixture()
def erp(monkeypatch):
    from erpmgr.erp import client
    from erpmgr.store import sqlite as st
    fake = FakeErp()
    monkeypatch.setattr(client, "TEST_TRANSPORT", httpx.MockTransport(fake.handler))
    st.reset_for_tests()
    os.environ["ERPMGR_DATA_DIR"] = tempfile.mkdtemp(prefix="erpmgr-test-")
    from erpmgr import config
    monkeypatch.setattr(config, "DATA_DIR", Path(os.environ["ERPMGR_DATA_DIR"]))
    client.set_current(None)
    yield fake
    client.set_current(None)
    st.reset_for_tests()


@pytest.fixture()
def app_client(erp):
    from fastapi.testclient import TestClient
    from erpmgr.main import app
    with TestClient(app) as c:
        c.headers["X-Erpmgr-Token"] = "test-token"
        yield c
