"""ERP(SigmaERP/HCM) 사용자 세션.

ERP 웹 화면과 똑같이 사용자 ID·비밀번호로 로그인한다(POST /api/auth/login).
  - 세션 쿠키 HCM_SID, CSRF 쿠키 HCM_XSRF → 쓰기 요청마다 X-XSRF-TOKEN 헤더
  - 2단계 인증이 켜진 사용자: {"mfaRequired":true} → POST /api/auth/mfa/verify {code}
  - 로그인 결과(me): 사용자·회사·보유 권한(responsibilities)·활성 권한·메뉴 트리·허용 법인·읽기 전용
비밀번호와 쿠키는 이 프로세스 메모리에만 둔다(디스크·로그에 남기지 않음).
이 프로그램의 모든 ERP 호출은 이 세션으로 나가므로 ERP 서버의 메뉴 권한·데이터 권한(법인)·감사 로그가 그대로 적용된다.
"""
import threading
import time
from urllib.parse import urlparse

import httpx

from .. import __version__, config
from ..errors import ErpError, NotLoggedIn, ValidationError

UA = f"erpmgr/{__version__}"
TEST_TRANSPORT: httpx.BaseTransport | None = None     # 테스트에서 가짜 ERP 를 꽂는다


def normalize_url(url: str) -> str:
    u = (url or "").strip().rstrip("/")
    if not u:
        raise ValidationError("ERP 주소를 입력하세요.")
    if "://" not in u:
        u = "https://" + u
    p = urlparse(u)
    if p.scheme not in ("http", "https") or not p.netloc:
        raise ValidationError(f"ERP 주소 형식이 잘못되었습니다: {url}")
    return f"{p.scheme}://{p.netloc}{p.path.rstrip('/')}"


def _err_text(r: httpx.Response) -> str:
    try:
        d = r.json()
        if isinstance(d, dict):
            return str(d.get("message") or d.get("error") or d.get("detail") or d)
        return str(d)
    except ValueError:
        t = r.text.strip()
        if t.startswith("<"):
            return f"HTTP {r.status_code}"
        return t[:500] or f"HTTP {r.status_code}"


class ErpSession:
    def __init__(self, url: str, server: dict | None = None, transport: httpx.BaseTransport | None = None):
        self.url = normalize_url(url)
        self.server = server or {"id": None, "name": self.url, "is_prod": 0}
        self._http = httpx.Client(base_url=self.url, timeout=config.ERP_TIMEOUT, follow_redirects=False,
                                  headers={"User-Agent": UA, "Accept": "application/json"},
                                  transport=transport or TEST_TRANSPORT)
        self._lock = threading.RLock()
        self.me: dict | None = None
        self.login_id: str | None = None
        self.pending_mfa = False
        self.logged_in_at: float | None = None
        self.last_ok: float | None = None

    # ------------------------------------------------------------ 저수준
    def _xsrf(self) -> str | None:
        for c in self._http.cookies.jar:
            if c.name == "HCM_XSRF":
                return c.value
        return None

    def raw(self, method: str, path: str, params: dict | None = None, body=None, timeout: float | None = None) -> httpx.Response:
        if not path.startswith("/"):
            path = "/" + path
        headers = {}
        tok = self._xsrf()
        if tok:
            headers["X-XSRF-TOKEN"] = tok
        if body is not None:
            headers["Content-Type"] = "application/json"
        try:
            with self._lock:
                return self._http.request(method.upper(), path, params=params or None,
                                          json=body if body is not None else None, headers=headers,
                                          timeout=timeout or config.ERP_TIMEOUT)
        except httpx.TimeoutException:
            raise ErpError(f"ERP 응답 시간 초과({self.url}{path})") from None
        except httpx.HTTPError as e:
            raise ErpError(f"ERP 에 연결할 수 없습니다({self.url}): {e}") from None

    # ------------------------------------------------------------ 로그인
    def login(self, login_id: str, password: str) -> dict:
        login_id = (login_id or "").strip()
        if not login_id or not password:
            raise ValidationError("아이디와 비밀번호를 입력하세요.")
        self.raw("GET", "/api/auth/me")                     # CSRF 쿠키 받기(401 정상)
        r = self.raw("POST", "/api/auth/login", body={"loginId": login_id, "password": password})
        if r.status_code >= 400:
            raise ValidationError(_err_text(r), erp_status=r.status_code)
        d = r.json() if r.content else {}
        self.login_id = login_id
        if d.get("mfaRequired"):
            self.pending_mfa = True
            return {"mfaRequired": True}
        if d.get("mfaSetupRequired"):
            raise ValidationError("이 계정은 2단계 인증 등록이 필요합니다. ERP 웹 화면에서 먼저 인증 앱을 등록한 뒤 다시 로그인하세요.")
        return self._logged_in(d)

    def verify_mfa(self, code: str) -> dict:
        if not self.pending_mfa:
            raise ValidationError("2단계 인증을 기다리는 로그인이 없습니다. 다시 로그인하세요.")
        code = (code or "").strip()
        if not code.isdigit() or len(code) != 6:
            raise ValidationError("인증 앱의 6자리 숫자를 입력하세요.")
        r = self.raw("POST", "/api/auth/mfa/verify", body={"code": code})
        if r.status_code >= 400:
            raise ValidationError(_err_text(r), erp_status=r.status_code)
        self.pending_mfa = False
        return self._logged_in(r.json())

    def _logged_in(self, me: dict) -> dict:
        if not isinstance(me, dict) or "loginId" not in me:
            me = self.fetch_me()
        self.me = me
        self.logged_in_at = self.last_ok = time.time()
        return me

    def fetch_me(self) -> dict:
        r = self.raw("GET", "/api/auth/me")
        if r.status_code == 401:
            self.me = None
            raise NotLoggedIn("ERP 세션이 끝났습니다. 다시 로그인하세요.")
        if r.status_code >= 400:
            raise ErpError(_err_text(r))
        self.me = r.json()
        self.last_ok = time.time()
        return self.me

    def switch_responsibility(self, role_code: str) -> dict:
        r = self.raw("PUT", "/api/session/responsibility", body={"roleCode": role_code})
        if r.status_code == 401:
            raise NotLoggedIn("ERP 세션이 끝났습니다. 다시 로그인하세요.")
        if r.status_code >= 400:
            raise ValidationError(_err_text(r), erp_status=r.status_code)
        return self.fetch_me()

    def select_corp(self, corp_code: str) -> dict:
        r = self.raw("PUT", "/api/session/corp", body={"corpCode": corp_code or ""})
        if r.status_code >= 400:
            raise ValidationError(_err_text(r), erp_status=r.status_code)
        return r.json()

    def org(self) -> dict:
        r = self.raw("GET", "/api/session/org")
        if r.status_code >= 400:
            raise ValidationError(_err_text(r), erp_status=r.status_code)
        return r.json()

    def logout(self):
        try:
            if self.me:
                self.raw("POST", "/api/auth/logout", timeout=10)
        except Exception:
            pass
        self.me = None
        self._http.close()

    @property
    def active(self) -> bool:
        return self.me is not None


# ---------------------------------------------------------------- 현재 세션(단일 사용자 프로그램)
_current: ErpSession | None = None
_cur_lock = threading.Lock()


def current(required: bool = True) -> ErpSession | None:
    s = _current
    if required and (s is None or not s.active):
        raise NotLoggedIn("ERP 에 로그인하지 않았습니다.")
    return s


def set_current(s: ErpSession | None):
    global _current
    with _cur_lock:
        old = _current
        _current = s
    if old is not None and old is not s:
        old.logout()


def pending() -> ErpSession | None:
    return _current
