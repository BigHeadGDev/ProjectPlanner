"""Step 3 import, with a disposable schema v3 database and Edge."""

import os
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
from contextlib import closing, contextmanager
from pathlib import Path
from uuid import uuid4
from urllib.request import urlopen

from playwright.sync_api import sync_playwright, expect


@contextmanager
def server():
    with subprocess.Popen(
        [sys.executable, "planner.py"], env=env, stdin=subprocess.PIPE
    ) as proc:
        try:
            for _ in range(100):
                assert proc.poll() is None
                try:
                    with urlopen(url + "/health", timeout=1):
                        break
                except OSError:
                    time.sleep(0.1)
            else:
                raise TimeoutError
            yield
        finally:
            proc.communicate(b"\n", timeout=10)


def seed(file):
    with closing(sqlite3.connect(file)) as db, db:
        db.executescript("""
        CREATE TABLE projects(id TEXT PRIMARY KEY, name TEXT NOT NULL, created_at TEXT NOT NULL,
          updated_at TEXT NOT NULL, archived_at TEXT);
        CREATE TABLE selection(slot INTEGER PRIMARY KEY CHECK(slot=1),project_id TEXT REFERENCES projects(id));
        PRAGMA user_version=1;
        """)
        stamp = "2026-01-01T00:00:00+00:00"
        db.executemany(
            "INSERT INTO projects VALUES(?,?,?,?,NULL)",
            [(a, "포트폴리오 개편", stamp, stamp), (b, "독서 기록", stamp, stamp)],
        )
        db.execute("INSERT INTO selection VALUES(1,?)", (a,))


