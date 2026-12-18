# Project Planner

Windows에서 여러 프로젝트를 관리하는 한국어 오프라인 웹 앱입니다. 현재 프로젝트 생성·검색·이름 변경·보관·복원과 마지막 프로젝트 열기를 지원합니다. 작업 화면은 아직 비어 있습니다.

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

Edge가 설치된 환경에서 선택적으로 `uv pip install playwright` 후 `.\.venv\Scripts\python.exe tests\smoke.py`로 임시 DB를 사용하는 통합 검증을 실행합니다. 캡처는 screenshots 폴더에 남습니다.

[개발 명세](docs/PROJECT_SPEC.md) · [진행 상황과 설계](docs/DEVELOPMENT_PLAN.md)
