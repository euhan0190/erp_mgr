"""로컬 API: 로그인·권한·호출 관문·Claude 저장 승인·보고서."""
import threading
import time


def login(c, pw="pw"):
    sid = c.get("/api/servers").json()[0]["id"]
    return c.post("/api/login", json={"server_id": sid, "login_id": "hong", "password": pw})


def test_token_required(app_client):
    r = app_client.get("/api/servers", headers={"X-Erpmgr-Token": "bad"})
    assert r.status_code == 401
    assert app_client.get("/api/health").json()["ok"]


def test_login_wrong_password_then_ok(app_client, erp):
    r = login(app_client, "bad")
    assert r.status_code == 400 and "올바르지" in r.json()["message"]
    r = login(app_client)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["me"]["loginId"] == "hong" and "10-10" in d["menuIndex"]
    assert d["apiCounts"]["10-10"]["read"] > 0
    # 로그인 요청에 CSRF 헤더가 붙었는지
    login_call = [c for c in erp.calls if c[1] == "/api/auth/login"][-1]
    assert login_call[3] == "xsrf-1"
    assert app_client.get("/api/servers").json()[0]["last_login_id"] == "hong"


def test_mfa(app_client, erp):
    erp.mfa = True
    assert login(app_client).json() == {"mfaRequired": True}
    assert app_client.post("/api/login/mfa", json={"code": "000000"}).status_code == 400
    r = app_client.post("/api/login/mfa", json={"code": "123456"})
    assert r.status_code == 200 and r.json()["me"]["userName"] == "홍길동"


def test_call_gateway_allows_and_blocks(app_client, erp):
    assert app_client.post("/api/call", json={"path": "/api/screens/10-10/rows"}).status_code == 401
    login(app_client)
    r = app_client.post("/api/call", json={"path": "/api/screens/10-10/rows", "query": {"q": "김", "page": 0}})
    assert r.status_code == 200 and r.json()["ok"]
    assert erp.calls[-1][2] == {"q": "김", "page": "0"}
    n = len(erp.calls)
    r = app_client.post("/api/call", json={"path": "/api/screens/20-10/rows"})
    assert r.status_code == 403 and r.json()["code"] == "PERMISSION_DENIED"
    assert len(erp.calls) == n                                     # ERP 로 나가지 않음
    hist = app_client.get("/api/history").json()
    assert hist[0]["ok"] == 0 and "차단" in hist[0]["note"]


def test_switch_responsibility_changes_scope(app_client, erp):
    login(app_client)
    d = app_client.put("/api/session/responsibility", json={"role_code": "VIEWER"}).json()
    assert d["me"]["activeRole"] == "VIEWER" and d["me"]["readOnly"]
    r = app_client.post("/api/mcp/call", json={"method": "GET", "path": "/api/org/departments"})
    assert r.status_code == 403                                     # 90 기준정보 메뉴가 빠짐


def test_claude_write_modes(app_client, erp):
    login(app_client)
    body = {"method": "POST", "path": "/api/screens/10-62/rows", "body": {"emp_name": "박영희"}, "note": "신규 입사자 등록"}
    app_client.put("/api/settings", json={"claude_write": "off"})
    r = app_client.post("/api/mcp/call", json=body)
    assert r.status_code == 403 and r.json().get("code_hint") == "CLAUDE_WRITE_OFF"

    app_client.put("/api/settings", json={"claude_write": "confirm"})
    out = {}
    th = threading.Thread(target=lambda: out.setdefault("r", app_client.post("/api/mcp/call", json=body)))
    th.start()
    for _ in range(50):
        pend = app_client.get("/api/approvals").json()
        if pend:
            break
        time.sleep(0.1)
    assert pend and pend[0]["op"]["note"] == "신규 입사자 등록" and pend[0]["op"]["menuNames"] == ["직급(Grade)"]
    app_client.post(f"/api/approvals/{pend[0]['id']}", json={"approve": True})
    th.join(10)
    assert out["r"].status_code == 200 and out["r"].json()["ok"]
    assert erp.calls[-1][0] == "POST" and "박영희" in erp.calls[-1][4]

    th = threading.Thread(target=lambda: out.__setitem__("r", app_client.post("/api/mcp/call", json=body)))
    th.start()
    for _ in range(50):
        pend = app_client.get("/api/approvals").json()
        if pend:
            break
        time.sleep(0.1)
    app_client.post(f"/api/approvals/{pend[0]['id']}", json={"approve": False})
    th.join(10)
    assert out["r"].status_code == 409

    app_client.put("/api/settings", json={"claude_write": "auto"})
    assert app_client.post("/api/mcp/call", json=body).status_code == 200


def test_whoami_and_reports(app_client, erp):
    login(app_client)
    w = app_client.get("/api/mcp/whoami").json()
    assert w["activeRole"] == "HR_MANAGER" and any(s["code"] == "10-10" for s in w["screens"])
    assert not any(s["code"] == "20-10" for s in w["screens"])
    r = app_client.post("/api/mcp/html", json={"title": "부서별 인원", "html": "<h1>부서별</h1><table><tr><td>1</td></tr></table>"})
    rid = r.json()["id"]
    html = app_client.get(f"/api/reports/{rid}").text
    assert "Content-Security-Policy" in html and "<h1>부서별</h1>" in html
    assert app_client.get("/api/reports").json()["latest"]["id"] == rid


def test_logout(app_client, erp):
    login(app_client)
    app_client.post("/api/logout")
    assert not erp.logged_in
    assert app_client.get("/api/session").status_code == 401


def test_ui_settings_theme_windows_models(app_client):
    d = app_client.get("/api/settings").json()
    assert d["theme"] == "light" and d["result_windows"] == {"current": None, "items": []}
    assert d["claude_models"][0]["id"] == "" and any(m["id"].startswith("claude-") for m in d["claude_models"])

    assert app_client.put("/api/settings", json={"theme": "dark"}).json()["theme"] == "dark"
    assert app_client.put("/api/settings", json={"theme": "pink"}).status_code == 400

    w = {"current": "w2", "items": [{"id": "w1", "created": 1, "reports": ["20261213-1-a"]},
                                    {"id": "w2", "created": 2, "reports": ["ok-1", "../bad", 3]}]}
    d = app_client.put("/api/settings", json={"result_windows": w}).json()["result_windows"]
    assert d["current"] == "w2" and d["items"][1]["reports"] == ["ok-1"]          # 경로 문자 등 잘못된 ID 는 버림
    d = app_client.put("/api/settings", json={"result_windows": {"current": "zz", "items": w["items"]}}).json()
    assert d["result_windows"]["current"] == "w2"                                   # 없는 창 → 마지막 창
