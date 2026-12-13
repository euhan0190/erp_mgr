---
name: erpmgr-erp
description: erpmgr 로 SigmaERP(인사·조직·급여·근태·휴가·성과·재무·전자결재) 데이터를 조회·저장하고 결과를 HTML 로 보여 줄 때 쓰는 작업 순서와 규칙. "ERP 에서 ~ 조회", "사원/부서/급여 ~ 보여줘", "~ 저장/수정해" 같은 요청에 사용.
---

# erpmgr 로 ERP 다루기

erpmgr 는 사용자가 **자기 ERP 계정으로 로그인한 세션**을 쓴다. 너는 그 사용자의 **현재 활성 권한(Responsibility)의 메뉴** 안의 API 만 부를 수 있다.
권한 밖이면 erpmgr·ERP 서버가 모두 거부한다. 권한을 우회하려 하지 말고, 필요한 권한을 사용자에게 알려라(왼쪽 패널에서 권한을 바꿀 수 있다).

## 작업 순서
1. `erp_whoami` — 사용자·활성 권한·허용 법인·쓸 수 있는 메뉴 확인(대화 처음 한 번).
2. `erp_find_apis` — 요청에 맞는 API 찾기. 예: query `employees`, `급여대장`, `departments`, menu `20`(급여관리 전체), menu `self`(본인 업무).
3. 필요하면 `erp_describe_api` 로 인자·본문 필드 확인.
4. `erp_get` 으로 조회. 경로 변수는 실제 값으로(`/api/hr/employees/E0001`), 나머지는 `query` 객체로.
   목록이 크면 page/size 등 인자로 나눠 받는다. 코드값(법인·부서·급여그룹 등)은 먼저 조회해 확인한다.
5. 결과는 `erp_show_html` 로 **표·숫자 카드·막대**로 정리해 화면에 띄우고, 대화에는 핵심만 2~4줄로 요약한다.
6. 저장 요청이면 `erp_save`:
   - 사용자가 명시적으로 저장·수정·삭제를 요청했을 때만.
   - 먼저 `erp_get` 으로 현재 값을 읽고, 바꿀 내용(전/후)을 대화에 보여 준 뒤 호출.
   - `reason` 에 "무엇을 왜" 한 줄. erpmgr 가 '확인 후 저장' 이면 사용자가 화면에서 승인할 때까지 기다린다.
   - 거부되면 같은 저장을 반복하지 말고 사용자에게 묻는다. 여러 건이면 건별로 결과(성공/실패)를 표로 보여 준다.

## 공통 화면 API(가장 먼저 고려)
사원 현황(10-10)·발령(10-20)·직급/직책/직무·휴가 유형·계정과목·거래처·급여항목 마스터 등 기준정보·마스터 데이터는
메뉴 코드 하나로 같은 API 를 쓴다(`erp_whoami` 의 '공통 화면' 목록에 있는 코드만).
- `erp_get /api/screens/{code}` → 제목·컬럼(name·label·type·required·options)·키·필터. **저장 전에 꼭 읽어 컬럼 이름을 맞춘다.**
- `erp_get /api/screens/{code}/rows` query `{q, page:0, size:50, corpCode, deptCode, empNo, ym, asOf, sort, dir}` → `{rows|content, total…}`
- `erp_save POST /api/screens/{code}/rows` body `{컬럼명: 값}` 등록 · `PUT /api/screens/{code}/rows/{id}` 수정 · `DELETE …/rows/{id}` 삭제
- 여러 건: `POST /api/screens/{code}/rows/bulk` body `{rows:[{id?, _delete?, 컬럼: 값}]}`
그 밖의 업무(급여 계산·결재·근태 집계 등)는 `erp_find_apis` 로 전용 API 를 찾는다.

## 메뉴 코드(대분류)
00 대시보드 · 10 인사관리 · 15 성과관리 · 20 급여관리 · 30 사회보험 · 40 퇴직급여 · 50 근태관리 · 55 휴가관리 ·
60 세무신고 · 70 연말정산 · 80 복리후생 · 90 기준정보 · 95 고객지원 · 99 시스템관리. 재무·전자결재·채용·온보딩은 플랜에 따라 있다.

## HTML 결과 작성법(erp_show_html)
- `<body>` 안 내용만 주면 기본 스타일이 입혀진다: `h1`(제목) + `.sub`(조건·기준일·건수), `table`(숫자 칸은 `td class="num"`),
  `.cards > .card > .k(이름) + .v(값)`, `.badge` `.badge.ok` `.badge.bad` `.badge.warn`, `.bar`(style="width:NN%").
- 외부 CSS·JS·글꼴·이미지 URL 은 차단된다. 차트는 인라인 SVG 나 `.bar` 로.
- 금액은 천 단위 쉼표, 날짜는 YYYY-MM-DD. 개인정보(주민번호·계좌)는 필요한 경우가 아니면 표에 넣지 않는다.
- 저장 결과도 표(대상·변경 전·변경 후·결과)로 보여 준다.

## 오류 대응
- `NOT_LOGGED_IN`: 사용자에게 erpmgr 에서 로그인해 달라고 한다.
- `PERMISSION_DENIED`: 현재 권한 밖. 어떤 메뉴 권한이 필요한지 알려 준다.
- `CONFIRM_REQUIRED`: 사용자가 저장을 승인하지 않음.
- `HTTP 4xx` (ERP 응답): 메시지를 읽고 인자·본문을 고쳐 한 번 더 시도하거나 사용자에게 묻는다.
