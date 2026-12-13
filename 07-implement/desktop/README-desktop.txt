erpmgr — SigmaERP 관리 프로그램 (Claude 연동)

실행: erpmgr.exe  (Windows 10/11, WebView2 기본 내장. 파이썬 설치 불필요)
1. ERP 웹과 같은 아이디·비밀번호로 로그인합니다(2단계 인증 지원). 비밀번호는 저장하지 않습니다.
2. 왼쪽: 내 권한(Responsibility)과 그 권한으로 쓸 수 있는 메뉴. 권한을 바꾸면 Claude 도 그 권한으로만 동작합니다.
3. 오른쪽 Claude 패널에 요청하면 ERP 데이터를 조회·저장하고, 결과를 가운데에 HTML(표·카드·차트)로 보여 줍니다.
   - 이 PC 에 Claude Code 가 설치·로그인되어 있어야 합니다.
4. 저장: 왼쪽 아래 'Claude 저장' — 꺼짐(조회만) / 확인 후(승인 카드, 기본) / 자동.
5. Claude Code 터미널·Claude Desktop 에서도 쓰려면 상단 '플러그인' → 플러그인 설치.

데이터: %APPDATA%\erpmgr (서버 목록·설정·호출 이력·결과 HTML). ERP 비밀번호·세션은 저장하지 않습니다.
