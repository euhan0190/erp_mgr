"""erpmgr 화면 안 Claude 대화 패널·플러그인 설치.

이 PC 의 Claude Code CLI(`claude -p`)를 자식 프로세스로 돌린다 — 로그인·요금은 사용자의 Claude Code 계정.
Claude 가 쓸 수 있는 도구는 erpmgr MCP 도구뿐(--tools "" 로 파일·셸 도구 없음, --strict-mcp-config).
권한 안전장치(로그인 사용자의 메뉴 권한·Claude 저장 승인)는 erpmgr 서버(gateway) 쪽에 있다.
사용자 문장은 stdin 으로만 넘긴다(명령줄 인자는 고정값·경로뿐 → 셸 해석 위험 없음).
"""
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

from .. import config
from ..errors import NotFound, ValidationError
from ..store import sqlite as st

MARKET = "erpmgr-local"
PLUGIN = "erpmgr@erpmgr-local"
_NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_runs: dict[str, dict] = {}
_lock = threading.Lock()

GUIDE = """너는 ERP 관리 프로그램 erpmgr 화면 오른쪽 'Claude' 대화 패널 안에서 사용자와 대화한다.
사용자는 SigmaERP 에 자기 계정으로 로그인해 있고, 너는 그 사용자의 '현재 권한' 안에서만 ERP 데이터를 조회·저장할 수 있다.
erpmgr MCP 도구만 쓸 수 있다(파일·셸 도구 없음). 답은 한국어로 짧고 분명하게.
결과를 보여 줄 때는 표·숫자 카드·막대 등으로 정리해 erp_show_html 로 화면에 띄우고, 대화에는 핵심 요약만 쓴다.
"""


# ---------------------------------------------------------------- 위치 찾기
def app_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent.parent      # 07-implement


def plugin_dir() -> Path:
    return app_dir() / "claude-plugin"


def mcp_command() -> tuple[str, list[str]] | None:
    """MCP 서버 실행 방법: 배포본은 erpmgr-mcp.exe, 개발 환경은 python erpmgr_mcp.py."""
    py = plugin_dir() / "erpmgr" / "server" / "erpmgr_mcp.py"
    if py.is_file() and not getattr(sys, "frozen", False):      # 개발 환경: 늘 최신 소스로
        return sys.executable, [str(py)]
    exe = plugin_dir() / "erpmgr" / "bin" / "erpmgr-mcp.exe"
    if exe.is_file():
        return str(exe), []
    return None


def find_claude() -> str | None:
    p = (st.get_setting("claude_path", "") or "").strip()
    if p and Path(p).is_file():
        return p
    found = shutil.which("claude")
    if found:
        return found
    home = Path.home()
    for c in (home / ".local" / "bin" / "claude.exe",
              Path(os.environ.get("APPDATA", home)) / "npm" / "claude.cmd",
              Path(os.environ.get("LOCALAPPDATA", home)) / "Programs" / "claude" / "claude.exe"):
        if c.is_file():
            return str(c)
    return None


def _run(args: list[str], timeout=60, stdin: str | None = None) -> tuple[int, str]:
    try:
        r = subprocess.run(args, input=stdin, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=timeout, creationflags=_NOWIN)
        return r.returncode, ((r.stdout or "") + (r.stderr or "")).strip()
    except subprocess.TimeoutExpired:
        return -1, f"시간 초과({timeout}초)"
    except OSError as e:
        return -1, str(e)


def status() -> dict:
    exe = find_claude()
    out = {"claude": exe, "version": None, "plugin_installed": None, "plugin_dir": str(plugin_dir()),
           "plugin_dir_ok": (plugin_dir() / ".claude-plugin" / "marketplace.json").is_file(),
           "mcp": bool(mcp_command()), "model": st.get_setting("claude_model", "") or ""}
    if exe:
        rc, txt = _run([exe, "--version"], timeout=30)
        out["version"] = txt.splitlines()[0] if rc == 0 and txt else None
        if out["version"] is None:
            out["error"] = txt[:500]
        rc, txt = _run([exe, "plugin", "list"], timeout=60)
        if rc == 0:
            out["plugin_installed"] = PLUGIN in txt
    return out


