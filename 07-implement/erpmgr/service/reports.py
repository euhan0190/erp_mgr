"""Claude 가 만든 HTML 결과 보고서.

erp_show_html 도구로 받은 HTML 을 %APPDATA%\\erpmgr\\reports\\ 에 저장하고 erpmgr 화면 '결과' 영역에 띄운다.
화면에서는 sandbox iframe(srcdoc, 같은 출처 아님)으로 보여 주고, 문서 머리에 CSP 를 넣어
외부로 데이터를 보내거나 외부 스크립트를 불러오지 못하게 한다(ERP 데이터 유출 방지).
"""
import html as _html
import re
import threading
import time
from datetime import datetime
from pathlib import Path

from .. import config
from ..errors import NotFound, ValidationError

MAX_HTML = 3_000_000
CSP = ("default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; "
       "img-src data: blob:; font-src data:; connect-src 'none'; form-action 'none'")

BASE_CSS = """
:root{--bg:#fff;--fg:#1f2937;--mut:#6b7280;--line:#e5e7eb;--acc:#2563eb;--acc2:#eff6ff;--ok:#059669;--bad:#dc2626;--warn:#d97706}
*{box-sizing:border-box}body{margin:0;padding:20px 24px;font:14px/1.55 "Segoe UI","Malgun Gothic",sans-serif;color:var(--fg);background:var(--bg)}
h1{font-size:20px;margin:0 0 4px}h2{font-size:16px;margin:22px 0 8px}h3{font-size:14px;margin:16px 0 6px}
.sub,.muted{color:var(--mut);font-size:12px}
table{border-collapse:collapse;width:100%;margin:8px 0 16px;font-size:13px}
th,td{border-bottom:1px solid var(--line);padding:6px 10px;text-align:left;vertical-align:top}
th{background:#f9fafb;font-weight:600;color:#374151;position:sticky;top:0}
tr:hover td{background:#f9fafb}td.num,th.num{text-align:right;font-variant-numeric:tabular-nums}
.cards{display:grid;grid-template-columns:repeat(auto-fill,minmax(170px,1fr));gap:12px;margin:12px 0}
.card{border:1px solid var(--line);border-radius:10px;padding:12px 14px;background:#fff}
.card .k{font-size:12px;color:var(--mut)}.card .v{font-size:22px;font-weight:700;margin-top:2px}
.badge{display:inline-block;padding:1px 8px;border-radius:999px;font-size:12px;background:var(--acc2);color:var(--acc)}
.badge.ok{background:#ecfdf5;color:var(--ok)}.badge.bad{background:#fef2f2;color:var(--bad)}.badge.warn{background:#fffbeb;color:var(--warn)}
.bar{height:8px;border-radius:4px;background:var(--acc)}
"""

_lock = threading.Lock()
_latest: dict | None = None


def _dir() -> Path:
    d = Path(config.DATA_DIR) / "reports"
    d.mkdir(parents=True, exist_ok=True)
    return d


def wrap(title: str, body: str) -> str:
    """완전한 문서가 아니면 기본 스타일로 감싸고, CSP 메타를 머리에 넣는다."""
    meta = f'<meta http-equiv="Content-Security-Policy" content="{CSP}">'
    if re.search(r"<html[\s>]", body, re.I):
        doc = body
        if re.search(r"<head[^>]*>", doc, re.I):
            doc = re.sub(r"(<head[^>]*>)", lambda m: m.group(1) + meta + '<meta charset="utf-8">', doc, count=1, flags=re.I)
        else:
            doc = re.sub(r"(<html[^>]*>)", lambda m: m.group(1) + "<head>" + meta + "</head>", doc, count=1, flags=re.I)
        return doc
    return (f'<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8">{meta}<title>{_html.escape(title)}</title>'
            f"<style>{BASE_CSS}</style></head><body>{body}</body></html>")


def save(title: str, html: str, source: str = "claude") -> dict:
    global _latest
    title = (title or "결과").strip()[:120]
    if not html or not html.strip():
        raise ValidationError("HTML 내용이 없습니다.")
    if len(html) > MAX_HTML:
        raise ValidationError("HTML 이 너무 큽니다(3MB 이하).")
    doc = wrap(title, html)
    rid = datetime.now().strftime("%Y%m%d-%H%M%S-") + f"{int(time.time() * 1000) % 1000:03d}"
    safe = re.sub(r"[^\w가-힣-]+", "_", title)[:40].strip("_") or "report"
    path = _dir() / f"{rid}-{safe}.html"
    path.write_text(doc, encoding="utf-8")
    item = {"id": path.stem, "title": title, "file": str(path), "created": time.time(), "source": source}
    with _lock:
        _latest = item
    _prune()
    return item


def _prune(keep: int = 300):
    files = sorted(_dir().glob("*.html"))
    for f in files[:-keep]:
        try:
            f.unlink()
        except OSError:
            pass


def list_reports(limit: int = 50) -> list[dict]:
    out = []
    for f in sorted(_dir().glob("*.html"), reverse=True)[:limit]:
        parts = f.stem.split("-", 3)
        title = parts[3] if len(parts) > 3 else f.stem
        try:
            with open(f, encoding="utf-8") as fh:
                m = re.search(r"<title>(.*?)</title>", fh.read(4000), re.S | re.I)
            if m and m.group(1).strip():
                title = _html.unescape(m.group(1).strip())
        except OSError:
            pass
        out.append({"id": f.stem, "title": title, "file": str(f), "created": f.stat().st_mtime})
    return out


def get(rid: str) -> str:
    if not re.fullmatch(r"[\w가-힣-]+", rid or ""):
        raise ValidationError("보고서 ID 형식이 잘못되었습니다.")
    f = _dir() / f"{rid}.html"
    if not f.is_file():
        raise NotFound("보고서를 찾지 못했습니다.")
    return f.read_text(encoding="utf-8")


def latest() -> dict | None:
    return _latest
