# 개발과 Windows 패키징

[사용자 가이드](USER_GUIDE.md) · [제품 명세](PROJECT_SPEC.md) · [설계와 단계별 검증](DEVELOPMENT_PLAN.md) · [기록 형식](PROJECT_RECORDS_FORMAT.md)

## 개발 환경 설치

Node.js 24와 npm, Python 3.15 및 uv를 준비하고 저장소 루트의 PowerShell에서 실행합니다. 패키지 다운로드에는 인터넷이 필요합니다.

```powershell
uv venv --python 3.15
uv pip install -r requirements.txt
npm ci
npm run build
```

## 테스트 데이터 격리

개발 서버와 EXE의 기본 데이터 위치가 같습니다. 개발·검증 전 새 PowerShell 창에서 다음을 먼저 실행하세요. 실제 데이터나 외부 동기화 폴더를 연결하지 마세요.

```powershell
$env:PLANNER_HOME = Join-Path $env:TEMP ("planner-" + [guid]::NewGuid())
$env:PLANNER_PORT = '47822'
```

환경 변수를 설정한 **같은 PowerShell 창**에서 아래 명령 중 하나를 실행하세요. 탐색기에서 파일을 더블클릭하면 이 설정이 전달되지 않아 실제 사용자 데이터를 열 수 있습니다.

```powershell
.\Start.cmd
```

패키징된 Current를 검증할 때는 개발 서버 대신 다음 명령을 실행하세요.

```powershell
.\release\Current\ProjectPlanner\ProjectPlanner.exe
```

후보 배포본을 검증할 때도 같은 창에서 실행하세요. 아래 명령의 후보 폴더 이름은 빌드 결과에 맞게 바꾸세요.

```powershell
& ".\release\Candidate-버전-식별자\ProjectPlanner\ProjectPlanner.exe"
```

## 개발·진단용 실행과 종료

- `.\Start.cmd` 실행 후 브라우저가 열리지 않으면 실행 창에 나온 주소를 엽니다. 위 설정에서는 `http://127.0.0.1:47822`입니다. 같은 포트와 데이터 폴더로 실행 중인 개발 서버가 있으면 해당 서버를 사용합니다.
- 서버를 종료하려면 처음 열린 실행 창에서 **Enter**를 누릅니다. 탭만 닫으면 계속 실행됩니다.
- 포트 충돌 시 PowerShell에서 `$env:PLANNER_PORT = '47823'` 설정 후 `.\Start.cmd`를 실행합니다. 기존 프로세스는 건드리지 않습니다.

포트 미지정 시 기본값은 47821입니다. 화면 수정 후 `npm run build`, 서버 수정 후 종료·재시작이 필요합니다.

## Windows 배포본 만들기

