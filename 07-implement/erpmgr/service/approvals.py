"""Claude 저장(쓰기) 승인 대기열.

Claude 가 등록·수정·삭제 API 를 부르면(설정이 '확인 후 저장'일 때) 호출이 여기서 멈추고,
erpmgr 화면에 승인 카드(메서드·경로·본문)가 뜬다. 사용자가 [저장 승인] 하면 진행, [거부] 하거나 시간이 지나면 취소.
"""
import threading
import time
import uuid

TIMEOUT = 300
_lock = threading.Lock()
_items: dict[str, dict] = {}


def request(op: dict, timeout: int = TIMEOUT) -> tuple[bool, str]:
    """승인될 때까지 기다린다 → (승인 여부, 사유)."""
    aid = uuid.uuid4().hex[:12]
    item = {"id": aid, "op": op, "created": time.time(), "state": "pending", "reason": "", "event": threading.Event()}
    with _lock:
        _items[aid] = item
    ok = item["event"].wait(timeout)
    with _lock:
        _items.pop(aid, None)
    if not ok:
        return False, f"{timeout // 60}분 안에 승인되지 않아 취소했습니다."
    return item["state"] == "approved", item["reason"]


def pending() -> list[dict]:
    with _lock:
        return [{"id": i["id"], "op": i["op"], "created": i["created"],
                 "left": max(0, int(TIMEOUT - (time.time() - i["created"])))}
                for i in _items.values() if i["state"] == "pending"]


def decide(aid: str, approve: bool, reason: str = "") -> bool:
    with _lock:
        item = _items.get(aid)
        if not item or item["state"] != "pending":
            return False
        item["state"] = "approved" if approve else "rejected"
        item["reason"] = reason or ("" if approve else "사용자가 거부했습니다.")
    item["event"].set()
    return True


def cancel_all(reason: str = "로그아웃으로 취소했습니다."):
    with _lock:
        items = list(_items.values())
    for i in items:
        decide(i["id"], False, reason)
