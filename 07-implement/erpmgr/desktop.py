"""erpmgr 데스크톱 실행기.

  1) 127.0.0.1 의 빈 포트에 FastAPI(uvicorn)를 스레드로 시작
  2) pywebview(Windows: Edge WebView2) 창으로 화면을 연다
  3) %APPDATA%\\erpmgr\\server.json 에 주소·로컬 토큰을 적는다 → Claude 플러그인(erpmgr-mcp)이 여기로 붙는다
  4) 창을 닫으면 ERP 로그아웃 후 끝낸다

실행 인자: --selftest  창 없이 서버만 띄워 저장소·카탈로그·화면을 확인하고 결과를 출력한 뒤 끝낸다.
"""
import base64
import json
import os
import socket
import sys
import threading
import time
from pathlib import Path

APP_TITLE = "erpmgr — SigmaERP 관리"


def data_dir() -> Path:
    if os.environ.get("ERPMGR_DATA_DIR"):
        return Path(os.environ["ERPMGR_DATA_DIR"])
    return Path(os.environ.get("APPDATA") or str(Path.home())) / "erpmgr"


def _prepare_env():
    os.environ.setdefault("ERPMGR_DATA_DIR", str(data_dir()))
    Path(os.environ["ERPMGR_DATA_DIR"]).mkdir(parents=True, exist_ok=True)
    if sys.stdout is None or sys.stderr is None:      # 창 모드 exe: 콘솔 없음 → 파일 로그
        log = open(Path(os.environ["ERPMGR_DATA_DIR"]) / "erpmgr.log", "a", encoding="utf-8", buffering=1)
        sys.stdout = sys.stdout or log
        sys.stderr = sys.stderr or log


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def start_server(port: int):
    import uvicorn
    from erpmgr.main import app
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning", log_config=None))
    th = threading.Thread(target=server.run, name="erpmgr-server", daemon=True)
    th.start()
    t0 = time.time()
    while not server.started:
        if not th.is_alive() or time.time() - t0 > 30:
            raise RuntimeError("내장 서버를 시작하지 못했습니다. 로그: " + str(data_dir() / "erpmgr.log"))
        time.sleep(0.05)
    return server, th


class JsApi:
    """화면(JS)에서 부르는 데스크톱 기능."""

    def __init__(self):
        self._window = None

    def save_file(self, name: str, b64: str):
        import webview
        r = self._window.create_file_dialog(webview.FileDialog.SAVE, save_filename=name)
        if not r:
            return None
        path = r if isinstance(r, str) else r[0]
        Path(path).write_bytes(base64.b64decode(b64 or ""))
        return path

    def open_path(self, path: str):
        """보고서 파일을 기본 브라우저로 연다(erpmgr 데이터 폴더 안만)."""
        p = Path(path).resolve()
        if data_dir().resolve() not in p.parents or not p.is_file():
            return False
        os.startfile(str(p))  # noqa: S606 - 로컬 보고서 파일
        return True


def selftest() -> int:
    import urllib.request
    port = _free_port()
    server, th = start_server(port)
    out = {}
    try:
        from erpmgr import main as m
        for path in ("/api/health", "/api/servers", "/"):
            req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", headers={"X-Erpmgr-Token": m.API_TOKEN})
            with urllib.request.urlopen(req, timeout=10) as r:
                body = r.read()
                out[path] = json.loads(body) if path.startswith("/api") else {"status": r.status, "bytes": len(body)}
    finally:
        server.should_exit = True
        th.join(10)
    print(json.dumps({"data_dir": os.environ["ERPMGR_DATA_DIR"], **out}, ensure_ascii=False, indent=1))
    return 0 if out["/api/health"].get("catalog", 0) > 0 else 2


def main():
    _prepare_env()
    if "--selftest" in sys.argv:
        sys.exit(selftest())
    import webview
    from erpmgr import main as m
    port = _free_port()
    server, th = start_server(port)
    info = Path(os.environ["ERPMGR_DATA_DIR"]) / "server.json"
    try:
        info.write_text(json.dumps({"url": f"http://127.0.0.1:{port}", "token": m.API_TOKEN, "pid": os.getpid()}),
                        encoding="utf-8")
    except OSError:
        pass
    api = JsApi()
    win = webview.create_window(APP_TITLE, f"http://127.0.0.1:{port}/", js_api=api, width=1480, height=920,
                                min_size=(1024, 640), text_select=True)
    api._window = win
    webview.start(private_mode=False, storage_path=str(Path(os.environ["ERPMGR_DATA_DIR"]) / "webview"),
                  debug=os.environ.get("ERPMGR_DEVTOOLS") == "1")
    try:
        if json.loads(info.read_text(encoding="utf-8")).get("pid") == os.getpid():
            info.unlink()
    except (OSError, ValueError):
        pass
    server.should_exit = True      # lifespan 종료 → ERP 로그아웃
    th.join(10)


if __name__ == "__main__":
    main()
