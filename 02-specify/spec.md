# erpmgr — 명세 (spec)

> 최종 갱신: 2026-12-13 (구현 기준 v1.0.0)

## 1. 목적
SigmaERP(erp.ptec.kr, 소스 `C:\projects\claude\hcm`) 사용자가 PC 프로그램에 자기 계정으로 로그인하고,
**로컬 Claude** 에게 자연어로 요청해 **자기 권한 안에서** ERP 데이터를 조회·저장하며, 결과를 **HTML 로 보기 좋게** 본다.

## 2. 기능
| ID | 기능 | 내용 |
|---|---|---|
| FR-01 | ERP 서버 목록 | 이름·주소·운영 여부. 기본 `SigmaERP 운영 https://erp.ptec.kr`. 추가·수정·삭제 |
| FR-02 | 로그인 | 아이디·비밀번호 → ERP `/api/auth/login`(CSRF 쿠키·헤더). 2단계 인증 코드(`/api/auth/mfa/verify`). 마지막 로그인 ID 기억 |
| FR-03 | 권한 패널(좌) | 사용자·회사, 보유 권한 선택(전환 `PUT /api/session/responsibility`), 허용 법인, 읽기 전용 여부, 활성 권한의 메뉴 트리(메뉴별 조회/저장 API 수), 본인 업무 |
| FR-04 | Claude 대화(우) | 이 PC 의 Claude Code 로 대화. 도구 호출 과정·결과 미니 표 표시, 메뉴 클릭 시 입력창에 메뉴 문맥 넣기 |
| FR-05 | 결과(가운데) | Claude 의 `erp_show_html` 결과를 즉시 표시. 이전 결과 목록, 브라우저로 열기, HTML 저장. 조회 결과 JSON → '결과 영역에 표로 보기' |
| FR-06 | 저장 승인 | Claude 쓰기 요청 시 승인 카드(메서드·경로·메뉴·변경 사유·본문) → 승인/거부, 5분 지나면 취소 |
| FR-07 | Claude 저장 모드 | 꺼짐 / 확인 후(기본) / 자동 |
| FR-08 | 호출 이력 | 화면·Claude 의 모든 ERP 호출(차단 포함): 시각·주체·권한·메서드·경로·상태·시간·메모 |
| FR-09 | 플러그인 | 상태 확인·설치(`claude plugin marketplace add` → `install erpmgr@erpmgr-local`)·모델 지정 |
| FR-10 | 세션 유지 | 4분마다 me 갱신(ERP 세션 60분), 만료 시 로그인 화면 |

## 3. Claude 도구(MCP `erpmgr`)
| 도구 | 하는 일 |
|---|---|
| `erp_whoami` | 사용자·활성 권한·보유 권한·허용 법인·저장 모드·쓸 수 있는 메뉴(조회/저장 API 수)·공통 화면 목록 |
| `erp_find_apis` | 현재 권한으로 부를 수 있는 API 검색(검색어·메뉴·메서드) |
| `erp_describe_api` | API 인자·본문 필드·허용 여부 |
| `erp_get` | 조회(GET) |
| `erp_save` | 등록·수정·삭제(POST/PUT/DELETE/PATCH) — 저장 모드·승인 적용, reason 표시 |
| `erp_show_html` | HTML 결과를 화면에 표시·파일 저장(기본 스타일 제공, 외부 리소스 차단) |

## 4. 권한 정책
§헌법 S-01~S-03, `07-implement/erpmgr/erp/catalog.py` 머리말.
- 메뉴 검사 API: 엔드포인트의 메뉴(탭 상속 포함) 중 하나가 활성 권한 메뉴에 있어야 함
- 공통 화면 `/api/screens/{code}/…`: 경로의 code 가 활성 권한 메뉴에 있어야 함, 조회 전용 화면은 쓰기 불가
- 메뉴 검사가 없는 API: 본인 업무(결재함·내 근태·신청·조직도) — ERP 가 로그인 본인으로 범위를 정함
- 카탈로그에 없는 경로, `/api/v1`, 보안 API: 거부

## 5. 범위 밖 / 보류
- 파일 업로드·다운로드(multipart·엑셀) API — Claude 도구에서 제외
- Open API(인증키) MCP(`hcm/09-mcp`) 직접 연동 — 사용자 권한 모델과 달라 쓰지 않음(참고만)
