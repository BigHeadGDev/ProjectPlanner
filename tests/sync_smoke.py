"""Run as a standalone script. All connections and databases live under a disposable directory."""

import json
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch
from uuid import UUID, uuid4

from fastapi import HTTPException

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def check(base):
    os.environ["PLANNER_HOME"] = str(base / "home")

    import categories
    import planner as p
    import sync_files as sync
    import tasks

    with patch.object(p, "migrate_sync", lambda db: None):
        p.migrate()
    a, b = [p.create(p.Name(name="출시: 준비")) for _ in range(2)]
    router = tasks.task_router(p.database, p.now)
    routes = {r.name: r.endpoint for r in router.routes}

    def group(pid, code, name):
        return routes["create_group"](
            UUID(pid), categories.NewCategory(name=name, code=code)
        )["id"]

    def create(pid, cid, title):
        return routes["create"](
            UUID(pid), tasks.NewTask(id=uuid4(), category_id=cid, title=title)
        )

    def change(t, action="edit", **updates):
        values = {k: t[k] for k in tasks.Fields.model_fields}
        values.update(updates)
        return routes["update"](
            UUID(t["project_id"]),
            UUID(t["id"]),
            tasks.Update(
                action=action,
                event=uuid4(),
                revision=t["revision"],
                fields=tasks.Fields(**values),
            ),
        )

    cat = group(a, "UX", "사용자 경험")
    task = create(a, cat, "첫 방문 화면 설계")
    create(b, group(b, "QA", "테스트"), "별도 프로젝트 검증")
    p.migrate()
    p.change(UUID(a), "select")
    worker = p.sync
    run = worker.cycle
    ai = base / "Workspace"
    records = base / "Records"
    ai.mkdir()
    records.mkdir()
    output = ai / ".planner"
    saved = records / a

    def cmd(pid, kind, action, **kwargs):
        worker.command(UUID(pid), kind, sync.Command(action=action, **kwargs))

    def connect(pid, kind, root, auto=True):
        cmd(pid, kind, "connect", root=str(root), auto=auto)

    def state(kind="ai"):
        return worker.status(UUID(a))[kind]

    def history():
        return [
            json.loads(line)
            for f in sorted((saved / "history").glob("*.jsonl"))
            for line in f.read_text(encoding="utf8").splitlines()
        ]

    def read(folder):
        return json.loads((folder / "tasks.json").read_bytes())

    connect(a, "ai", ai, False)
    connect(a, "records", records)
    connect(b, "records", records)
    run()
    assert (
        not output.exists()
        and len(history()) == 1
        and read(records / b)["tasks"][0]["title"] == "별도 프로젝트 검증"
    )
    cmd(a, "ai", "run")
    run()
    assert read(output)["tasks"][0]["id"] == task["id"]
    connect(a, "ai", ai)
    try:
        connect(b, "ai", ai)
    except HTTPException as e:
        assert e.status_code == 409
    else:
        raise AssertionError
    task = change(
        task,
        description="첫 실행 흐름을 구성한다.",
        criteria="키보드만으로 모든 화면 이동 가능",
        memo="작은 화면에서도 확인",
        status="진행 중",
    )
    for status in ("완료", "진행 중", "완료"):
        task = change(task, status=status)
    task = change(task, "archive")
    run()
    assert read(output)["tasks"][0]["archived_at"]
    task = change(task, "unarchive")
    task = change(task, "trash")
    run()
    assert not read(output)["tasks"]
    task = change(task, "restore")
    for name, status in [
        ("검색창 접근성 점검", "확인 필요"),
        ("프로필 카드 구현", "진행 중"),
        ("오프라인 화면 구성", "예정"),
        ("색상 테마 검토", "보류"),
    ]:
        change(create(a, cat, name), status=status)
    qa = group(a, "QA", "품질 검증")
    change(create(a, qa, "회귀 시나리오 검토"), status="검토 중")
    change(create(a, qa, "화면 전환 시간 측정"), priority="높음")
    p.rename(UUID(a), p.Name(name="모바일 서비스 출시"))
    run()
    assert read(saved)["project"]["name"] == "모바일 서비스 출시"
    assert not read(output)["tasks"][0]["deleted_at"]
    events = history()
    assert len(set(e["id"] for e in events)) == len(events)
    assert [
        e["changes"]["status"][1]
        for e in events
        if e["task_id"] == task["id"] and "status" in e["changes"]
    ][-3:] == ["완료", "진행 중", "완료"]
    times = {
        f: f.stat().st_mtime_ns
        for f in base.rglob("*")
        if f.is_file() and "home" not in f.parts
    }
    run(True)
    assert history() == events and all(
        f.stat().st_mtime_ns == v for f, v in times.items()
    )
    file = output / "CURRENT_STATE.md"
    file.write_bytes(b"external")
    run(True)
    c = state()["conflict"]
    assert c and file.read_bytes() == b"external"
    cmd(a, "ai", "replace", token=c["token"])
    assert next(output.glob("*.bak")).read_bytes() == b"external"
    original = sync.atomic

    def deny(path, *args):
        if path == output / "ROADMAP.md":
            raise PermissionError("simulated")
        original(path, *args)

    task = change(task, title="첫 방문 화면과 메뉴 설계")
    with patch.object(sync, "atomic", deny):
        run()
    assert state()["error"] and read(saved)["tasks"][0]["title"] == task["title"]
    run(True)
    assert not state()["error"] and read(output)["tasks"][0]["title"] == task["title"]
    cmd(a, "ai", "disconnect")
    assert output.exists() and state("records")["auto"]
    other = base / "Other"
    (other / ".planner").mkdir(parents=True)
    existing = other / ".planner" / "ROADMAP.md"
    existing.write_bytes(b"original")
    connect(a, "ai", other)
    run()
    assert existing.read_bytes() == b"original"
    cmd(a, "ai", "keep", token=state()["conflict"]["token"])
    assert not state()["auto"]
    connect(a, "ai", ai)
    cmd(a, "records", "disconnect")
    assert state()["auto"] and saved.exists()
    connect(a, "records", records)
    run()
    assert not state()["error"] and not state("records")["error"]
    print("sync OK", len(history()))
    return a


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp))
