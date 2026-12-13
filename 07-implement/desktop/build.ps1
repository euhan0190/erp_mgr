# erpmgr 데스크톱 빌드 — 07-implement 에서:  powershell -ExecutionPolicy Bypass -File desktop\build.ps1
# 결과: desktop\dist\erpmgr\erpmgr.exe (폴더째 배포, claude-plugin 포함) + desktop\dist\erpmgr-desktop-<버전>.zip
param(
  [string]$Python = "",            # 비우면 07-implement\.venv 를 만들어 쓴다
  [string]$HcmSource = "C:\projects\claude\hcm\07-implement\backend\src\main\java",   # 있으면 카탈로그를 새로 만든다
  [string]$DistDir = "dist"
)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$Desk = Join-Path $Root "desktop"
Set-Location $Root
if (-not $Python) {
  $Python = Join-Path $Root ".venv\Scripts\python.exe"
  if (-not (Test-Path $Python)) { python -m venv (Join-Path $Root ".venv"); if ($LASTEXITCODE) { throw "venv failed" } }
}
$Version = (& $Python -c "import erpmgr; print(erpmgr.__version__)").Trim()
Write-Host "erpmgr $Version desktop build"

# 1) 의존성
& $Python -m pip install -q -r requirements-dev.txt
if ($LASTEXITCODE) { throw "pip install failed" }

# 2) API·메뉴 권한 카탈로그(ERP 소스가 있으면 최신으로)
if (Test-Path $HcmSource) {
  & $Python tools\gen_catalog.py $HcmSource
  if ($LASTEXITCODE) { throw "gen_catalog failed" }
} else { Write-Host "ERP source not found - using existing erpmgr\catalog\catalog.json" }

# 3) 테스트
& $Python -m pytest -q tests
if ($LASTEXITCODE) { throw "tests failed" }

# 4) PyInstaller
$Running = Get-Process erpmgr -ErrorAction SilentlyContinue | Where-Object { $_.Path -like (Join-Path $Desk "$DistDir\*") }
if ($Running) { throw "$DistDir\erpmgr\erpmgr.exe 가 실행 중입니다. 닫거나 -DistDir 로 다른 폴더에 빌드하세요." }
& $Python -m PyInstaller --noconfirm --clean --distpath (Join-Path $Desk $DistDir) --workpath (Join-Path $Desk "build") (Join-Path $Desk "erpmgr.spec")
if ($LASTEXITCODE) { throw "PyInstaller failed" }
$Out = Join-Path $Desk "$DistDir\erpmgr"
Copy-Item (Join-Path $Desk "README-desktop.txt") (Join-Path $Out "README.txt")

# 5) Claude 플러그인: MCP 서버 exe(표준 라이브러리만) + 플러그인 폴더
$Plug = Join-Path $Out "claude-plugin"
if (Test-Path $Plug) { Remove-Item -Recurse -Force $Plug }
Copy-Item -Recurse (Join-Path $Root "claude-plugin") $Plug
& $Python -m PyInstaller --noconfirm --clean --onefile --console --name erpmgr-mcp `
  --distpath (Join-Path $Plug "erpmgr\bin") --workpath (Join-Path $Desk "build\mcp") --specpath (Join-Path $Desk "build\mcp") `
  (Join-Path $Root "claude-plugin\erpmgr\server\erpmgr_mcp.py")
if ($LASTEXITCODE) { throw "PyInstaller(erpmgr-mcp) failed" }

# 6) 스스로 점검
$env:ERPMGR_DATA_DIR = Join-Path $Desk "cache\selftest"
$p = Start-Process -FilePath (Join-Path $Out "erpmgr.exe") -ArgumentList "--selftest" -Wait -PassThru -NoNewWindow
Remove-Item Env:\ERPMGR_DATA_DIR
if ($p.ExitCode -ne 0) { throw "selftest failed (exit $($p.ExitCode))" }
Write-Host "selftest OK"

# 7) zip
$Zip = Join-Path $Desk "$DistDir\erpmgr-desktop-$Version.zip"
if (Test-Path $Zip) { Remove-Item $Zip }
Compress-Archive -Path $Out -DestinationPath $Zip
Write-Host "zip: $Zip"
