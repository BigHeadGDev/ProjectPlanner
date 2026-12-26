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

    def result(id):
        return json.loads(
            (box / "results" / (id + ".json")).read_text(encoding="utf8")
        )["state"]

    def get():
        return routes["tasks"](project)[0]

    submit("trash")
    p.sync.cycle()
    assert not get()["deleted_at"] and list((box / "conflicts").glob("*.txt"))
    # A syntactically complete request with the ID only in the filename.
    bad = box / "inbox" / (submit("append_note", summary="missing id") + ".json")
    invalid = json.loads(bad.read_text())
    del invalid["request_id"]
    original = json.dumps(invalid).encode()
    bad.write_bytes(original)
    old = box / "conflicts" / "old.txt"
    old.write_text("validation error for Request", encoding="utf8")
    rid = submit("update_status", status="진행 중")
    p.sync.cycle()
    assert result(rid) == "applied" and get()["revision"] == 2
    notice = ex.status(project)["notice"]
    assert notice["message"].startswith("요청 ID")
    assert not ex.status(project)["invalid"]
    assert (box / "conflicts" / (notice["key"] + ".json")).read_bytes() == original
    assert not bad.exists()
    p.sync.cycle()
    assert notice == ex.status(project)["notice"]
    assert get()["revision"] == 2
    (box / "processed" / (rid + ".json")).rename(box / "inbox" / (rid + ".json"))
    conflict = submit("append_note", room="Session B", summary="note")
    p.sync.cycle()
    assert get()["revision"] == 2 and result(conflict) == "conflict"
    ex.command(project, Decision(action="retry", request_id=conflict, revision=2))
    assert "note" in get()["memo"]
    for action, fields in [
        ("update_priority", {"priority": "긴급"}),
        ("update_status", {"status": "완료"}),
        ("create_task", {"title": "Beta", "category_id": cat, "task_id": str(uuid4())}),
    ]:
        rid = submit(action, get()["revision"], **fields)
        p.sync.cycle()
        assert result(rid) == "pending"
        ex.command(project, Decision(action="approve", request_id=rid))
        assert result(rid) == "applied"
    rid = submit("add_verification", get()["revision"], verification=["offline"])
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
                page = browser.new_page(viewport={"width": 1560, "height": 1080})
                page.on("pageerror", lambda e: print("page error", e))
                page.goto(p.URL)
                page.get_by_text("Beta", exact=True).first.wait_for(timeout=6000)
                assert result(rid) == "applied"
                page.locator(".tasklink").filter(has_text="Beta").first.click()
                edit = page.get_by_label("작업 ID", exact=True)
                edit.fill("QA77")
                start = time.monotonic()
                submit("append_note", get()["revision"], summary="online")
                expect(page.locator(".changeNotice")).to_be_visible(timeout=3200)
                expect(edit).to_have_value("QA77")
                edit.press("Escape")
                print("visible", round(time.monotonic() - start, 2))
                page.locator(".changeNotice button").first.click()
                expect(page.get_by_label("제목", exact=True)).to_have_value(
                    "Alpha", timeout=2500
                )
                page.get_by_role("button", name="변경 이력", exact=True).click()
                expect(page.locator(".timeline")).to_contain_text("Session A")
                browser.close()
        finally:
            proc.communicate(b"\n", timeout=15)
    assert "online" in get()["memo"]
    print("PASS")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        run(Path(tmp))