with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
    a, b = str(uuid4()), str(uuid4())
    file = Path(tmp) / "planner.sqlite3"
    seed(file)
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from tasks import migrate_tasks
    from categories import migrate_categories

    legacy = str(uuid4())
    with closing(sqlite3.connect(file)) as db, db:
        migrate_tasks(db)
        for pid, key, code, title, state in [
            (a, legacy, "PT-01", "서비스 핵심 사용자 정의", "검토 중"),
            (b, str(uuid4()), "PT-99", "기존 작업", "보류"),
        ]:
            db.execute(
                """INSERT INTO tasks(project_id,id,code,title,status,category,position,created_at,updated_at)
                VALUES(?,?,?,?,?,'기획',1,?,?)""",
                (
                    pid,
                    key,
                    code,
                    title,
                    state,
                    stamp := "2026-01-01T00:00:00+00:00",
                    stamp,
                ),
            )
            db.execute(
                "INSERT INTO task_events VALUES(?,?,?,1,?,?,'로컬 사용자','생성','{}',NULL,NULL)",
                (str(uuid4()), pid, key, stamp, stamp),
            )
        migrate_categories(db)
        db.execute("UPDATE categories SET next_number=45 WHERE project_id=?", (a,))
        db.execute("UPDATE selection SET project_id=NULL")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    env = dict(
        os.environ, PLANNER_HOME=tmp, PLANNER_PORT=str(port), PLANNER_NO_BROWSER="1"
    )
    browser = pw.chromium.launch(channel="msedge")
    page = browser.new_page(viewport={"width": 1500, "height": 1040})
    page.set_default_timeout(6000)
    errors = []
    page.on("pageerror", lambda e: errors.append(e))

    def sql(statement, args=()):
        with closing(sqlite3.connect(file)) as db, db:
            return db.execute(statement, args).fetchall()

    def snapshot():
        return [
            sql("SELECT * FROM " + table)
            for table in (
                "projects",
                "selection",
                "tasks",
                "task_events",
                "categories",
                "imports",
                "import_items",
            )
        ]

    def click(name):
        page.get_by_role("button", name=name, exact=True).click()

    def capture(name):
        page.mouse.move(1, 1)
        page.screenshot(path=f"screenshots/{name}.png")

    def post(path, data):
        return page.request.post(
            url + "/api/" + path, headers={"Origin": url}, data=data
        )

    source = """# 여행 기록 앱
일반 소개 문장입니다. <script>throw new Error('unsafe')</script>
## [A] 기획
| ID | 작업 | 상태 | 완료 기준 |
|---|---|---|---|
| A01 | 핵심 사용자 정의 | 완료 | 대상 선정 |
| A-02 | 화면 흐름 정리 | 진행 | 시안 승인 |
| UX_007 | 지도 시안 제작 | 가정 완료 | 지도 표시 |
| legacy.v1 | 용어 검토 | 후보 | 용어집 |
## [A] 기획 보완
- [ ] 여행 일정 설계
  - [x] 날짜 선택 방식 검토
  - [ ] A-09 시간대 처리
## [UX] 화면 구성
### UX-08 시작 화면 제작
설명: 첫 방문 화면
메모: 모바일 기준
- [ ] 시작 버튼 배치
- [ ] 안내 문구 작성
## [BE] 데이터 관리
| 작업 ID | 제목 | 상태 | 작업 성격 |
|---|---|---|---|
| BE-01 | 여행 정보 저장 | 확인 | 필수 |
| BE-02 | 일정 목록 읽기 | 진행 중 | 선택 |
## 참고 자료
| ID | 제목 | 상태 |
|---|---|---|
| REF-01 | 문서 | 완료 |
## 개발 환경
| 항목 | 값 |
|---|---|
| 언어 | 예시 |
"""
    with server():
        assert sql("PRAGMA user_version") == [(4,)]
        assert sql("SELECT code FROM tasks WHERE id=?", (legacy,)) == [("PT-01",)]
        assert sql("SELECT next_number FROM categories WHERE project_id=?", (a,)) == [
            (45,)
        ]
        initial = snapshot()
        page.goto(url)
        click("Markdown 가져오기")

        def upload(text):
            page.locator(".importer input[type=file]").set_input_files(
                {
                    "name": "여행 기록 앱.md",
                    "mimeType": "text/markdown",
                    "buffer": text.encode(),
                }
            )

        upload(source)
        expect(page.get_by_text("12개 승인 적용")).to_be_enabled()
        capture("import-preview")
        click("원문 보기")
        expect(page.locator("pre")).to_contain_text("<script>")
        assert page.locator("pre script").count() == 0
        click("원문 닫기")
        assert snapshot() == initial
        click("취소")
        assert snapshot() == initial
        click("Markdown 가져오기")
        page.locator(".importer").evaluate(
            """(el,text)=>{const dt=new DataTransfer();dt.items.add(new File([text],'여행 기록 앱.md'));el.dispatchEvent(new DragEvent('drop',{dataTransfer:dt,bubbles:true,cancelable:true}))}""",
            source,
        )
        click("12개 승인 적용")
        expect(page.locator(".taskrow")).to_have_count(12)
        capture("import-roadmap")
        pid = sql("SELECT project_id FROM selection")[0][0]
        path = "projects/" + pid + "/tasks"

        def tasks():
            return page.request.get(url + "/api/" + path).json()

        first = tasks()
        assert [t["code"] for t in first] == [
            "A01",
            "A-02",
            "UX_007",
            "legacy.v1",
            "A-10",
            "A-11",
            "A-09",
            "UX-08",
            "UX-09",
            "UX-10",
            "BE-01",
            "BE-02",
        ]
        assert [t["status"] for t in first[:4]] == [
            "완료",
            "진행 중",
            "확인 필요",
            "예정",
        ]
        assert (
            first[3]["kind"] == "후보"
            and first[-1]["kind"] == "선택"
            and first[-2]["status"] == "확인 필요"
        )
        assert first[0]["completed_at"] is None and first[0]["imported_at"]
        assert (
            first[5]["parent_id"] == first[4]["id"]
            and first[8]["parent_id"] == first[7]["id"]
        )
        assert (
            first[7]["memo"] == "모바일 기준"
            and first[7]["description"] == "첫 방문 화면"
        )
        assert sql(
            "SELECT code FROM categories WHERE project_id=? ORDER BY position", (pid,)
        ) == [("A",), ("UX",), ("BE",)]
        assert sql("SELECT source FROM imports") == [(source,)]
        assert sql(
            "SELECT distinct actor FROM task_events WHERE project_id=?", (pid,)
        ) == [("가져오기",)]

        def prepare(text, **kwargs):
            data = dict(
                filename="changed.md",
                source=text,
                project=pid,
                session=str(uuid4()),
                **kwargs,
            )
            preview = post("imports/preview", data)
            assert preview.ok, preview.text()
            result = preview.json()
            return dict(**data, token=result["token"]), result["rows"]

        def events():
            return sql("SELECT * FROM task_events WHERE project_id=?", (pid,))

        original_events = events()
        doc, rows = prepare(source)
        assert all(r["type"] == "변경 없음" for r in rows), [
            (r["type"], r["diff"]) for r in rows
        ]
        assert (
            post("imports/apply", doc).ok
            and tasks() == first
            and events() == original_events
        )
        changed = source.replace("시작 화면 제작", "시작 화면 수정").replace(
            "메모: 모바일 기준", ""
        )
        doc, rows = prepare(changed)
        assert sum(r["type"] == "변경" for r in rows) == 1
        assert post("imports/apply", doc).ok
        assert (
            tasks()[7]["title"] == "시작 화면 수정"
            and tasks()[7]["memo"] == "모바일 기준"
        )
        assert len(events()) == len(original_events) + 1
        ambiguous = changed.replace("A01", "A_001").replace("진행 |", "검수 요청 |")
        click("Markdown 가져오기")
        upload(ambiguous)
        click("충돌만 보기")
        page.locator(".importline button").first.click()
        expect(page.locator(".warning")).to_be_visible()
        capture("import-conflict")
        page.get_by_label("처리 방법").select_option(first[0]["id"])
        expect(page.locator(".importline button")).to_have_count(1)
        page.locator(".importline button").first.click()
        page.locator(".choices label").filter(has_text="상태").locator(
            "select"
        ).select_option("확인 필요")
        expect(page.get_by_text("12개 승인 적용")).to_be_enabled()
        click("취소")
        before = snapshot()
        doc, rows = prepare(ambiguous)
        assert rows[0]["type"] == rows[1]["type"] == "충돌"
        assert not post("imports/apply", doc).ok and before == snapshot()
        doc, rows = prepare(
            ambiguous,
            choices={"0": {"link": first[0]["id"]}, "1": {"status": "확인 필요"}},
        )
        assert rows[0]["type"] == "변경 없음" and rows[1]["type"] == "변경"
        next_task = post(
            path,
            {
                "id": str(uuid4()),
                "category_id": first[0]["category_id"],
                "title": "새 작업",
            },
        ).json()
        assert next_task["code"] == "A-12"
        before = snapshot()
        assert post("imports/apply", doc).status == 409 and before == snapshot()
        doc, rows = prepare("## [A] 기획\n- [ ] A99 추가 작업\n- [ ] 중단 지점")
        sql(
            "CREATE TRIGGER stop_test BEFORE INSERT ON tasks WHEN NEW.title='중단 지점' BEGIN SELECT RAISE(ABORT,'test'); END"
        )
        assert not post("imports/apply", doc).ok
        assert before == snapshot()
        # Renaming a file must not reapply an old source over newer local edits.
        sql("UPDATE tasks SET title='로컬 편집' WHERE id=?", (first[2]["id"],))
        _, reviewed = prepare(changed, choices={"2": {"skip": False}})
        assert reviewed[2]["type"] == "충돌"
        sql("UPDATE tasks SET title=? WHERE id=?", (first[2]["title"], first[2]["id"]))
        custom = "## [A] 메모\n| Key | Subject | Phase | Class |\n|---|---|---|---|\n| A_098 | 문서 검토 | unknown | 미정 |\n| | 발표 준비 | 예정 | 선택 |"
        columns = {"0": ["code", "title", "status", "kind"]}
        doc, rows = prepare(custom, columns=columns)
        assert rows[0]["type"] == "충돌"
        doc, rows = prepare(
            custom,
            columns=columns,
            choices={"0": {"group": "UX", "status": "확인 필요", "kind": "후보"}},
        )
        assert rows[1]["code"] == "A-99" and rows[0]["group"] == "UX"
        assert post("imports/apply", doc).ok
        _, rows = prepare(custom)
        assert len(rows) == 2 and all(r["type"] == "변경 없음" for r in rows)
        sql("UPDATE tasks SET archived_at=updated_at WHERE id=?", (first[0]["id"],))
        sql("UPDATE tasks SET deleted_at=updated_at WHERE id=?", (first[1]["id"],))
        before = snapshot()
        doc, rows = prepare(changed)
        assert rows[0]["type"] == rows[1]["type"] == "충돌"
        assert not post("imports/apply", doc).ok and snapshot() == before
        assert not errors, errors
    browser.close()
    print("PASS")
