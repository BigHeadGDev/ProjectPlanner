"""Display ID regression, using a disposable home and a local Edge session."""

import os
import socket
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch
from urllib.request import urlopen
from uuid import UUID, uuid4

from fastapi import HTTPException
from playwright.sync_api import sync_playwright, expect

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@contextmanager
def server():
    with subprocess.Popen([sys.executable, "planner.py"], stdin=subprocess.PIPE) as proc:
        try:
            for _ in range(100):
                assert proc.poll() is None
                try:
                    with urlopen(url + "/health", timeout=1):
                        break
                except OSError:
                    time.sleep(.1)
            else:
                raise TimeoutError()
            yield
        finally:
            proc.communicate(b"\n", timeout=10)


def rejected(call, status):
    try:
        call()
    except HTTPException as e:
        assert e.status_code == status, e.detail
    else:
        raise AssertionError("Unexpected success")


with tempfile.TemporaryDirectory() as root:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    os.environ.update(PLANNER_HOME=root, PLANNER_PORT=str(port), PLANNER_NO_BROWSER="1")
    import planner as p
    from categories import NewCategory
    from imports import Document, plan, apply_plan
    from tasks import task_router, Fields, NewTask, BatchItem, Cleanup
    from decisions import Decision, save

    p.migrate()
    pid = p.create(p.Name(name="Sample"))
    project = UUID(pid)
    routes = {r.endpoint.__name__: r.endpoint for r in task_router(p.database, p.now, p.backups).routes}

    def group(code):
        return routes["create_group"](project, NewCategory(code=code, name=code))["id"]

    def create(cid, title):
        return routes["create"](project, NewTask(id=uuid4(), category_id=cid, title=title))

    def request(t, action="edit", **changes):
        fields = {k: t[k] for k in Fields.model_fields}
        return BatchItem(id=t["id"], revision=t["revision"], event=uuid4(), action=action,
                         fields=Fields(**(fields | changes)))

    def edit(t, action="edit", **changes):
        return routes["update"](project, UUID(t["id"]), request(t, action, **changes))

    a, b, aa = map(group, ["A", "B", "AA"])
    first = create(a, "First")
    assert first["code"] == "A01"
    high = edit(first, code=" a-99 ")
    assert create(a, "Hundred")["code"] == "A100"
    rejected(lambda: edit(high, code="a100"), 422)
    rejected(lambda: edit(high, code="A01"), 422)
    rejected(lambda: edit(high, code="B1"), 422)
    high = edit(high, "trash")
    assert create(a, "Later")["code"] == "A101"
    high = edit(high, "restore")
    assert high["code"] == "A99"
    archived = edit(create(a, "Archived"), "archive")
    assert create(a, "After archive")["code"] == "A103"
    assert edit(archived, "unarchive")["code"] == "A102"
    x, y = create(b, "X"), create(b, "Y")
    assert edit(create(aa, "Single"), category_id=b)["code"] == "B03"
    moved = routes["batch"](project, [request(y, category_id=aa), request(x, category_id=aa)])
    assert [(t["id"], t["code"]) for t in moved] == [(x["id"], "AA02"), (y["id"], "AA03")]
    assert routes["history"](project, x["id"])[0]["changes"]["code"] == ["B01", "AA02"]
    source = """## [PT] Planning
| ID | 작업 |
| --- | --- |
| PT-27 | Original |
| LP-01-01 | Other |
| | Generated |"""
    def preview():
        doc = Document(project=project, session=uuid4(), filename="example.md", source=source)
        with p.database() as db:
            result = plan(db, doc)
        doc.token = result["token"]
        return doc, result

    doc, result = preview()
    assert [r["code"] for r in result["rows"]] == ["PT-27", "LP-01-01", "PT28"]
    with p.database() as db:
        apply_plan(db, doc, result, p.now)
        save(db, pid, Decision(title="Keep", body="Sample", task_ids=[x["id"]]), p.now())
    original = next(t for t in routes["tasks"](project) if t["code"] == "PT28")
    edit(original, category_id=b)
    assert all(r["type"] == "변경 없음" for r in preview()[1]["rows"])
    with p.database() as db:
        db.execute("UPDATE tasks SET code='aa-02' WHERE id=?", (x["id"],))
        db.execute("UPDATE tasks SET code='G-06' WHERE id=?", (y["id"],))
        db.execute("UPDATE tasks SET code='A-100' WHERE id=?", (high["id"],))
    rows = routes["preview_codes"](project)
    targets = {r["id"]: (r["revision"], r["old"], r["target"]) for r in rows if r["target"]}
    assert len(targets) == 2 and targets[x["id"]][2] == "AA02" and targets[y["id"]][2] == "AA04"
    assert len([r for r in rows if "충돌" in r["reason"]]) == 2
    stale = targets.copy()
    stale[x["id"]] = (1, "aa-02", "AA02")
    rejected(lambda: routes["clean_codes"](project, Cleanup(selected=stale)), 409)
    with patch.object(p.backups, "create", side_effect=OSError):
        rejected(lambda: routes["clean_codes"](project, Cleanup(selected=targets)), 409)
    assert rows == routes["preview_codes"](project)
    with sync_playwright() as pw, server():
        browser = pw.chromium.launch(channel="msedge", headless=True)
        page = browser.new_page()
        page.set_default_timeout(5000)
        page.on("dialog", lambda d: d.accept())
        page.goto(url)
        def row(name):
            return page.locator(".taskrow").filter(has_text=name)
        page.get_by_role("button", name="ID 정리").click()
        modal = page.locator(".codeCleanup")
        expect(modal).to_contain_text("G-06")
        pick = modal.locator("label").filter(has_text="G-06").locator("input")
        pick.uncheck()
        expect(modal.get_by_role("button", name="1개 백업 후 적용")).to_be_enabled()
        pick.check()
        modal.get_by_role("button", name="2개 백업 후 적용").click()
        expect(modal).to_contain_text("2개 변경 완료")
        modal.get_by_role("button", name="닫기").click()
        expect(row("AA04")).to_have_count(1)
        row("AA04").locator(".tasklink").click()
        code = page.locator('.panel input[aria-label="작업 ID"]')
        code.fill(" aa-8 ")
        code.press("Enter")
        expect(code).to_have_value("AA08")
        expect(row("AA08")).to_have_count(1)
        code.fill("AA02")
        code.press("Enter")
        expect(page.locator('.panel [role="alert"]')).to_contain_text("예약")
        code.focus()
        code.press("Escape")
        expect(code).to_have_value("AA08")
        page.get_by_text("추가 설정", exact=True).click()
        page.locator('.panel select[aria-label="카테고리"]').select_option(b)
        expect(code).to_have_value("B05")
        page.get_by_title("상세 닫기").click()
        search = page.get_by_label("작업 검색")
        search.fill("G-06")
        expect(row("B05")).to_have_count(1)
        search.fill("")
        row("AA02").drag_to(page.locator(".ghead").nth(1))
        expect(row("B06")).to_have_count(1)
        row("B06").drag_to(row("B05"))
        expect(page.locator(".group").nth(1).locator(".taskrow").first).to_contain_text("B06")
        row("B06").locator(".tasklink").click()
        code.fill("b-100")
        code.press("Enter")
        expect(code).to_have_value("B100")
        browser.close()
    with server():
        import json
        with urlopen(url + "/api/projects/" + pid + "/tasks") as resp:
            saved = {t["id"]: t for t in json.load(resp)}
        assert saved[x["id"]]["code"] == "B100" and saved[y["id"]]["code"] == "B05"
        assert {"G-06", "AA08"} <= set(saved[y["id"]]["previous_codes"])
        assert {"PT-27", "LP-01-01"} <= {t["code"] for t in saved.values()}
    assert list(Path(root, "backups").glob("Planner-safety-*.zip"))
    with p.database() as db:
        assert db.execute("SELECT task_id FROM decision_tasks").fetchone()[0] == x["id"]
    assert create(aa, "Next")["code"] == "AA09"
    assert create(b, "Manual next")["code"] == "B101"
    from reports import reports
    from handoff import generate, Options
    with p.database() as db:
        files = reports(db, pid, True)
    assert b"B100" in files["ROADMAP.md"]
    assert any(t["code"] == "B100" for t in json.loads(files["tasks.json"])["tasks"])
    events = [json.loads(line) for k, data in files.items() if k.startswith("history/")
              for line in data.splitlines() if json.loads(line)["task_id"] == x["id"]]
    assert events[0]["code"] == "B01" and events[-1]["code"] == "B100"
    with p.database() as db:
        assert "B100" in generate(db, pid, Options(preset="detail"))
    print("Task ID checks passed")
