# 개발 지침

- 먼저 docs/PROJECT_SPEC.md와 docs/DEVELOPMENT_PLAN.md, Git 상태를 확인한다. 요청한 단계만 구현하고 인계 전에 진행 상태를 갱신한다.
- 범용 오프라인 도구로 유지한다. 사용자 경로, 프로젝트명, 표시 ID 규칙을 코드에 고정하지 않는다. 루프백만 사용한다.
- UI를 확장할 때 기본 로드맵의 단순성과 정보 밀도를 유지한다. 자주 쓰는 체크·제목 입력은 목록에서 처리하고 상세 속성은 패널이나 접힌 설정에 둔다.
- 명세 변경은 docs/PROJECT_SPEC.md에 반영하고 버전별 사본을 만들지 않는다. 개발 계획에서 구현 완료와 향후 후보를 구분한다.
- 관련 기술 노트가 제공되면 해당 주제만 선별 참조한다. 비공개 자료를 복사하거나 빌드와 실행에 요구하지 않는다. KnowledgeBase에 기록할 때는 재사용 가치가 있는 기술 지식만 선별한다.
- SQLite와 UUID를 기준으로 삼고 스키마 변경에는 버전 이전 절차를 둔다. 테스트는 별도 임시 데이터 폴더와 가상 데이터로 진행한다.
- 개인 기록, DB, 로그, 설정, 백업, 비밀 값과 원본 자료는 공개 대상에서 제외한다. 상위 저장소와 작업 대상의 Git 루트를 확인한다. 별도 비공개 저장소 ProjectRecords의 Stage·Commit·Publish·Push를 자동화하지 않는다.
- 수정 범위에 맞춰 검증하고 관련 파일만 명시해 스테이지한다. 커밋 시 Conventional Commit 접두사와 한국어 제목을 쓴다. 별도 요청 없이 게시하거나 푸시하지 않는다.

## 개발과 검증

- React·TypeScript·Lucide 화면은 Vite로 빌드한다. FastAPI·Uvicorn이 dist와 API를 제공한다. 화면 변경 후에는 다시 빌드하고 서버 변경 후에는 재시작한다.
- 직접 테스트할 때는 실행 전에 `PLANNER_HOME`을 별도 임시 폴더로 지정한다. 기존 DB를 초기화하지 않는다. 스키마 이전 시 UUID·이력·연결과 발급 번호를 보존한다.
- Edge 환경에서 필요하면 `uv pip install playwright` 후 변경 범위에 맞는 스크립트만 실행한다. 예를 들어 `.\.venv\Scripts\python.exe tests\roadmap_smoke.py`는 임시 DB로 로드맵을 확인한다. 프로젝트 관리는 tests/smoke.py, 작업 관리는 tests/tasks_smoke.py에서 다룬다. screenshots 폴더의 캡처는 커밋하지 않는다.
