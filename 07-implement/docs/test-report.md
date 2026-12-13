# erpmgr 검증 기록

> 실제로 실행한 검증만 적는다(헌법 Q-02).

## 2026-12-13 v1.0.0
| 항목 | 방법 | 결과 |
|---|---|---|
| 카탈로그 생성 | `tools/gen_catalog.py` (hcm 소스) | 엔드포인트 589, 메뉴 검사 413, 공통 화면 91, 탭 상속 10 |
| 정책·관문·승인·보고서·MCP | `pytest -q tests` (가짜 ERP: httpx MockTransport) | 17 passed |
| └ 로그인 | 비밀번호 오류 메시지 전달, CSRF 헤더(X-XSRF-TOKEN) 부착, 2단계 인증, 로그아웃 | 통과 |
| └ 권한 | 메뉴 밖 API·공통 화면 거부(ERP 호출 안 함, 이력 '차단'), 탭 상속(10-20→10-10), 조회 전용 화면 쓰기 거부, 권한 전환(VIEWER) 시 범위 축소·쓰기 거부, 보안 API·`/api/v1` 거부 | 통과 |
| └ Claude 저장 | 꺼짐→403(CLAUDE_WRITE_OFF), 확인 후→승인 카드 승인 시 실행/거부 시 409, 자동→실행 | 통과 |
| └ MCP 종단 간 | `erpmgr_mcp.py` → 실제 uvicorn erpmgr → 가짜 ERP: whoami·find·get·권한 거부 안내·save·show_html | 통과 |
| 실제 ERP 로그인 경로 | `https://erp.ptec.kr` 에 없는 계정으로 로그인 시도 | CSRF 쿠키 발급·"아이디 또는 비밀번호가 올바르지 않습니다" 전달 확인 |
| 화면 | 헤드리스 Chrome 캡처(로그인·메인·HTML 보고서) | 정상 표시 |
| Claude 대화 패널(실제 Claude Code 2.1.346) | 데모 서버(가짜 ERP 로그인)에서 "권한 확인 후 사원 현황 조회해 HTML 표로" | erp_whoami → GET /api/screens/10-10 → rows → erp_show_html, 결과 영역 표시(6.9초) |
| 데스크톱 빌드 | `desktop\build.ps1` | exe·erpmgr-mcp.exe·selftest OK·zip 생성 |
| 플러그인 exe | stdio initialize·tools/list·erpmgr 미실행 시 안내 | 통과 |

### 아직 하지 않은 것
- **실제 ERP 계정으로 로그인한 종단 간 조회·저장**(계정 필요) — 첫 로그인 후 확인 필요
- Claude Code 플러그인 설치(`claude plugin install`) 실제 실행
