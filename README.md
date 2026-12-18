# Project Planner

Windows에서 여러 프로젝트의 작업과 변경 이력을 관리하는 한국어 오프라인 웹 앱입니다. 시작하면 마지막으로 선택한 프로젝트가 열립니다.

## 작업 관리

프로젝트를 열고 **카테고리 추가**에서 이름과 영문 코드를 입력합니다. 카테고리의 **작업 추가**를 누르고 제목을 입력한 뒤 Enter로 연속 등록합니다. 작업 ID는 코드별로 자동 발급되며 이후 카테고리를 바꾸더라도 유지됩니다.

체크박스는 미시작 → 진행 중 → 완료 순으로 순환합니다. 다른 상태는 행 오른쪽의 **…** 메뉴에서 고릅니다. 카테고리나 작업에 마우스를 올리면 위아래 이동 버튼이 나타납니다. 제목을 누르면 상세 정보와 변경 이력을 볼 수 있습니다. 카테고리 이동과 완료 기준은 **추가 설정**에 있습니다.

선택 항목은 즉시, 텍스트는 입력을 멈추고 550ms 후 자동 저장합니다. 저장 실패 시 입력을 유지하므로 재시도하세요. 탭이나 실행 창을 닫기 전에는 **저장 완료**를 확인하세요. 다른 탭에서 같은 작업을 수정해 충돌하면 입력을 복사한 뒤 새로고침하세요.

작업 보관함과 휴지통에서는 상세 내용과 이력을 읽을 수 있습니다. 휴지통에서 복원하면 원래 목록이나 작업 보관함으로 돌아갑니다.

## 처음 설치

Node.js 24와 npm, Python 3.15 및 uv를 준비하고 저장소 루트의 PowerShell에서 실행합니다. 패키지 다운로드에는 인터넷이 필요합니다.

```powershell
uv venv --python 3.15
uv pip install -r requirements.txt
npm ci
npm run build
```

## 실행과 종료

- **Start.cmd**를 더블클릭합니다. 기본 브라우저가 열리지 않으면 실행 창의 http://127.0.0.1:47821 주소를 엽니다. 실행 중 다시 더블클릭하면 기존 서버를 사용합니다.
- 프로젝트 이름을 누르면 작업 화면을 엽니다. 목록의 연필은 이름 변경, 상자 아이콘은 보관입니다. 보관함에서 복원할 수 있습니다.
- 서버를 종료하려면 처음 열린 실행 창에서 **Enter**를 누릅니다. 탭만 닫으면 계속 실행됩니다.
- 포트 충돌 시 PowerShell에서 `$env:PLANNER_PORT = '47822'` 설정 후 `.\Start.cmd`를 실행합니다. 기존 프로세스는 건드리지 않습니다.

## 저장과 개발

SQLite 파일은 `%LOCALAPPDATA%\ProjectPlanner\planner.sqlite3`입니다. 테스트할 때는 실행 전에 환경 변수 `PLANNER_HOME`에 별도 디렉터리를 지정합니다. Git과 별도 기록 저장소는 필요하지 않습니다.

React·TypeScript·Lucide 화면을 Vite로 빌드하면 Python FastAPI·Uvicorn이 dist와 API를 함께 제공합니다. 화면 수정 후 다시 빌드하고 서버 변경 후 재시작하세요.

Edge가 설치된 환경에서 선택적으로 `uv pip install playwright` 후 `.\.venv\Scripts\python.exe tests\roadmap_smoke.py`로 임시 DB를 사용하는 로드맵 검증을 실행합니다. 작업 관리 검증은 tests/tasks_smoke.py, 프로젝트 관리 검증은 tests/smoke.py에 있습니다. 캡처는 screenshots 폴더에 남습니다.

[개발 명세](docs/PROJECT_SPEC.md) · [진행 상황과 설계](docs/DEVELOPMENT_PLAN.md)
