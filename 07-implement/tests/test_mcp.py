"""MCP 서버(erpmgr_mcp.py) → 실제로 띄운 erpmgr 로컬 서버 → 가짜 ERP 종단 간."""
import importlib.util
import socket
import threading
import time
from pathlib import Path

import pytest
import uvicorn

ROOT = Path(__file__).resolve().parent.parent


def _load_mcp():
    spec = importlib.util.spec_from_file_location("erpmgr_mcp", ROOT / "claude-plugin/erpmgr/server/erpmgr_mcp.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


@pytest.fixture()
def live(erp, monkeypatch):
    from erpmgr.main import app
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    th = threading.Thread(target=server.run, daemon=True)
    th.start()
    while not server.started:
        time.sleep(0.05)
    monkeypatch.setenv("ERPMGR_URL", f"http://127.0.0.1:{port}")
    monkeypatch.setenv("ERPMGR_TOKEN", "test-token")
    yield port
    server.should_exit = True
    th.join(5)


def call(m, name, args=None):
    r = m.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": args or {}}})
    return r.get("isError", False), r["content"][0]["text"]


def test_mcp_flow(live, erp):
    m = _load_mcp()
    init = m.handle({"id": 0, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}})
    assert init["serverInfo"]["name"] == "erpmgr"
    names = [t["name"] for t in m.handle({"id": 1, "method": "tools/list"})["tools"]]
    assert names == ["erp_whoami", "erp_find_apis", "erp_describe_api", "erp_get", "erp_save", "erp_show_html"]

    err, txt = call(m, "erp_whoami")
    assert err and "NOT_LOGGED_IN" in txt and "로그인" in txt

    from erpmgr.erp import client
    s = client.ErpSession("https://erp.example", {"id": 1, "name": "테스트", "is_prod": 0})
    s.login("hong", "pw")
    client.set_current(s)

    err, txt = call(m, "erp_whoami")
    assert not err and "HR_MANAGER" in txt and "10-62 | 직급(Grade)" in txt and "20-10" not in txt
    err, txt = call(m, "erp_find_apis", {"query": "certificates"})
    assert not err and "/api/hr/certificates" in txt and "approve" not in txt
    err, txt = call(m, "erp_get", {"path": "/api/screens/10-10/rows", "query": {"q": "김"}})
    assert not err and txt.startswith("HTTP 200") and "김철수" in txt
    err, txt = call(m, "erp_get", {"path": "/api/screens/20-10/rows"})
    assert err and "PERMISSION_DENIED" in txt and "우회" in txt
    from erpmgr.store import sqlite as st
    st.set_setting("claude_write", "auto")
    err, txt = call(m, "erp_save", {"method": "PUT", "path": "/api/screens/10-62/rows/7", "body": {"grade_name": "과장"},
                                    "reason": "직급명 수정"})
    assert not err and "HTTP 200" in txt
    err, txt = call(m, "erp_show_html", {"title": "테스트", "html": "<h1>ok</h1>"})
    assert not err and "결과" in txt
