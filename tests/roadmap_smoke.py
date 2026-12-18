"""Step 2.5 roadmap, with a disposable schema v2 database and Edge."""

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
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    env = dict(
        os.environ, PLANNER_HOME=tmp, PLANNER_PORT=str(port), PLANNER_NO_BROWSER="1"
    )
    url = f"http://127.0.0.1:{port}"
    browser = pw.chromium.launch(channel="msedge")
    page = browser.new_page(viewport={"width": 1560, "height": 1080})
    page.set_default_timeout(5000)
    page.on("pageerror", lambda error: print(error))
    path = "/api/projects/" + a + "/tasks"

    def get(route=path):
        return page.request.get(url + route).json()

    def click(name):
        page.get_by_role("button", name=name, exact=True).click()

    def field(label):
        return page.get_by_label(label, exact=True)

    def row(title):
        return page.locator(".tasklink").filter(has_text=title)

    def saved():
        expect(page.get_by_role("status")).to_have_text("저장 완료")

    def capture(name):
        page.mouse.move(1, 1)
        page.screenshot(path=f"screenshots/{name}.png")

    with server():
        page.goto(url)

        expect(row("서비스 핵심")).to_be_visible()
        assert get()[0]["id"] == legacy and get()[0]["code"] == "PT-01"
        assert (
            get()[0]["status"] == "검토 중"
            and get(path + "/" + legacy + "/events")[0]["action"] == "생성"
        )
        with closing(sqlite3.connect(file)) as db:
            assert db.execute("PRAGMA user_version").fetchone()[0] == 4
        other = path.replace(a, b)

        def post(route, data):
            return page.request.post(url + route, headers={"Origin": url}, data=data)

        def create(route, cid, title):
            response = post(
                route, {"id": str(uuid4()), "category_id": cid, "title": title}
            )
            assert response.ok, response.text()
            return response.json()

        assert (
            create(other, get(other + "/categories")[0]["id"], "다음 작업")["code"]
            == "PT-100"
        )
        assert post(path + "/categories", {"name": "중복", "code": "pt"}).status == 409
        groups = page.locator(".group")
        for name, code in [
            ("화면 디자인", "ui"),
            ("프론트엔드", "fe"),
            ("출시 준비", "qa"),
        ]:
            click("카테고리 추가")
            field("카테고리 이름").fill(name)
            field("영문 코드").fill(code)
            click("만들기")
            expect(groups.last).to_contain_text(code.upper())
        cats = get(path + "/categories")
        assert [g["code"] for g in cats] == ["PT", "UI", "FE", "QA"]
        groups.first.get_by_title("작업 추가").click()

        def enter(value):
            box = field("PT 작업 추가")
            box.fill(value)
            box.press("Enter")
            expect(box).to_have_value("")

        enter("임시 항목")
        row("임시 항목").click()
        page.get_by_title("휴지통 이동").click()
        expect(row("임시 항목")).to_have_count(0)
        enter("주요 기능 우선순위 정리")
        enter("사용자 흐름 설계")
        expect(row("사용자 흐름")).to_contain_text("PT-04")
        for g, titles in zip(
            cats,
            [
                ["메뉴 구조 확정", "첫 공개 범위 검토"],
                [
                    "컬러 팔레트와 타이포그래피",
                    "공통 버튼과 입력 폼",
                    "홈 화면 시안 제작",
                    "상세 페이지 레이아웃",
                    "모바일 탐색 메뉴",
                ],
                [
                    "개발 환경 구성",
                    "공통 레이아웃 구현",
                    "프로젝트 카드 컴포넌트",
                    "이미지 지연 로딩",
                    "키보드 탐색 지원",
                ],
                [
                    "브라우저 호환성 점검",
                    "모바일 해상도 확인",
                    "접근성 검사",
                    "배포 환경 설정",
                    "최종 릴리스 노트 작성",
                ],
            ],
        ):
            for title in titles:
                create(path, g["id"], title)
        page.reload()
        expect(page.locator(".taskrow")).to_have_count(20)
        assert {t["code"] for t in get()} >= {"PT-03", "UI-01", "FE-01", "QA-01"}
        click("전체 접기")
        expect(page.locator(".taskrow:visible")).to_have_count(0)
        click("전체 펼치기")
        groups.first.locator(".disclose").click()
        expect(page.locator(".taskrow:visible")).to_have_count(15)
        groups.first.locator(".disclose").click()
        groups.first.locator(".ghead").hover()
        groups.first.locator(".ghead").get_by_title("아래로 이동").click()
        expect(groups.first).to_contain_text("UI-01")
        groups.first.locator(".ghead").get_by_title("아래로 이동").click()
        expect(groups.first).to_contain_text("PT-01")
        groups.first.locator(".taskrow").nth(2).get_by_title("위로 이동").click()
        expect(groups.first.locator(".tasklink").nth(1)).to_contain_text("PT-04")

        def cycle(code, initial, final):
            page.get_by_role("checkbox", name=code + " " + initial, exact=True).click()
            expect(
                page.get_by_role("checkbox", name=code + " " + final, exact=True)
            ).to_be_visible()

        for start, end in [
            ("미시작", "진행 중"),
            ("진행 중", "완료"),
            ("완료", "미시작"),
        ]:
            cycle("UI-01", start, end)
        assert not page.locator(".panel").count()
        key = next(t["id"] for t in get() if t["code"] == "UI-01")
        assert [
            e["changes"]["status"][1]
            for e in reversed(get(path + "/" + key + "/events"))
        ] == ["예정", "진행 중", "완료", "예정"]
        for code in ["PT-03", "PT-04", "UI-01", "FE-01", "UI-02", "FE-02", "QA-01"]:
            cycle(code, "미시작", "진행 중")
            if code not in ["UI-02", "FE-02", "QA-01"]:
                cycle(code, "진행 중", "완료")
        field("PT-01 상태 선택").select_option("완료")
        expect(page.get_by_role("checkbox", name="PT-01 완료")).to_be_visible()
        click("완료 숨기기")
        expect(page.locator(".taskrow")).to_have_count(15)
        click("완료 숨기기")
        row("공통 버튼").click()
        field("설명").fill(
            "기본 버튼과 입력 필드의 크기, 여백, 포커스 상태를 정리합니다."
        )
        field("메모").fill("모바일 터치 영역과 키보드 접근성을 함께 확인합니다.")
        saved()
        page.reload()
        expect(page.locator(".taskrow")).to_have_count(20)
        expect(groups.first.locator(".tasklink").nth(1)).to_contain_text("PT-04")
        capture("roadmap")
        row("공통 버튼").click()
        expect(field("설명")).to_have_value(
            "기본 버튼과 입력 필드의 크기, 여백, 포커스 상태를 정리합니다."
        )
        expect(field("메모")).to_have_value(
            "모바일 터치 영역과 키보드 접근성을 함께 확인합니다."
        )
        capture("roadmap-detail")
    browser.close()
    print("PASS")
