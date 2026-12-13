# erpmgr — 기술 설계 (plan)

> 최종 갱신: 2026-12-13 (구현 기준 v1.0.0)

## 1. 스택
Python 3.12 · FastAPI/uvicorn · httpx(ERP 세션) · pywebview(WebView2) · SQLite · Vanilla JS · PyInstaller · pytest

## 2. 실행 구조
```
erpmgr.exe ─ pywebview 창 ── http://127.0.0.1:<임의>/  (index.html 에 로컬 토큰 주입)
   └ uvicorn(FastAPI) ─ /api/**  (X-Erpmgr-Token)
        ├ erp.client  ── httpx 세션(HCM_SID·HCM_XSRF) ──▶ https://erp.ptec.kr/api/**   (사용자 권한으로)
        ├ erp.catalog ── catalog.json (gen_catalog.py 가 hcm 소스에서 생성)
        ├ service.gateway ── 정책 확인 → 승인(approvals) → ERP 호출 → 이력(store)
        ├ service.reports ── %APPDATA%\erpmgr\reports\*.html
        └ service.claude_chat ── claude -p --mcp-config(erpmgr MCP 만) --tools ""
%APPDATA%\erpmgr\server.json {url, token, pid} ◀── erpmgr-mcp(.exe|.py)  ◀── Claude Code / Claude Desktop (플러그인)
```

## 3. 디렉터리
```
07-implement/
  erpmgr/ main.py · desktop.py · config.py · errors.py
          api/routes.py · erp/(client · catalog) · service/(gateway · approvals · reports · claude_chat) · store/sqlite.py
          static/(index.html · app.css · app.js) · catalog/catalog.json
  claude-plugin/ .claude-plugin/marketplace.json · erpmgr/(.mcp.json · server/erpmgr_mcp.py · skills/erpmgr-erp/SKILL.md)
  tools/gen_catalog.py · tests/ · desktop/(build.ps1 · erpmgr.spec · run.py) · docs/test-report.md
```

## 4. 로컬 API
| 경로 | 용도 |
|---|---|
| `GET /api/health` | 상태(토큰 불필요) |
| `GET/POST/PUT/DELETE /api/servers` | ERP 서버 목록 |
| `POST /api/login` · `/api/login/mfa` · `/api/logout` | 로그인 |
| `GET /api/session` · `PUT /api/session/responsibility` · `GET /api/session/org` · `PUT /api/session/corp` | 세션·권한 |
| `GET/PUT /api/settings` | claude_write · claude_model · claude_path |
| `GET /api/apis` · `POST /api/call` · `GET /api/history` | 화면용 API 검색·호출·이력 |
| `GET /api/approvals` · `POST /api/approvals/{id}` | 저장 승인 |
| `GET /api/reports` · `GET /api/reports/{id}` | 결과 HTML |
| `GET /api/mcp/whoami` · `/api/mcp/apis` · `/api/mcp/describe` · `POST /api/mcp/call` · `POST /api/mcp/html` | MCP 전용(actor=claude) |
| `GET /api/claude/status` · `POST /api/claude/install` · `POST /api/claude/chat` · `GET …/{run}` · `POST …/{run}/stop` | 대화 패널 |

## 5. 카탈로그 생성(gen_catalog.py)
- 클래스 `@RequestMapping` + 메서드 `@Get/Post/Put/Delete/PatchMapping` → 메서드·경로
- 메서드 본문 + 같은 클래스 보조 메서드(2단계)의 `guard.requireMenu/requireWrite/requireRole` → 메뉴·쓰기·역할 (문자열, `String`/`String[]` 상수 해석)
- `@PathVariable/@RequestParam/@RequestBody` → 인자, 본문 record 필드
- `/api/screens/{code}/…` → `menuParam=code`, `new ScreenDef("code","title")…desc()` → 공통 화면 91개
- `MenuAccess.TAB_OF` → 탭 상속
결과(2026-12-13): 엔드포인트 589 · 메뉴 검사 413 · 그 외 176(본인 업무·인증 등)
