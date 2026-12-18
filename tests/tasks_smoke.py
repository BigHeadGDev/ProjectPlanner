"""Step 2 regression test, with a disposable schema v1 database and Edge."""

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
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    env = dict(
        os.environ, PLANNER_HOME=tmp, PLANNER_PORT=str(port), PLANNER_NO_BROWSER="1"
    )
    url = f"http://127.0.0.1:{port}"
    browser = pw.chromium.launch(channel="msedge")
    page = browser.new_page(viewport={"width": 1510, "height": 960})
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
        expect(page.locator("h1")).to_have_text("포트폴리오 개편")
        with closing(sqlite3.connect(file)) as db:
            assert db.execute("PRAGMA user_version").fetchone()[0] == 3
            assert db.execute(
                "SELECT id,name FROM projects ORDER BY rowid"
            ).fetchall() == [(a, "포트폴리오 개편"), (b, "독서 기록")]
            assert db.execute("SELECT project_id FROM selection").fetchone()[0] == a

        titles = [
            "첫 화면 레이아웃 설계",
            "대표 작업 이미지 선정",
            "소개 문구 다듬기",
            "모바일 화면 확인",
        ]
        click("카테고리 추가")
        field("카테고리 이름").fill("디자인")
        field("영문 코드").fill("UI")
        click("만들기")
        page.get_by_title("작업 추가").click()
        for title in titles:
            box = field("UI 작업 추가")
            box.fill(title)
            box.press("Enter")
            expect(row(title)).to_be_visible()
        row(titles[-1]).click()
        page.get_by_text("추가 설정",exact=True).click()
        field("작업 성격").select_option("선택")
        row(titles[1]).click()
        field("상태").select_option("검토 중")
        row(titles[0]).click()
        expect(field("작업 ID")).to_have_value("UI-01")
        page.get_by_text("추가 설정",exact=True).click()
        field("설명").fill(
            "첫 화면에서 대표 작업과 소개를 한눈에 볼 수 있도록 구성한다."
        )
        field("완료 기준").fill("데스크톱과 모바일 시안을 모두 확인한다.")
        for key, value in zip(
            ["태그", "마일스톤"], ["화면, 웹", "첫 공개"]
        ):
            field(key).fill(value)
        field("중요도").select_option("높음")
        field("상태").select_option("진행 중")
        saved()
        first = get()[0]
        assert first["started_at"] and first["code"] == "UI-01"
        field("메모").press_sequentially("draft")
        field("메모").fill("이미지 비율은 시안 검토 후 확정")
        row(titles[2]).click()
        expect(field("메모")).to_have_value("")
        assert get()[0]["memo"] == "이미지 비율은 시안 검토 후 확정"
        row(titles[0]).click()
        capture("detail")
        key = first["id"]
        page.route("**/tasks/" + key, lambda route: route.abort(), times=1)
        field("메모").fill("시안 검토 후 이미지 비율 확정")
        page.get_by_title("상세 닫기").click()
        expect(page.get_by_role("status")).to_have_text("저장 실패")
        expect(field("메모")).to_have_value("시안 검토 후 이미지 비율 확정")
        click("재시도")
        saved()

        def drop_response(route):
            assert route.fetch().ok
            route.abort()

        page.route("**/tasks/" + key, drop_response, times=1)
        page.get_by_text("추가 설정",exact=True).click()
        field("마일스톤").fill("시안 공개")
        expect(page.get_by_role("status")).to_have_text("저장 실패")
        field("태그").fill("화면, 디자인")
        page.get_by_title("상세 닫기").click()
        expect(page.locator(".panel")).to_have_count(0)
        row(titles[0]).click()
        page.get_by_text("추가 설정",exact=True).click()
        expect(field("마일스톤")).to_have_value("시안 공개")
        expect(field("태그")).to_have_value("화면, 디자인")
        for status in ["완료", "진행 중", "완료"]:
            field("상태").select_option(status)
            saved()
            task = get()[0]
            assert task["started_at"] == first["started_at"]
            assert bool(task["completed_at"]) == (status == "완료")
        click("변경 이력")
        expect(page.locator(".timeline>div").first).to_contain_text("상태 변경")
        capture("history")
        events = path + "/" + key + "/events"
        history = get(events)
        assert sum("milestone" in e["changes"] for e in history) == 2
        completions = [
            e["changes"]["completed_at"][1]
            for e in reversed(history)
            if "completed_at" in e["changes"]
        ]
        assert (
            completions[0] < completions[2] == task["completed_at"]
            and completions[1] is None
        )
        assert sum("memo" in e["changes"] for e in history) == 2
        page.get_by_title("작업 보관").click()
        expect(row(titles[0])).to_have_count(0)
        click("작업 보관함 1")
        row(titles[0]).click()
        click("변경 이력")
        expect(page.locator(".timeline>div").first).to_contain_text("보관")
        click("보관 해제")
        click("작업 목록 4")
        row(titles[0]).click()
        page.get_by_title("휴지통 이동").click()
        click("휴지통 1")
        row(titles[0]).click()
        click("복원")
        click("작업 목록 4")
        expect(row(titles[0])).to_be_visible()
        capture("tasks")
        final = get()
        assert final[0]["completed_at"] == task["completed_at"]
        assert final[0]["memo"] == "시안 검토 후 이미지 비율 확정"
        log = get(events)
        assert log[4:] == history and [e["action"] for e in log[:4]] == [
            "복원",
            "휴지통 이동",
            "보관 해제",
            "보관",
        ]
        assert [e["sequence"] for e in reversed(log)] == list(range(1, len(log) + 1))
        other = path.replace(a, b)
        assert get(other) == []
        assert page.request.get(url + events.replace(a, b)).status == 404
        assert (
            page.request.put(
                url + other + "/" + key,
                headers={"Origin": url},
                data={
                    "revision": final[0]["revision"],
                    "event": str(uuid4()),
                    "action": "trash",
                },
            ).status
            == 404
        )
    with server():
        assert get() == final and get(events) == log
    browser.close()
    print("PASS")