def install_plugin() -> dict:
    """`claude plugin marketplace add <배포본 claude-plugin>` → `claude plugin install erpmgr@erpmgr-local`."""
    exe = find_claude()
    if not exe:
        raise ValidationError("Claude Code 를 찾지 못했습니다. 먼저 Claude Code 를 설치하세요('설치 안내').")
    pd = plugin_dir()
    if not (pd / ".claude-plugin" / "marketplace.json").is_file():
        raise ValidationError(f"플러그인 폴더가 없습니다: {pd}")
    if not (pd / "erpmgr" / "bin" / "erpmgr-mcp.exe").is_file():
        raise ValidationError("이 배포본에는 erpmgr-mcp.exe 가 없습니다(개발 환경). 배포본(build.ps1)에서 설치하세요.")
    steps = []
    rc, txt = _run([exe, "plugin", "marketplace", "add", str(pd)], timeout=120)
    if rc != 0 and "already" in txt.lower():                       # 이미 있으면 새 위치로 갱신
        _run([exe, "plugin", "marketplace", "remove", MARKET], timeout=60)
        rc, txt = _run([exe, "plugin", "marketplace", "add", str(pd)], timeout=120)
    steps.append({"step": "marketplace add", "ok": rc == 0, "output": txt[-2000:]})
    if rc == 0:
        _run([exe, "plugin", "marketplace", "update", MARKET], timeout=120)
        rc, txt = _run([exe, "plugin", "install", PLUGIN], timeout=180)
        if rc != 0 and "already" in txt.lower():
            rc, txt = _run([exe, "plugin", "update", PLUGIN], timeout=180)
            rc = 0 if rc == 0 or "already" in txt.lower() or "latest" in txt.lower() else rc
        steps.append({"step": "install", "ok": rc == 0, "output": txt[-2000:]})
    ok = all(s["ok"] for s in steps)
    return {"ok": ok, "steps": steps, "status": status() if ok else None}


# ---------------------------------------------------------------- 대화 실행
def _workdir() -> Path:
    d = Path(config.DATA_DIR) / "claude-chat"
    d.mkdir(parents=True, exist_ok=True)
    skill = plugin_dir() / "erpmgr" / "skills" / "erpmgr-erp" / "SKILL.md"
    text = GUIDE
    if skill.is_file():
        body = skill.read_text(encoding="utf-8")
        if body.startswith("---"):
            body = body.split("---", 2)[-1]
        text += "\n" + body
    (d / "system-prompt.md").write_text(text, encoding="utf-8")
    return d


def start(message: str, session: str | None, base_url: str, token: str) -> dict:
    message = (message or "").strip()
    if not message:
        raise ValidationError("보낼 내용이 없습니다.")
    exe = find_claude()
    if not exe:
        raise ValidationError("Claude Code 를 찾지 못했습니다. '플러그인' → 설치 안내를 보세요.")
    mcp = mcp_command()
    if not mcp:
        raise ValidationError("erpmgr MCP 서버(erpmgr-mcp.exe)를 찾지 못했습니다.")
    with _lock:
        if any(not r["done"] for r in _runs.values()):
            raise ValidationError("Claude 가 아직 답하는 중입니다. 끝나거나 중지한 뒤 보내세요.")
    wd = _workdir()
    menv = {"ERPMGR_URL": base_url.rstrip("/"), "ERPMGR_TOKEN": token}
    cfg = {"mcpServers": {"erpmgr": {"command": mcp[0], "args": mcp[1], "env": menv}}}
    (wd / "mcp.json").write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
    args = [exe, "-p", "--output-format", "stream-json", "--verbose", "--include-partial-messages",
            "--mcp-config", str(wd / "mcp.json"), "--strict-mcp-config", "--tools", "",
            "--allowedTools", "mcp__erpmgr__*", "--setting-sources", "",
            "--append-system-prompt-file", str(wd / "system-prompt.md")]
    model = (st.get_setting("claude_model", "") or "").strip()
    if model:
        args += ["--model", model]
    if session:
        if not all(c.isalnum() or c == "-" for c in session):
            raise ValidationError("대화 ID 형식이 잘못되었습니다.")
        args += ["--resume", session]
    env = {**os.environ, **menv}
    try:
        proc = subprocess.Popen(args, cwd=str(wd), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, env=env, creationflags=_NOWIN)
    except OSError as e:
        raise ValidationError(f"Claude Code 를 실행하지 못했습니다: {e}")
    rid = uuid.uuid4().hex
    run = {"id": rid, "proc": proc, "events": [], "done": False, "session": session, "started": time.time(),
           "stderr": ""}
    with _lock:
        for k in [k for k, r in _runs.items() if r["done"] and time.time() - r["started"] > 3600]:
            _runs.pop(k, None)
        _runs[rid] = run
    proc.stdin.write(message.encode("utf-8"))
    proc.stdin.close()
    threading.Thread(target=_read_err, args=(run,), daemon=True).start()
    threading.Thread(target=_read_out, args=(run,), daemon=True).start()
    return {"run": rid}


