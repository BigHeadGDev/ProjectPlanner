"""Step 4 disposable roadmap test."""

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


def seed(tmp):
    os.environ["PLANNER_HOME"] = tmp
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    import planner

    planner.migrate()
    pid = str(uuid4())
    stamp = planner.now()
    with planner.database() as db:
        db.execute(
            "INSERT INTO projects VALUES(?,?,?,?,NULL)",
            (pid, "모바일 서비스 출시", stamp, stamp),
        )
        db.execute("UPDATE selection SET project_id=?", (pid,))
        for i, (code, name) in enumerate(
            zip(
                ["UX", "API", "APP", "QA", "OPS"],
                ["사용자 경험", "서버 연동", "앱 개발", "품질 검증", "배포 준비"],
            )
        ):
            cid = str(uuid4())
            db.execute(
                "INSERT INTO categories VALUES(?,?,?,?,?,15)",
                (cid, pid, name, code, i + 1),
            )
            parent = str(uuid4())
            for j, feature in enumerate(
                [
                    "회원 가입",
                    "이메일 인증",
                    "로그인",
                    "홈 화면",
                    "프로필",
                    "검색",
                    "알림",
                    "즐겨찾기",
                    "설정",
                    "다크 모드",
                    "오프라인",
                    "접근성",
                    "도움말",
                    "개인 정보",
                ]
            ):
                key = parent if not j else str(uuid4())
                status = (
                    "취소"
                    if (i, j) == (0, 13)
                    else "완료"
                    if 1 <= j <= 4
                    else "진행 중"
                    if j < 7
                    else "보류"
                    if j == 9
                    else "예정"
                )
                db.execute(
                    """INSERT INTO tasks(id,project_id,code,title,status,kind,category_id,parent_id,position,created_at,updated_at,archived_at,deleted_at,tags,memo)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (
                        key,
                        pid,
                        f"{code}-{j + 1:02}",
                        feature
                        + " "
                        + [
                            "화면 설계",
                            "응답 규격 정의",
                            "기능 구현",
                            "시나리오 검증",
                            "배포 점검",
                        ][i],
                        status,
                        "선택" if j == 12 else "필수",
                        cid,
                        parent if j == 1 else None,
                        i * 14 + j + 1,
                        stamp,
                        stamp,
                        stamp if (i, j) == (4, 4) else None,
                        stamp if (i, j) == (4, 13) else None,
                        "출시,Mobile",
                        "Beta" if j in (5, 6) else "",
                    ),
                )
                db.execute(
                    "INSERT INTO task_events VALUES(?,?,?,1,?,?,'로컬 사용자','생성','{}',NULL,NULL)",
                    (str(uuid4()), pid, key, stamp, stamp),
                )
    return pid


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        pid = seed(tmp)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        env = dict(
            os.environ, PLANNER_HOME=tmp, PLANNER_PORT=str(port), PLANNER_NO_BROWSER="1"
        )
        url = f"http://127.0.0.1:{port}"
        api = url + "/api/projects/" + pid + "/tasks"
        browser = pw.chromium.launch(channel="msedge")
        p = browser.new_page(viewport={"width": 1500, "height": 1000})
        p.set_default_timeout(4000)
        p.on("dialog", lambda d: d.accept())
        p.on("pageerror", lambda e: print(e))

        def click(name):
            p.get_by_role("button", name=name, exact=True).click()

        def field(name):
            return p.get_by_label(name, exact=True)

        def snap(name):
            Path("screenshots").mkdir(exist_ok=True)
            p.screenshot(path="screenshots/step4-" + name + ".png")

        def dbrows():
            return p.request.get(api).json()

        rows = p.locator(".taskrow")
        heads = p.locator(".ghead")
        with server():
            p.goto(url)
            expect(rows).to_have_count(68)
            expect(p.locator(".metrics")).to_contain_text("20/63")
            snap("roadmap")
            field("작업 검색").fill("beTA")
            click("필터")
            field("상태 필터").select_option("진행 중")
            field("태그 필터").select_option("Mobile")
            expect(rows).to_have_count(10)
            snap("search")
            click("다중 선택")
            click("전체 선택")
            expect(p.locator(".taskrow .check")).to_have_count(0)
            field("일괄 변경").select_option("status")
            field("변경 값").select_option("완료")
            snap("multi")
            click("적용")
            expect(rows).to_have_count(0)
            expect(p.locator(".metrics")).to_contain_text("30/63")
            updated = [t for t in dbrows() if t["revision"] == 2]
            assert len(updated) == 10 and all(
                t["completed_at"]
                and len(p.request.get(api + "/" + t["id"] + "/events").json()) == 2
                for t in updated
            )
            payload = [
                dict(id=t["id"], revision=2 - i, event=str(uuid4()), action="archive")
                for i, t in enumerate(updated[:2])
            ]
            assert (
                p.request.post(
                    api + "/batch", data=payload, headers={"Origin": url}
                ).status
                == 409
            )
            assert sum(bool(t["archived_at"]) for t in dbrows()) == 1
            click("초기화")
            click("선택 종료")
            click("필터")
            field("정렬").select_option("title")
            assert rows.first.get_attribute("draggable") == "false"
            field("정렬").select_option("position")
            expect(rows.first).to_contain_text("UX-01")
            rows.nth(2).drag_to(rows.first)
            expect(rows.first).to_contain_text("UX-03")
            rows.first.drag_to(heads.nth(1))
            expect(p.locator(".group").nth(1).locator(".taskrow").last).to_contain_text(
                "API15"
            )
            heads.nth(1).drag_to(heads.first)
            expect(heads.first).to_contain_text("API")
            click("다중 선택")
            field("작업 검색").fill("UX-03")
            click("전체 선택")
            field("일괄 변경").select_option("archive")
            click("적용")
            expect(rows).to_have_count(0)
            expect(p.locator(".metrics")).to_contain_text("30/63")
            for tab, action in [(1, "unarchive"), (0, "trash"), (2, "restore")]:
                p.locator(".tasks nav button").nth(tab).click()
                field("작업 검색").fill("UX-03")
                expect(rows).to_have_count(1)
                click("다중 선택")
                click("전체 선택")
                field("일괄 변경").select_option(action)
                click("적용")
                expect(rows).to_have_count(0)
            p.locator(".tasks nav button").first.click()
            heads.first.locator(".disclose").click()
            p.get_by_title("사이드바 접기").click()
        with server():
            p.reload()
            expect(heads.first).to_contain_text("API")
            expect(heads.first.locator(".disclose")).to_have_attribute(
                "aria-expanded", "false"
            )
            expect(p.locator("aside")).to_be_hidden()
            heads.first.locator(".disclose").click()
            expect(p.locator(".group").first.locator(".taskrow").last).to_contain_text(
                "API15"
            )
            print("Step 4 OK")
        browser.close()