[Inno Setup 6](https://jrsoftware.org/inno-setup/downloads) 컴파일러(검증 버전 6.7.4)가 필요합니다. PowerShell에서 `$env:ISCC`에 `ISCC.exe`의 전체 경로를 지정하거나 PATH에서 찾을 수 있게 준비합니다.

저장소 루트에서 Node.js 24, npm, uv를 준비하고 PowerShell로 `.\package.ps1`을 실행합니다. 의존성이 이미 준비된 환경에서는 -UseInstalled를 사용할 수 있습니다. 매번 release 아래 독립적인 Candidate 폴더에 빌드합니다. 기존 Current는 승격 전에 트레이에서 종료하세요. 임시 환경에서 검증한 후 출력된 후보 이름으로 `.\package.ps1 -Promote -Candidate <후보명>`을 실행합니다.

바로가기와 작업표시줄은 처음 한 번 `release\Current\ProjectPlanner\ProjectPlanner.exe`에 연결하세요. 이전 Current는 release\Archive 아래에 남습니다. 버전은 상단과 트레이 정보에서 확인합니다. 구버전으로 돌아갈 때는 현재 DB를 그대로 열지 말고 별도 PLANNER_HOME에서 호환되는 백업을 확인하세요.

스크립트가 별도 `.desktop` 환경에 Python 3.12.16과 requirements-desktop.txt 의존성을 준비하고 React 화면을 빌드한 뒤 PyInstaller로 묶습니다. 첫 빌드에는 인터넷이 필요합니다. npm이 없으면 이미 설치한 node_modules를 사용합니다.

후보 실행은 [테스트 데이터 격리](#테스트-데이터-격리) 절차를 따릅니다. 테스트한 후보를 완전히 종료한 후에만 승격하세요. `-UseInstalled`는 의존성 준비를 건너뛰며 화면 빌드와 패키징은 수행합니다.

## 설치형과 포터블 배포 절차

- `package_release.py`가 dist 참조, 배포 목록, ZIP과 고지를 검사하고 설치용 `owned.sha256`을 생성합니다. 같은 onedir 폴더를 `installer.iss`로 묶습니다. 공개 첨부 대상은 후보 루트의 `ProjectPlanner-Setup-v1.5.2.exe`와 `ProjectPlanner-Portable-v1.5.2.zip` 및 자동 생성한 `SHA256SUMS.txt`입니다. 배포 전과 실제 다운로드 후에 각 파일의 SHA-256을 대조하세요.
- AppId `BigHeadGDev.ProjectPlanner`와 실행 중 표시용 뮤텍스 `ProjectPlanner.Desktop.Running`을 유지하세요. 설치 시험은 기존 설치 등록이 없는 테스트 계정에서 진행하세요. PLANNER_HOME은 설치 등록과 시작 메뉴를 격리하지 않습니다.
- 새 설치, 이전 경로 자동 갱신, 실행 중 차단, 복구와 제거 후 데이터 보존을 확인합니다. 설치본의 출처 표시와 설치된 DLL의 표시를 따로 검사하세요. 포터블과 설치형의 동일 홈 중복 실행도 확인합니다.
- `python tests/updates_test.py`로 GitHub 응답과 실패를 모의합니다. 테스트 Release를 게시하지 마세요. 창 닫기 검증 시 PLANNER_EXIT_ON_CLOSE 환경 변수를 해제하세요. 값이 1이면 사용자 설정보다 완전 종료가 우선합니다. 검수 후 별도 승격·게시 승인을 받습니다.

## 종료 및 요청함 검증

- Windows에서 `python tests/session_smoke.py <후보 ProjectPlanner.exe 경로>`로 테스트 프로세스 창에만 세션 요청, 취소, 확정 메시지를 전달합니다. 실제 OS 종료를 수행하지 않습니다. 임시 홈에만 DB 쓰기 실패를 주입합니다.
- `python tests/exchange_smoke.py`는 격리된 요청함에 정상·비정상 요청을 함께 넣어 격리 원본과 중복·승인 이력을 검사합니다.

## Windows 다운로드 검증

직접 빌드한 폴더와 Python ZIP 해제만으로는 인터넷 출처 표시를 재현할 수 없습니다. 새 임시 경로에서 Edge 다운로드와 탐색기 압축 해제도 확인하세요. ZIP과 `_internal/pythonnet/runtime/Python.Runtime.dll`에 대해 `Get-Content -LiteralPath $file -Stream Zone.Identifier`로 ZoneId만 확인합니다. 스트림에 포함될 수 있는 개인 경로나 다운로드 URL은 공유하지 마세요.

격리된 사본에서 표시가 없는 정상 실행과 인터넷 출처 표시로 CLR 로딩이 거부되는 경우를 비교하세요. 오류 안내 후 테스트 DB가 생성되지 않아야 합니다. 실제 설치본의 보안 표시와 시스템 정책은 변경하지 않습니다.

## 구조와 호환성

- React와 TypeScript를 Vite로 빌드합니다. FastAPI와 Uvicorn이 루프백에서 화면과 API를 제공합니다. pywebview는 WebView2 창을 열고 종료 전 저장 상태를 확인합니다.
- SQLite가 기준입니다. 작업 UUID, 표시 ID, 카테고리와 표시 순서는 독립적입니다. revision을 검사하고 변경과 이력을 한 트랜잭션으로 저장합니다.
- 파일 출력은 DB 저장 후 처리합니다. 파일별 해시로 외부 변경을 감지하고 임시 파일을 교체합니다. 여러 파일이 한 번에 교체되지는 않습니다.
- 앱 버전은 `planner.py`의 VERSION을 사용합니다. v1.5.2의 DB는 v8, 프로젝트 이전 JSON은 v2, 백업 ZIP과 기록 Markdown은 각각 v1입니다. 스키마 이전 전 안전 백업이 필요합니다.
- PyInstaller는 프로세스 PATH를 Windows 기본 경로로 제한하고 `windows.spec`에서 Python과 가상환경 밖의 바이너리를 거부합니다. Windows UCRT와 VC++는 제외합니다. pywebview는 세 아키텍처의 WebView2 로더 경로를 모두 조회합니다.
- `package_release.py`가 버전과 `distribution.json`의 SHA-256 목록을 검사하고 후보 폴더에 ZIP을 생성합니다. 의존성이 바뀌면 원문과 THIRD_PARTY_NOTICES.md를 먼저 검토하세요. 격리 빌드 후 `inventory(후보의 ProjectPlanner 경로)` 첫 반환값과 목록을 비교해 확인한 항목만 갱신합니다. 자동 검사는 라이선스 검토를 대신하지 않습니다.
- 검증한 후보의 ZIP에는 ProjectPlanner 폴더와 LICENSE, THIRD_PARTY_NOTICES.md, licenses 원문이 함께 들어갑니다. 개인 설정·DB·테스트 자료를 제외하고 별도 홈에서 압축 해제와 실행을 확인합니다. 배포 전 의존성 라이선스 고지와 코드 서명 상태를 확인하세요.
