"""Isolated Step 7 acceptance and sample generation."""

import json
import os
import sys
import tempfile
import zipfile
from contextlib import closing
from pathlib import Path
from uuid import UUID

from fastapi import HTTPException

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def seed(base, sample=None):
    home = base / "Data"
    home.mkdir(parents=True, exist_ok=True)
    os.environ["PLANNER_HOME"] = str(home)
    from uuid import uuid4

    import planner as p
    from backups import memory, pack, unpack
    from decisions import TABLES, Decision, Profile, context, save
    from handoff import Options, generate
    from imports import Document, apply_plan, plan
    from sync_files import Command
    from transfer import dump, insert

    with p.database() as db:
        p.upgrade(db, 5)
        source = "# 지도 서비스\n## [UX] 화면 설계\n- [x] UX-01 탐색 흐름 검토\n- [ ] UX-02 즐겨찾기 화면\n- [ ] UX-03 검색 결과 정렬\n## [MAP] 지도 데이터\n- [ ] MAP-01 타일 캐시 구성\n- [ ] MAP-02 오프라인 범위 확인\n- [ ] MAP-03 지도 라이선스 검토\n- [ ] MAP-04 지도 축척 표시\n\n| ID | 작업 | 상태 |\n|---|---|---|\n| MAP-05 | 축척별 범례 | 가정 완료 |"
        doc = Document(
            session=uuid4(), name="산책 지도", filename="sample.md", source=source
        )
        preview = plan(db, doc)
        doc.token = preview["token"]
        pid = apply_plan(db, doc, preview, p.now)["project"]
        old = [tuple(r) for r in db.execute("SELECT * FROM task_events")]
    blob, _ = pack(p.backups.file, "manual")
    p.migrate()
    assert unpack(blob, p.upgrade)[1][0]["decisions"] == []
    with p.database() as db:
        assert old == [tuple(r) for r in db.execute("SELECT * FROM task_events")]
        legacy = dump(db, pid)
        for k in TABLES:
            del legacy[k]
        legacy["version"] = 1
    with closing(memory()) as db:
        p.upgrade(db)
        insert(db, legacy)
    routes = {
        r.name: r.endpoint
        for r in __import__("decisions").router(p.database, p.now).routes
    }
    routes["profile"](
        UUID(pid),
        Profile(
            intro="도보 이동 경로를 저장하고 오프라인에서 확인하는 지도 도구",
            stack="TypeScript 5 · SQLite 3",
            environment="Windows · 로컬 개발 환경",
            principles="사용자가 동의한 위치 정보만 저장한다.",
            resources="docs/map.md",
            note="다음 검토에서는 비행기 모드의 경로 조회를 확인하세요.",
        ),
    )
    import tasks as model

    update = next(
        r.endpoint
        for r in model.task_router(p.database, p.now).routes
        if r.name == "update"
    )

    def change(code, action="edit", **fields):
        with p.database() as db:
            t = dict(db.execute("SELECT * FROM tasks WHERE code=?", (code,)).fetchone())
        payload = {k: t[k] for k in model.Fields.model_fields} | fields
        update(
            UUID(pid),
            UUID(t["id"]),
            model.Update(
                action=action,
                revision=t["revision"],
                event=uuid4(),
                fields=model.Fields(**payload),
            ),
        )

    change("UX-02", status="진행 중", memo="보행 중에는 큰 버튼을 사용한다.")
    change("MAP-02", status="확인 필요")
    change("MAP-03", status="보류")
    change("MAP-04", status="완료")
    change("MAP-01", title="지도 타일 저장")
    change("MAP-01", "archive")
    with p.database() as db:
        tasks = {r["code"]: r["id"] for r in db.execute("SELECT * FROM tasks")}

        def add(title, body, code, **opts):
            return save(
                db,
                pid,
                Decision(title=title, body=body, task_ids=[tasks[code]], **opts),
                p.now(),
            )

        first = add(
            "온라인 전용 지도", "접속 시에만 타일을 요청한다.", "MAP-01", status="채택"
        )
        second = add(
            "지역별 타일 캐시",
            "선택 지역만 내려받아 SQLite에 저장한다.",
            "MAP-01",
            status="채택",
            replaces=first,
            reason="연결이 끊겨도 산책 경로를 조회할 수 있다.",
            files="docs/cache.md",
            commits="abc1234",
            risks="지역별 용량 한도 검토",
        )
        third = add(
            "목록의 기본 정렬",
            "최근 저장 순서를 사용한다.",
            "UX-02",
            status="채택",
            background="저장한 경로를 빠르게 다시 찾기",
        )
        add("검색 결과 그룹화", "지역별 구분을 검토한다.", "UX-03")
        add(
            "원격 지오코딩",
            "오프라인 정책 검토 후 재논의한다.",
            "MAP-03",
            status="보류",
        )
        rows = {r["id"]: r for r in context(db, pid)["rows"]}
        edit = Decision(**rows[third])
        edit.task_ids.append(UUID(tasks["UX-03"]))
        edit.reason = "최근 경로 재사용 빈도가 높다."
        for flag in [True, False]:
            edit.archived = flag
            save(db, pid, edit, p.now())
            edit.revision += 1
        for k in [first, second]:
            try:
                save(db, pid, Decision(**rows[second], replaces=k), p.now())
            except HTTPException:
                pass
            else:
                raise AssertionError("invalid replacement")
        data = dump(db, pid)
        assert len(data["decision_events"]) == 8
        assert any(l["task_id"] == tasks["MAP-01"] for l in data["decision_tasks"])
        generated = {
            key: generate(db, pid, Options(preset=key))
            for key in ("brief", "standard", "detail")
        }
        standard = generated["standard"]
        assert (
            "가정 완료" in standard
            and "지도 축척 표시" in standard
            and "자동 추천" in standard
            and "완료일 미상" in standard
            and "지역별 타일 캐시" in standard
            and "온라인 전용 지도" not in standard
        )
        assert (
            "대체됨" in generated["detail"] and "보행 중에는" not in generated["detail"]
        )
        assert "지역별 타일 캐시" not in generated["brief"]
        custom = generate(
            db,
            pid,
            Options(
                preset="custom",
                sections=["roadmap", "decisions"],
                scope="tasks",
                ids=[tasks["UX-02"]],
                notes=True,
            ),
        )
        assert (
            "보행 중에는" in custom
            and "MAP-01" not in custom
            and "타일 캐시" not in custom
        )
        assert "즐겨찾기" not in generate(
            db, pid, Options(scope="groups", ids=[data["categories"][1]["id"]])
        )
        db.execute("SAVEPOINT privacy")
        db.execute(
            "UPDATE tasks SET title=? WHERE code='UX-02'", (r"C:\Sample\hidden.txt",)
        )
        assert "hidden.txt" not in generate(db, pid, Options())
        assert "hidden.txt" in generate(db, pid, Options(private=True))
        db.execute("ROLLBACK TO privacy")
    with closing(memory()) as db:
        p.upgrade(db)
        insert(db, data)
        db.commit()
        assert dump(db, pid) == data
        clone = insert(db, json.loads(json.dumps(data)), True)
        db.commit()
        copied = dump(db, clone)
        assert not {r["id"] for r in data["decisions"]}.intersection(
            r["id"] for r in copied["decisions"]
        )
        assert (
            db.execute(
                "SELECT COUNT(*) FROM decision_tasks WHERE project_id=?", (clone,)
            ).fetchone()[0]
            == 6
        )
        __import__("transfer").validate(db, copied)
    for kind in ("records", "ai"):
        (base / kind).mkdir()
        p.sync.command(
            UUID(pid), kind, Command(action="connect", root=str(base / kind), auto=True)
        )
    p.sync.cycle()
    folder = base / "records" / pid
    target = base / "ai" / ".planner" / "DECISIONS.md"
    assert not target.exists() and (folder / "DECISIONS.md").exists()
    p.sync.command(
        UUID(pid),
        "ai",
        Command(action="connect", root=str(base / "ai"), auto=True, decisions=True),
    )
    p.sync.cycle()
    assert target.exists() and "온라인 전용 지도" not in (
        folder / "CURRENT_STATE.md"
    ).read_text(encoding="utf8")
    assert (
        len(
            next((folder / "decision-history").glob("*.jsonl"))
            .read_text(encoding="utf8")
            .splitlines()
        )
        == 8
    )
    path, _ = p.backups.create("manual")
    _, projects, selected = unpack(path.read_bytes(), p.upgrade)
    if sample:
        with zipfile.ZipFile(sample, "w", zipfile.ZIP_DEFLATED) as z:
            for f in folder.rglob("*"):
                if f.is_file() and f.name != "PROJECT.md":
                    z.write(f, f.relative_to(folder))
            for k, v in generated.items():
                z.writestr(k + "/HANDOFF.md", v)
    target.write_text("external", encoding="utf8")
    with p.database() as db:
        save(
            db,
            pid,
            Decision(title="동기화 갱신 검증", body="임시 결정", status="채택"),
            p.now(),
        )
    p.sync.cycle()
    assert (
        target.read_text(encoding="utf8") == "external"
        and p.sync.status(UUID(pid))["ai"]["conflict"]
    )
    assert "동기화 갱신 검증" in (folder / "DECISIONS.md").read_text(encoding="utf8")
    p.backups.restore(projects, selected)
    with p.database() as db:
        assert dump(db, pid) == data
    print("Step 7 OK")
    return pid


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        seed(Path(tmp), sys.argv[1] if len(sys.argv) > 1 else None)
