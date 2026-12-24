<p align="center">

[Codex 연동 설정 및 요청 예시 · v1.5.0](docs/CODEX_INBOX.md)
  <img src="public/planner.png" width="88" height="88" alt="Project Planner 로고">
</p>
<h1 align="center">Project Planner</h1>

<p align="center">
  Markdown 계획서를 체크리스트로 바꾸고, 작업이 바뀐 이유까지 기록하세요.
</p>

<p align="center">
  Windows x64 · 한국어 · 오프라인 사용 · 회원가입 불필요
</p>

<p align="center">
  <a href="https://github.com/BigHeadGDev/ProjectPlanner/releases/latest">Windows x64 최신 버전 다운로드 · 설치형 권장</a> ·
  <a href="https://github.com/BigHeadGDev/ProjectPlanner/releases">GitHub Releases</a> ·
  <a href="#빠른-시작">빠른 시작</a> ·
  <a href="docs/USER_GUIDE.md">사용자 가이드</a> ·
  <a href="docs/DEVELOPMENT.md">개발자 문서</a>
</p>

![Project Aurora의 기획부터 출시까지 여섯 카테고리를 한 화면에서 관리하는 다크 모드 로드맵](docs/images/aurora-dark.png)

Project Planner는 여러 프로젝트의 작업과 의사결정을 내 PC에 보관하는 Windows 앱입니다.
작업 상태가 바뀔 때마다 변경 이력이 쌓이고, 다음 작업을 시작할 때 그 기록을 인계 문서로 꺼내 쓸 수 있습니다.

## 주요 기능

| 하고 싶은 일 | 사용 방법 |
| --- | --- |
| 계획 세우기 | 프로젝트별로 카테고리를 만들고 제목을 입력하면 작업 ID가 자동으로 붙습니다. |
| 진행 상황 파악하기 | 검색과 필터로 작업을 좁히고 전체·필수·카테고리별 진행률을 확인합니다. |
| 여러 작업 정리하기 | 드래그로 순서를 바꾸거나 선택한 작업의 상태와 분류를 한 번에 변경합니다. |
| 기존 문서 활용하기 | Markdown 표와 체크리스트를 가져오고 필요한 범위만 다시 내보냅니다. |
| 작업 맥락 남기기 | 자동 저장된 변경 이력에 더해 주요 결정을 관련 작업과 연결합니다. |
| 다음 작업 준비하기 | AI 인계 문서를 만들거나 지정한 로컬 폴더에 최신 상태와 이력을 동기화합니다. |
| 데이터 보호하기 | 자동 백업을 관리하고 복원 전에 대상 프로젝트와 작업 수를 확인합니다. |

## 배포 안내

