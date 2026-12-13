# 07. Implement — erpmgr

> 최종 갱신: 2026-12-13 (구현 기준 v1.0.0)

## 실행
- 배포본: 저장소의 `release/erpmgr-desktop-1.0.0.zip` → 압축 해제 → `erpmgr\erpmgr.exe`
- 직접 빌드하면 `desktop\dist\erpmgr\erpmgr.exe` 와 zip 이 생긴다(이 폴더는 git 제외)
- 개발: `python -m venv .venv && .venv\Scripts\pip install -r requirements-dev.txt` → `.venv\Scripts\python -m erpmgr`
- 빌드: `powershell -ExecutionPolicy Bypass -File desktop\build.ps1` (카탈로그 재생성 → 테스트 → exe → 플러그인 exe → selftest → zip)
- 테스트: `.venv\Scripts\python -m pytest -q tests`

## 사용
| 화면 | 방법 |
|---|---|
| 로그인 | ERP 서버 선택(⚙ 로 추가) → ERP 아이디·비밀번호 → (2단계 인증 코드) |
| 왼쪽 권한 | 권한(Responsibility) 선택 = Claude 의 범위. 메뉴 옆 숫자 = 조회 API / 저장 API 수. 메뉴 클릭 → 입력창에 메뉴 문맥 |
| 오른쪽 Claude | 요청 입력(Enter). 도구 호출 단계가 접힌 카드로 보이고, 조회 결과는 미니 표 + '결과 영역에 표로 보기' |
| 가운데 결과 | Claude 가 만든 HTML 이 지금 창 아래에 계속 쌓임. '＋ 새 창' 으로 빈 창에서 다시 시작, 선택 상자로 이전 창·이전 결과. 결과마다 ↗ 열기·⤓ 저장·✕. '호출 이력' 탭 |
| 테마 | 상단 '테마': 라이트 / 다크 / 시스템 설정 (저장됨) |
| Claude 저장 | 왼쪽 아래: 꺼짐 / 확인 후(승인 카드) / 자동 |
| 플러그인 | 상단 '플러그인' → 설치. 모델은 목록에서 선택(기본·Opus·Sonnet·Haiku·Fable). 이후 Claude Code 터미널에서도 `erpmgr` 도구 사용(erpmgr 실행·로그인 상태 필요) |

## ERP 가 바뀌면
`python tools\gen_catalog.py [hcm 백엔드 java 루트]` → `erpmgr\catalog\catalog.json` 갱신(빌드 스크립트가 자동으로 함).
