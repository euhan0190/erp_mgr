# erpmgr — SDD(Spec-Driven Development) 작업 구조

> 최종 갱신: 2026-12-13 (구현 기준 v1.0.0)

제품: **erpmgr** — SigmaERP(erp.ptec.kr) 사용자가 자기 계정으로 로그인해, 로컬 Claude 로 **자기 권한 안에서** ERP 데이터를 조회·저장하고 결과를 HTML 로 보는 Python PC 프로그램.
참고: `../dbmgr`(구조·데스크톱·Claude 연동), `C:\projects\claude\hcm`(ERP 소스).

| 순서 | 폴더 | 단계 | 산출물 |
|---|---|---|---|
| 1 | `01-constitution/` | 원칙 | `001 요구사항.txt`, `constitution.md` |
| 2 | `02-specify/` | 명세 | `spec.md` |
| 4 | `04-plan/` | 설계 | `plan.md` |
| 7 | `07-implement/` | 구현 | `erpmgr/`, `claude-plugin/`, `tools/`, `tests/`, `desktop/`, `docs/test-report.md` |

## 실행
`07-implement/README.md` 참고. 배포본: `07-implement\desktop\dist\erpmgr\erpmgr.exe`
