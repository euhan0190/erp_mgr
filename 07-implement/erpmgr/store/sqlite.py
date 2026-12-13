"""로컬 저장소(SQLite, %APPDATA%\\erpmgr\\erpmgr.db).

저장하는 것: ERP 서버 목록(이름·주소·운영 여부·마지막 로그인 ID), 설정, 호출 이력.
저장하지 않는 것: ERP 비밀번호·세션 쿠키(메모리에만 둔다), 호출 본문 전체(요약만).
"""
import json
import shutil
import sqlite3
import threading
import time
from datetime import datetime
from pathlib import Path

from .. import config

SCHEMA_VERSION = 1
_lock = threading.RLock()
_conn: sqlite3.Connection | None = None
_conn_path: Path | None = None

DDL = """
create table if not exists meta(key text primary key, value text);
create table if not exists servers(
  id integer primary key autoincrement,
  name text not null unique,
  url text not null,
  is_prod integer not null default 0,
  last_login_id text,
  sort_no integer not null default 0,
  created_at text not null);
create table if not exists settings(key text primary key, value text);
create table if not exists history(
  id integer primary key autoincrement,
  ts text not null,
  actor text not null,            -- user | claude
  server text, login_id text, role text,
  method text not null, path text not null,
  status integer, ms integer, ok integer,
  menus text, note text);
create index if not exists ix_history_ts on history(ts);
"""


def db() -> sqlite3.Connection:
    global _conn, _conn_path
    path = Path(config.DATA_DIR) / "erpmgr.db"
    with _lock:
        if _conn is not None and _conn_path == path:
            return _conn
        path.parent.mkdir(parents=True, exist_ok=True)
        _backup(path)
        c = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        c.row_factory = sqlite3.Row
        c.executescript(DDL)
        c.execute("insert or ignore into meta(key, value) values('schema', ?)", (str(SCHEMA_VERSION),))
        if not c.execute("select 1 from servers limit 1").fetchone():
            c.execute("insert into servers(name, url, is_prod, created_at) values(?,?,1,?)",
                      ("SigmaERP 운영", config.DEFAULT_ERP_URL, _now()))
        _conn, _conn_path = c, path
        return c


def reset_for_tests():
    global _conn, _conn_path
    with _lock:
        if _conn is not None:
            _conn.close()
        _conn, _conn_path = None, None


def _backup(path: Path):
    """하루 1개 사본(최근 14개)."""
    if not path.is_file():
        return
    bdir = path.parent / "backups"
    bdir.mkdir(exist_ok=True)
    target = bdir / f"erpmgr-{datetime.now():%Y%m%d}.db"
    if not target.exists():
        try:
            shutil.copy2(path, target)
        except OSError:
            return
    for old in sorted(bdir.glob("erpmgr-*.db"))[:-14]:
        try:
            old.unlink()
        except OSError:
            pass


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def rows(sql: str, args=()) -> list[dict]:
    with _lock:
        return [dict(r) for r in db().execute(sql, args).fetchall()]


def row(sql: str, args=()) -> dict | None:
    r = rows(sql, args)
    return r[0] if r else None


def execute(sql: str, args=()) -> int:
    with _lock:
        cur = db().execute(sql, args)
        return cur.lastrowid


# ---------------------------------------------------------------- 서버
def list_servers() -> list[dict]:
    return rows("select id, name, url, is_prod, last_login_id from servers order by sort_no, id")


def get_server(sid: int) -> dict | None:
    return row("select id, name, url, is_prod, last_login_id from servers where id=?", (sid,))


def save_server(sid: int | None, name: str, url: str, is_prod: bool) -> int:
    if sid:
        execute("update servers set name=?, url=?, is_prod=? where id=?", (name, url, int(is_prod), sid))
        return sid
    return execute("insert into servers(name, url, is_prod, created_at) values(?,?,?,?)", (name, url, int(is_prod), _now()))


def delete_server(sid: int):
    execute("delete from servers where id=?", (sid,))


def set_last_login(sid: int, login_id: str):
    execute("update servers set last_login_id=? where id=?", (login_id, sid))


# ---------------------------------------------------------------- 설정
def get_setting(key: str, default=None):
    r = row("select value from settings where key=?", (key,))
    if r is None:
        return default
    try:
        return json.loads(r["value"])
    except ValueError:
        return r["value"]


def set_setting(key: str, value):
    execute("insert into settings(key, value) values(?,?) on conflict(key) do update set value=excluded.value",
            (key, json.dumps(value, ensure_ascii=False)))


def all_settings() -> dict:
    out = {}
    for r in rows("select key, value from settings"):
        try:
            out[r["key"]] = json.loads(r["value"])
        except ValueError:
            out[r["key"]] = r["value"]
    return out


# ---------------------------------------------------------------- 이력
def add_history(actor: str, server: str | None, login_id: str | None, role: str | None, method: str, path: str,
                status: int | None, ms: int | None, ok: bool, menus: list[str] | None = None, note: str | None = None):
    execute("""insert into history(ts, actor, server, login_id, role, method, path, status, ms, ok, menus, note)
               values(?,?,?,?,?,?,?,?,?,?,?,?)""",
            (_now(), actor, server, login_id, role, method, path, status, ms, int(ok), ",".join(menus or []),
             (note or "")[:500]))
    # 오래된 이력 정리(최근 5000건)
    if int(time.time()) % 50 == 0:
        execute("delete from history where id < (select coalesce(max(id),0) - 5000 from history)")


def list_history(limit: int = 200, actor: str | None = None) -> list[dict]:
    if actor:
        return rows("select * from history where actor=? order by id desc limit ?", (actor, limit))
    return rows("select * from history order by id desc limit ?", (limit,))