def _ev(run, **e):
    with _lock:
        run["events"].append(e)


def _short(x, n=1500) -> str:
    if isinstance(x, list):
        x = "\n".join(i.get("text", "") if isinstance(i, dict) else str(i) for i in x)
    s = x if isinstance(x, str) else json.dumps(x, ensure_ascii=False)
    return s if len(s) <= n else s[:n] + " …"


def _read_err(run):
    data = run["proc"].stderr.read() or b""
    run["stderr"] = data.decode("utf-8", "replace")[-4000:]


def _read_out(run):
    proc = run["proc"]
    got_result = False
    for raw in proc.stdout:
        try:
            d = json.loads(raw.decode("utf-8", "replace"))
        except ValueError:
            continue
        t = d.get("type")
        if d.get("session_id"):
            run["session"] = d["session_id"]
        if t == "system" and d.get("subtype") == "init":
            _ev(run, t="init", session=d.get("session_id"), model=d.get("model"))
        elif t == "stream_event":
            e = d.get("event") or {}
            if e.get("type") == "content_block_delta" and (e.get("delta") or {}).get("type") == "text_delta":
                _ev(run, t="text", d=e["delta"].get("text", ""))
            elif e.get("type") == "message_start":
                _ev(run, t="turn")
        elif t == "assistant":
            for b in (d.get("message") or {}).get("content") or []:
                if b.get("type") == "tool_use":
                    name = str(b.get("name", "")).replace("mcp__erpmgr__", "")
                    _ev(run, t="tool", id=b.get("id"), name=name, input=_short(b.get("input"), 4000))
        elif t == "user":
            for b in (d.get("message") or {}).get("content") or []:
                if isinstance(b, dict) and b.get("type") == "tool_result":
                    _ev(run, t="tool_result", id=b.get("tool_use_id"), error=bool(b.get("is_error")),
                        text=_short(b.get("content"), 20000))
        elif t == "result":
            got_result = True
            _ev(run, t="result", ok=not d.get("is_error"), text=d.get("result") if d.get("is_error") else None,
                cost=d.get("total_cost_usd"), ms=d.get("duration_ms"), session=d.get("session_id"))
    proc.wait()
    time.sleep(0.2)
    if not got_result:
        err = run.get("stderr") or ""
        hint = ""
        low = err.lower()
        if "login" in low or "auth" in low or "api key" in low:
            hint = " — 명령창에서 claude 를 한 번 실행해 로그인하세요."
        _ev(run, t="result", ok=False, text=(("중지했습니다." if run.get("stopped") else
                                              f"Claude Code 가 끝났습니다(코드 {proc.returncode}){hint}\n" + err[-1500:])).strip())
    run["done"] = True


def poll(rid: str, after: int = 0) -> dict:
    run = _runs.get(rid)
    if not run:
        raise NotFound("대화 실행을 찾지 못했습니다.")
    with _lock:
        ev = run["events"][after:]
        return {"events": ev, "next": after + len(ev), "done": run["done"] and len(run["events"]) == after + len(ev),
                "session": run["session"]}


def stop(rid: str) -> dict:
    run = _runs.get(rid)
    if not run:
        raise NotFound("대화 실행을 찾지 못했습니다.")
    if not run["done"]:
        run["stopped"] = True
        p = run["proc"]
        if os.name == "nt":       # claude.cmd → node 자식까지
            subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], capture_output=True, creationflags=_NOWIN)
        else:
            p.kill()
    return {"ok": True}


# 화면 '모델' 목록(LOV). 빈 값 = Claude Code 기본 모델. 목록에 없는 이름은 '직접 입력'으로 넣는다.
MODELS = [
    {"id": "", "name": "기본 (Claude Code 설정)"},
    {"id": "claude-opus-5-5", "name": "Claude Opus 5.5"},
    {"id": "claude-sonnet-5-5", "name": "Claude Sonnet 5.5"},
    {"id": "claude-haiku-5-5", "name": "Claude Haiku 5.5"},
    {"id": "claude-fable-5-2", "name": "Claude Fable 5.2"},
]


def set_model(model: str) -> dict:
    m = (model or "").strip()
    if m and not all(c.isalnum() or c in "-._[]" for c in m):
        raise ValidationError("모델 이름 형식이 잘못되었습니다.")
    st.set_setting("claude_model", m)
    return {"model": m}
