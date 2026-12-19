"""Step 6 acceptance checks. Standalone with disposable planner home only."""

import io
import json
import os
import sys
import tempfile
import zipfile
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def check(base):
    os.environ["PLANNER_HOME"] = str(base)
    from uuid import UUID

    import planner as p
    from backups import memory, unpack
    from imports import Document, apply_plan, plan
    from sync_files import Command
    from transfer import dump, insert, markdown

    def add(db, source):
        doc = Document(
            session=uuid4(),
            source=source,
            filename="sample.md",
            name="모바일 서비스 출시",
        )
        preview = plan(db, doc)
        doc.token = preview["token"]
        return apply_plan(db, doc, preview, p.now)["project"]

    def read(pid):
        with p.database() as db:
            return dump(db, pid)

    base.mkdir(exist_ok=True)
    with p.database() as db:
        p.upgrade(db, 4)
    p.migrate()
    b = p.backups
    assert len(b.status()["files"]) == 1
    with p.database() as db:
        pid = add(
            db,
            "# 출시 계획\n## [UX] 화면 설계\n- [ ] UX-11 첫 화면\n  - [x] UX-12 탐색 메뉴\n## [QA] 품질 검증\n- [ ] QA-01 회귀 검증",
        )
        db.execute(
            "UPDATE tasks SET criteria=?,memo=?,status='진행 중' WHERE code='UX-11'",
            ("가로 | 세로\n점검 <br> & *확인*", r"a\b"),
        )
        db.execute("UPDATE categories SET next_number=90 WHERE code='UX'")
    data = read(pid)
    assert len(data["tasks"]) == 3 and data["tasks"][1]["parent_id"]
    text = markdown(data, {"criteria": True, "memo": True})
    with p.database() as db:
        other = add(db, text)
        out = dump(db, other)
        assert [
            (t["code"], t["status"], t["criteria"], t["memo"]) for t in out["tasks"]
        ] == [
            (t["code"], t["status"], t["criteria"], t["memo"]) for t in data["tasks"]
        ], text
        assert out["tasks"][1]["parent_id"] == out["tasks"][0]["id"]
        assert [(c["code"], c["name"]) for c in out["categories"]] == [
            (c["code"], c["name"]) for c in data["categories"]
        ]
    for scope in ("results", "selected"):
        part = markdown(data, dict(scope=scope, ids=[data["tasks"][2]["id"]]))
        assert "QA-01" in part and "UX-11" not in part
    with closing(memory()) as db:
        p.upgrade(db)
        assert insert(db, json.loads(json.dumps(data))) == pid
        db.commit()
        assert dump(db, pid) == data
        new = insert(db, json.loads(json.dumps(data)), True)
        db.commit()
        copy = dump(db, new)
        assert new != pid and copy["tasks"][1]["parent_id"] == copy["tasks"][0]["id"]
        assert copy["import_items"][0]["task_id"] == copy["tasks"][0]["id"]
        assert copy["categories"][0]["next_number"] == 90
        for invalid in ("version", "parent", "duplicate", "collision"):
            bad = json.loads(json.dumps(data))
            if invalid == "version":
                bad["version"] = 55
            if invalid == "parent":
                bad["tasks"][0]["parent_id"] = str(uuid4())
            if invalid == "duplicate":
                bad["tasks"][0]["code"] = bad["tasks"][1]["code"]
            try:
                insert(db, bad, invalid != "collision")
            except ValueError:
                pass
            else:
                raise AssertionError(invalid)
    folder = base / "external"
    folder.mkdir()
    p.sync.command(
        UUID(pid), "ai", Command(action="connect", root=str(folder), auto=True)
    )
    manual, _ = b.create("manual")
    blob = manual.read_bytes()
    meta, projects, selected = unpack(blob, p.upgrade)
    for mode in ("corrupt", "future", "traversal"):
        buf = io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(blob)) as src, zipfile.ZipFile(buf, "w") as z:
            m = dict(meta)
            if mode == "future":
                m["schema"] = 100
            if mode == "corrupt":
                m["sha256"] = "0" * 64
            if mode == "traversal":
                z.writestr("../test", "")
            z.writestr("manifest.json", json.dumps(m))
            z.writestr("planner.sqlite3", src.read("planner.sqlite3"))
        try:
            unpack(buf.getvalue(), p.upgrade)
        except ValueError:
            pass
        else:
            raise AssertionError(mode)
    p.rename(UUID(pid), p.Name(name="변경"))
    with patch.object(b, "create", side_effect=OSError("failure")):
        try:
            b.restore(projects, selected)
        except OSError:
            pass
        else:
            raise AssertionError
    assert read(pid)["projects"][0]["name"] == "변경"
    with patch(
        "backups.insert", side_effect=ValueError("simulated mid-restore failure")
    ):
        try:
            b.restore(projects, selected)
        except ValueError:
            pass
        else:
            raise AssertionError
    assert read(pid)["projects"][0]["name"] == "변경"
    b.restore(projects, selected)
    p.migrate()
    assert read(pid) == data and not p.sync.status(UUID(pid))
    p.sync.cycle(True)
    assert not (folder / ".planner").exists()
    user = b.folder() / "Planner-auto-private.zip"
    user.write_bytes(b"untouched")
    for day in range(1, 17):
        p.rename(UUID(other), p.Name(name=f"검증 {day}"))
        b.auto(f"2026-01-{day:02d}")
        b.auto(f"2026-01-{day:02d}")
    b.auto("2026-01-17")
    assert (
        len(list(b.folder().glob("Planner-auto-*.zip"))) == 15
        and b.settings["day"] == "2026-01-16"
    )
    assert user.read_bytes() == b"untouched" and manual.read_bytes() == blob
    print("Step 6 data OK")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp))
