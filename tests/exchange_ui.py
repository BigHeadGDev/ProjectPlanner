"""Isolated DB, output tree and Edge. Run from repository root."""

import json
import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.request import urlopen
from uuid import UUID, uuid4

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


mode = "before" if "--before" in sys.argv else "after"


def verify(page, submit):
    page.get_by_role("button", name="Codex").first.click()
    box = page.locator(".exchangeBox")
    scroll = box.locator(".exList")
    cards = scroll.locator("article")
    assert cards.count() >= 32
    box.locator(".exFilters button").nth(1).click()
    assert cards.count() == 30

    def button(label):
        return box.get_by_role("button", name=label, exact=True)

    def pos():
        return scroll.evaluate("el=>[el.scrollTop,el.scrollHeight,el.clientHeight]")

    def act(index, kind):
        item = cards.nth(index)
        item.evaluate("el=>el.scrollIntoView({block:'center'})")
        old = pos()
        y = item.bounding_box()["y"]
        item.get_by_role("button", name=kind, exact=True).click()
        expect(item).to_have_attribute(
            "data-state", "applied" if kind == "승인" else "rejected"
        )
        assert old == pos() and abs(y - item.bounding_box()["y"]) < 1, (old, pos())
        print(kind, index, old, pos())

    act(13, "승인")
    act(29, "승인")
    act(28, "거절")
    for start, action, state in [
        (9, "일괄 승인", "applied"),
        (25, "일괄 거절", "rejected"),
    ]:
        for i in range(start, start + 3):
            cards.nth(i).locator("input").check()
        old = pos()
        if start == 9:
            submit(
                "create_task",
                task_id=str(uuid4()),
                category_id=str(uuid4()),
                title="자동 추가",
            )
            expect(cards).to_have_count(31, timeout=4000)
            assert old[0] == pos()[0] and box.locator("input:checked").count() == 3
            old = pos()
        button(action).click()
        for i in range(start, start + 3):
            expect(cards.nth(i)).to_have_attribute("data-state", state)
        assert old == pos(), (old, pos())
        print(action, old, pos())
    page.screenshot(
        path="screenshots/v151/bulk-"
        + page.evaluate("document.documentElement.dataset.theme")
        + ".png"
    )
    button("새로고침").click()
    expect(cards).to_have_count(22)
    box.locator(".exFilters button").nth(2).click()
    expect(cards).to_have_count(10)
    assert scroll.evaluate("el=>el.scrollWidth===el.clientWidth")
    page.set_viewport_size({"width": 840, "height": 600})
    assert scroll.evaluate("el=>el.scrollWidth===el.clientWidth")


def run(root):
    os.environ.update(PLANNER_HOME=str(root / "home"), PLANNER_NO_BROWSER="1")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        os.environ["PLANNER_PORT"] = str(sock.getsockname()[1])
    import categories
    import planner as p
    import sync_files
    import tasks
    from exchange import Decision

    p.ROOT.mkdir(exist_ok=True)
    with p.database() as db:
        p.upgrade(db, 7)
    p.migrate()
    assert list(root.rglob("*.zip"))
    pid = p.create(p.Name(name="Inbox test"))
    project = UUID(pid)
    p.change(project, "select")
    routes = {r.name: r.endpoint for r in p.tasks_api.routes}
    cat = routes["create_group"](
        project, categories.NewCategory(name="Test", code="QA")
    )["id"]
    task = routes["create"](
        project, tasks.NewTask(id=uuid4(), category_id=cat, title="Alpha")
    )
    folder = root / "test"
    folder.mkdir()
    p.sync.command(
        project, "ai", sync_files.Command(action="connect", root=str(folder), auto=True)
    )
    ex = p.sync.exchange
    ex.command(project, Decision(action="enable"))
    p.sync.cycle()
    box = folder / ".planner/exchange"

    def submit(action, rev=1, **kw):
        rid = str(uuid4())
        data = {
            "schema_version": 1,
            "project_id": pid,
            "request_id": rid,
            "task_id": task["id"],
            "expected_revision": rev,
            "actor": "admin",
            "room": "Session A",
            "action": action,
        }
        data.update(kw)
        tmp = box / "inbox" / (rid + ".tmp")
        tmp.write_text(json.dumps(data), encoding="utf8")
        tmp.rename(tmp.with_suffix(".json"))
        return rid

    out = Path("screenshots/v151")
    out.mkdir(exist_ok=True, parents=True)
    for i in range(32):
        title = [
            "전투 종료 후 보상 선택 화면",
            "인벤토리 정렬 기준 저장",
            "마을 진입 시 카메라 전환",
            "장비 비교 툴팁 개선",
            "스테이지별 환경 조명 조정",
            "저장 데이터 복구 검증",
        ][i % 6]
        row = routes["create"](
            project, tasks.NewTask(id=uuid4(), category_id=cat, title=title)
        )
        common = dict(
            actor="Codex",
            room=["UI 개발", "게임 시스템", "환경 아트"][i % 3],
            task_id=row["id"],
        )
        if i == 0:
            submit("update_status", 2, status="진행 중", **common)
        elif i == 1:
            submit("add_verification", verification=["화면 크기별 검수 완료"], **common)
        elif i % 4 == 2:
            submit(
                "create_task",
                title=title,
                category_id=cat,
                actor="Codex",
                room="기획",
                task_id=str(uuid4()),
            )
        elif i % 2:
            submit("update_priority", priority="높음", **common)
        else:
            submit("update_status", status="완료", **common)
        p.sync.cycle()
    with subprocess.Popen(
        [sys.executable, "planner.py"], stdin=subprocess.PIPE
    ) as proc:
        try:
            for _ in range(100):
                try:
                    with urlopen(p.URL + "/health", timeout=1):
                        break
                except OSError:
                    time.sleep(0.1)
            with sync_playwright() as play:
                browser = play.chromium.launch(channel="msedge")
                page = browser.new_page(viewport={"width": 1400, "height": 900})
                page.on("pageerror", lambda e: print("page error", e))
                page.goto(p.URL)
                page.locator(".tasklink").first.wait_for()
                for theme in (
                    ("dark", "light") if "--light" in sys.argv else ("light", "dark")
                ):
                    page.evaluate("(v)=>localStorage.theme=v", theme)
                    page.reload()
                    page.get_by_role("button", name="Codex").first.click()
                    page.wait_for_timeout(400)
                    page.screenshot(path=str(out / f"{theme}-{mode}.png"))
                    page.keyboard.press("Escape")
                if mode == "after":
                    verify(page, submit)
                browser.close()
        finally:
            proc.communicate(b"\n", timeout=15)

    print("PASS")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        run(Path(tmp))