[최신 릴리스 노트](https://github.com/BigHeadGDev/ProjectPlanner/releases/latest)에서 설치 안내와 배포 파일의 SHA-256을 확인하세요.

| 다운로드 | 사용 방법 |
| --- | --- |
| **Setup EXE · 권장** | 시작 메뉴에 등록하고 다음 버전도 같은 위치에 설치합니다. |
| Portable ZIP | 설치 없이 사용할 때 선택합니다. 폴더 전체를 함께 옮기세요. 사용자 데이터는 설치형과 같은 PC 계정의 데이터 폴더에 남습니다. |
| SHA256SUMS.txt | 내려받은 EXE 또는 ZIP의 SHA-256을 비교하는 파일입니다. |

코드 서명이 없어 Windows에서 경고할 수 있습니다. [파일 확인 방법](docs/USER_GUIDE.md#다운로드한-파일-확인)에 따라 공식 출처와 해시를 확인하세요. 설치형을 제거해도 `%LOCALAPPDATA%\ProjectPlanner`의 사용자 데이터는 보존됩니다.

GitHub의 **Code → Download ZIP**은 소스 코드입니다. 직접 빌드하려면 [개발 환경 설치](docs/DEVELOPMENT.md)를 참고하세요.

## 빠른 시작

Windows 10·11 x64에서 [Microsoft Edge WebView2 Runtime](https://developer.microsoft.com/microsoft-edge/webview2/)과 [Visual C++ v14 재배포 패키지(x64)](https://learn.microsoft.com/cpp/windows/latest-supported-vc-redist/)가 필요합니다.
배포본은 Python이나 Node.js를 따로 설치하지 않아도 됩니다.

1. [최신 Release](https://github.com/BigHeadGDev/ProjectPlanner/releases/latest)의 **Assets**를 확인합니다. v1.4.0부터 **설치형**을 권장합니다. 이전 릴리스에는 ZIP만 있습니다.
2. 설치 파일을 실행하고 설치 폴더를 선택합니다. 기본 위치는 `%LOCALAPPDATA%\Programs\ProjectPlanner`입니다. 포터블 ZIP을 선택했다면 [파일 확인](docs/USER_GUIDE.md#다운로드한-파일-확인) 후 **모두 압축 풀기**를 사용합니다.
3. 시작 메뉴에서 **Project Planner**를 엽니다. 포터블은 `_internal` 옆의 **ProjectPlanner.exe**를 실행합니다.
4. **새 프로젝트**로 시작하거나 **Markdown 가져오기**에서 기존 계획서를 선택합니다.
5. **카테고리 추가**에서 이름과 영문 코드를 정한 뒤 **작업 추가**에 제목을 입력하고 Enter를 누릅니다.
6. 체크박스를 누르면 미시작 → 진행 중 → 완료 → 미시작 순으로 바뀝니다.

창 닫기(×)는 기본적으로 트레이로 숨깁니다. 사이드바 하단 **설정 → 창 닫기**에서 완전 종료로 바꿀 수 있습니다. 완전히 닫으려면 트레이의 PP 아이콘을 우클릭하고 **종료**를 선택하세요.

### 화면과 시작 설정

사이드바 하단 **설정**에서 시작 화면, 창 위치 기억, 시스템 테마, 글자 크기와 목록 표시 방식을 선택하세요. 작업 목록의 **간략 보기 전환**으로도 행 간격을 줄일 수 있습니다. Windows 시작 시 자동 실행은 설치형에서만 지원하며 기본으로 꺼져 있습니다. [환경설정 안내](docs/USER_GUIDE.md#환경설정)

## 기존 버전에서 업데이트하기

1. **지금 전체 백업**으로 사본을 만들고 트레이에서 **종료**합니다.
2. 설치형은 제거 없이 새 설치 파일을 실행합니다. 포터블에서 전환할 때는 기존 실행 폴더와 다른 빈 경로를 사용하세요. 포터블을 유지하려면 새 ZIP을 별도 폴더에 풉니다. 같은 Windows 계정에서 기존 데이터 폴더를 그대로 사용하므로 초기화나 다시 가져오기가 필요 없습니다.
3. **업데이트만으로 기존 작업 ID는 변경되지 않습니다.** 정리가 필요하면 일반 작업 목록에서 **ID 정리**를 열고 변경 전후 값을 확인하세요. 제외할 작업의 체크를 풀고 **백업 후 적용**을 승인하면 안전 백업 후 선택한 ID만 변경됩니다.

v1.4.0에서는 상단 버전 버튼으로 [업데이트 확인](docs/USER_GUIDE.md#업데이트-확인)을 열 수 있습니다. 자동 확인은 기본으로 꺼져 있습니다.

v1.3.0부터 새 작업은 `A01`처럼 발급되며 카테고리를 이동하면 목적지의 다음 번호를 받습니다. [작업 관리 안내](docs/USER_GUIDE.md#작업-관리)에서 직접 수정과 예외 항목을 확인하세요.

## Markdown으로 시작하기

[첫 탐험 예제](examples/quick-start.md)를 UTF-8 Markdown 파일로 저장해 가져와 보세요.
미리보기에서 카테고리 두 개와 작업 다섯 개를 확인한 뒤 **승인 적용**을 누릅니다.

```md
# 첫 탐험

## [MAP] 섬 지도
- [x] MAP-01 출발 지점 표시
- [ ] MAP-02 등대까지 이어지는 길 그리기
- [ ] MAP-03 숨겨진 샛길 추가

## [UI] 탐험 화면
- [x] UI-01 나침반 아이콘 배치
- [ ] UI-02 목적지까지 남은 거리 표시
```

![첫 탐험 예제를 가져온 뒤 섬 지도와 탐험 화면에 작업 다섯 개가 배치된 모습](docs/images/quick-start.png)

같은 프로젝트에 다시 가져오면 변경 전후를 비교할 수 있습니다.
원문에서 빠진 작업은 자동 삭제되지 않습니다. [충돌 해결 방법](docs/USER_GUIDE.md#markdown-가져오기)

표 형식을 사용하려면 [Project Aurora 로드맵](examples/project-aurora.md)을 먼저 가져오세요.
이어서 **결정·인계 → 기록 Markdown**에서 [프로젝트 기록 예제](examples/records-example.md)를 열면 관련 작업과 결정이 연결됩니다.

## AI와 작업 이어가기

새 대화에서 지금까지의 작업을 다시 설명해야 할 때 **결정·인계 → AI 인계**를 엽니다.
필요한 작업과 결정을 고르고 미리보기를 확인한 뒤 직접 복사하거나 저장하세요.

- **HANDOFF.md**는 요청할 때 만드는 인계 문서입니다. 기록된 사실과 다음 작업 추천을 구분합니다.
- **CURRENT_STATE.md**는 진행 중인 작업과 다음 후보를 요약합니다.
- **ROADMAP.md**는 카테고리 순서대로 작업과 상세 정보를 담습니다.
- **DECISIONS.md**는 결정 내용과 관련 작업을 정리합니다.
- **tasks.json**은 도구가 읽기 쉬운 구조로 작업 데이터를 담습니다.

인계 문서 외의 파일은 [로컬 폴더 동기화](docs/AI_WORKFLOW.md)를 설정해 생성합니다.
문서는 PC에서 생성되며 외부 AI API나 키가 필요 없습니다. 앱이 AI 서비스에 내용을 전송하지 않습니다.

![Project Aurora의 진행 상황과 작업 원칙을 정리한 AI 인계 문서 미리보기](docs/images/handoff.png)

## 테마

사이드바 아래 해·달 버튼으로 전환합니다. 아래는 상단의 다크 모드와 같은 프로젝트입니다.

![같은 카테고리, 수동 순서와 진행률을 유지한 Project Aurora 라이트 모드](docs/images/aurora-light.png)

## 데이터와 개인정보

기본 저장 위치는 `%LOCALAPPDATA%\ProjectPlanner`입니다. **백업·이전**에서 자동 백업과 복원을 관리합니다.
프로젝트 폴더나 장기 기록 폴더 연결은 선택 사항입니다.

메모와 과거 변경값이 동기화 파일에 포함될 수 있습니다. 백업 ZIP과 프로젝트 이전 JSON에는 원본 문서도 들어갑니다.
공유 전에 내용을 확인하고 [백업과 복원 안내](docs/USER_GUIDE.md#전체-백업과-복원)를 읽어 주세요.

## 개발 배경

개인 게임을 개발하면서 Markdown 계획서가 실제 진행 상황을 뒤늦게 따라가는 일이 잦았습니다.
AI 작업방을 옮길 때마다 어떤 결정을 왜 내렸는지도 다시 설명해야 했습니다.
그래서 평소에 체크리스트를 관리하면서 남긴 기록을 사람과 AI가 함께 활용할 수 있도록 만들었습니다.

## 기술과 문서

화면은 React·TypeScript·Vite, 로컬 서버는 Python·FastAPI, 저장소는 SQLite를 사용합니다.
Windows 창은 pywebview와 WebView2로 표시하고 PyInstaller로 패키징합니다.

[사용자 가이드](docs/USER_GUIDE.md) · [AI 활용](docs/AI_WORKFLOW.md) · [기록 형식](docs/PROJECT_RECORDS_FORMAT.md) · [개발과 빌드](docs/DEVELOPMENT.md) · [변경 기록](CHANGELOG.md)

Project Planner 코드는 [MIT 라이선스](LICENSE)로 배포합니다. 외부 구성요소와 PP 이미지의 적용 범위는 [제3자 고지](THIRD_PARTY_NOTICES.md)를 참고하세요.
