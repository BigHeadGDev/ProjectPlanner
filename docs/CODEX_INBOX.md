# Codex 작업 요청 · v1

## 사용자 설정

프로젝트의 **동기화 → 프로젝트 폴더**에서 프로젝트 루트를 선택하고 자동 동기화를 켠다. 작업 목록의 **Codex → 연동 켜기**를 선택한다. 연결 설정을 다시 저장하면 연동을 다시 켜야 한다. 프로젝트별 기본값은 꺼짐이다. 폴더 쓰기 권한이 있는 사람은 자동 처리 요청을 보낼 수 있다. 신뢰하는 로컬 폴더에서만 켠다.

**Codex**에서 새로고침과 대기 요청 승인·거절, 실패·충돌 재처리를 할 수 있다. 재처리는 화면에 표시된 현재 버전을 기준으로 다시 시도한다. 완료·중요도·신규 등록은 다시 승인해야 한다. 알림이나 작업명을 누르면 상세로 이동한다. 검증은 메모와 변경 이력에서 확인한다. 동일 작업을 편집 중 충돌하면 편집 내용을 복사한 뒤 최신본을 열고 필요한 부분만 다시 입력한다.

## 공통 작업방 지침

1. 프로젝트 루트의 `.planner/CURRENT_STATE.md`와 `.planner/tasks.json`을 읽는다. 표시 코드 대신 project.id, tasks[].id, revision, categories[].id를 사용한다. 생성 문서, DB, ProjectRecords는 직접 수정하지 않는다.
2. 연동이 켜진 프로젝트에서 사용자 요청에 해당하는 변경 하나당 새 UUID를 만든다. 아래 예시의 ID는 모두 교체한다. actor와 room은 기록용이며 권한이 아니다. 개인 정보·인증 정보는 싣지 않는다.
3. `.planner/exchange/inbox/<request_id>.tmp`에 UTF-8 JSON 한 개를 완전히 쓰고 닫은 뒤 같은 디렉터리에서 소문자 하이픈 UUID 이름의 `<request_id>.json`으로 원자적 변경한다. 덮어쓰지 않는다. 최대 64 KiB. 작업방끼리 같은 파일을 편집하지 않는다.
4. `exchange/results/<request_id>.json`의 state와 reason을 확인한다. applied만 반영 완료다. pending은 승인 대기, rejected는 거절이다. 앱이 꺼져 있으면 다음 실행까지 기다린다. 응답 유실 시 같은 요청을 같은 ID로 재전송한다. 다른 내용에 ID를 재사용하지 않는다.
5. conflict나 failed는 자동 덮어쓰기 금지. 최신 작업과 사용자 의도를 대조하고 기존 요청을 재처리하거나 거절 후 새 UUID로 제출한다. 다음 수정은 tasks.json에 새 revision이 나타난 뒤 보낸다. 자동 동기화가 꺼졌으면 먼저 지금 동기화를 실행한다.
6. processed에는 접수 원본이 들어간다. 파일명·형식·프로젝트 불일치, ID 재사용 등은 conflicts에 원본과 오류가 남는다. 이 경우 DB 결과가 새로 생기지 않는다. 수정한 요청은 새 UUID로 제출한다. exchange는 로컬 전용으로 두며 저장소 공유 대상에서 제외하는 것을 권장한다.

[전체 요청 예시](../examples/inbox.json)

```json
{
  "schema_version": 1,
  "project_id": "11111111-1111-4111-8111-111111111111",
  "request_id": "22222222-2222-4222-8222-222222222222",
  "task_id": "33333333-3333-4333-8333-333333333333",
  "expected_revision": 4,
  "actor": "Codex",
  "room": "UI-01",
  "action": "add_verification",
  "summary": "목록 표시 확인",
  "verification": [
    "1280×720 통과",
    "키보드 이동 통과"
  ]
}
```

공통 필드는 schema_version, project_id, request_id, task_id, actor, room, action이다. 신규 작업을 제외하면 expected_revision이 필요하다. 해당 작업에 필요한 필드만 보낸다.

|action|추가 필드|처리|
|---|---|---|
|create_task|새 task_id, category_id, title|승인 후 후보 등록, 표시 ID 자동 발급|
|update_status|status = 진행 중 또는 검토 중|자동. 완료·취소·보류에서 재개할 때 승인|
|update_status|status = 완료|승인|
|update_priority|priority = 긴급·높음·보통·낮음 중 하나|승인|
|append_note|summary|메모 끝에 추가|
|add_verification|summary 또는 verification 문자열 배열|검증 표시와 함께 메모 끝에 추가|

삭제, 초기화, 임의 필드 교체, 파일 요청에 의한 승인은 지원하지 않는다. 전체 복원·프로젝트 이전 시 연결과 요청함 처리 상태는 이관되지 않는다. 기존 작업 이력과 외부 결과를 먼저 대조하고 재연결한다.
