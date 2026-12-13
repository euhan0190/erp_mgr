# erpmgr — 프로젝트 헌법 (Constitution)

> 불변 원칙. 02~07 단계 산출물은 이 원칙을 위반할 수 없다. 근거: `001 요구사항.txt`
> 참고: `../dbmgr`(구조·데스크톱·Claude 연동), `C:\projects\claude\hcm`(SigmaERP 소스·인증·권한), `hcm/09-mcp`(ERP Open API MCP)

버전: v1.0.0

## 1. 제품 원칙
- P-01 **Python PC 프로그램**: FastAPI 로컬 서버(127.0.0.1, 임의 포트) + pywebview(WebView2) 창, PyInstaller exe 로 배포한다.
- P-02 **ERP 사용자 로그인**: ERP 웹과 같은 사용자 ID·비밀번호(2단계 인증 포함)로 로그인한다. API 인증키(Open API)가 아니라 사용자 세션을 쓴다.
- P-03 **권한 안에서만**: 화면 왼쪽에 로그인 사용자의 보유 권한(Responsibility)·활성 권한·메뉴·허용 법인을 보여 주고,
  Claude 는 **활성 권한의 메뉴 안의 API 만** 부른다. 권한을 바꾸면 Claude 의 범위도 즉시 바뀐다.
- P-04 **핵심 기능 = 로컬 Claude 플러그인으로 ERP 데이터 조회·저장**. 결과는 HTML(표·카드·차트)로 화면에 보여 준다.
- P-05 기능 중심. 부가 화면(API 탐색기 등)은 만들지 않는다.

## 2. 보안 원칙
- S-01 **이중 검사**: erpmgr 가 카탈로그 정책으로 먼저 거부하고, 허용한 호출도 사용자 세션으로 나가 ERP 서버가 다시 검사한다(메뉴·데이터 권한·감사 로그).
- S-02 인증·세션·2단계 인증·SSO·비밀번호·API 인증키·개발자 도구 API 는 Claude·화면 모두 호출할 수 없다.
- S-03 **Claude 저장 통제**: 쓰기(GET 외)는 설정 `꺼짐 / 확인 후(기본) / 자동`. '확인 후'는 화면 승인 카드에서 사용자가 승인해야 실행된다. 읽기 전용 권한은 쓰기 불가.
- S-04 ERP 비밀번호·세션 쿠키는 메모리에만 둔다(디스크·로그·이력에 남기지 않음).
- S-05 로컬 API 는 127.0.0.1 + Host 헤더 확인 + 실행마다 새로 만드는 토큰(X-Erpmgr-Token)으로 보호한다. 토큰은 화면(index.html 주입)과 MCP(server.json)만 안다.
- S-06 Claude 가 만든 HTML 은 sandbox iframe(같은 출처 아님) + CSP(외부 연결·외부 스크립트 차단)로만 보여 준다.

## 3. 데이터 원칙
- D-01 툴 데이터는 `%APPDATA%\erpmgr`: SQLite(ERP 서버 목록·설정·호출 이력), 결과 HTML(reports/). 하루 1개 백업(14개).
- D-02 ERP 에는 툴 전용 데이터·객체를 만들지 않는다. 모든 변경은 ERP API 로만.

## 4. 아키텍처 원칙
- A-01 `static`(화면) → `api`(로컬 REST) → `service`(gateway·approvals·reports·claude_chat) → `erp`(client 세션·catalog 정책) / `store`(SQLite).
- A-02 **API ↔ 메뉴 카탈로그는 ERP 소스에서 생성**(`tools/gen_catalog.py`): 컨트롤러 경로 + `guard.requireMenu/requireWrite/requireRole` + 공통 화면(`ScreenDef`) + 탭 상속(`MenuAccess.TAB_OF`). 손으로 쓰지 않는다.
- A-03 Claude 연동은 dbmgr 와 같은 방식: 화면 안 대화 패널(`claude -p`, erpmgr MCP 도구만) + Claude Code 플러그인(stdio MCP, 표준 라이브러리만).

## 5. 품질 원칙
- Q-01 정책·관문·승인·MCP 는 pytest(가짜 ERP) 로 검증한다. 실제 ERP 종단 간 검증은 사용자 계정으로 한 뒤 test-report 에 기록한다.
- Q-02 `07-implement/docs/test-report.md` 에 실제 실행한 검증만 기록한다.

## 개정 이력
| 버전 | 날짜 | 내용 |
|---|---|---|
| v1.0.0 | 2026-12-13 | 최초: ERP 사용자 로그인·권한 범위 Claude·HTML 결과·Python PC 프로그램 |
