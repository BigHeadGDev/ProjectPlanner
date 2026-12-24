"""Step 8.1. Synthetic v6 data only, including source and decision references."""

import os
import sqlite3
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch
from uuid import UUID, uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def seed(base):
    os.environ["PLANNER_HOME"] = str(base)
    import planner as p
    from decisions import Decision, save
    from imports import Document, apply_plan, plan
    from transfer import dump

    with p.database() as db:
        p.upgrade(db, 6)
        doc = Document(
            session=uuid4(), name="도시 산책 지도", filename="sample.md",
            source="""# 도시 산책 지도
## [UX] 화면 설계
- [x] UX-01 지도 탐색 흐름 설계
- [ ] UX-02 즐겨찾기 화면 구성
- [ ] UX-03 최근 경로 목록 정리
- [ ] UX-04 경로 공유 버튼 배치
## [MAP] 지도 데이터
- [x] MAP-01 지도 타일 캐시 구성
- [x] MAP-02 산책로 좌표 변환
- [ ] MAP-03 오프라인 영역 선택
- [ ] MAP-04 축척별 범례 검토
## [QA] 사용성 점검
- [ ] QA-01 키보드 탐색 확인
- [ ] QA-02 고대비 환경 판독성 점검
- [ ] QA-03 작은 화면에서 경로 표시""",
        )
        preview = plan(db, doc)
        doc.token = preview["token"]
        pid = apply_plan(db, doc, preview, p.now)["project"]
        tid = db.execute("SELECT id FROM tasks WHERE code='UX-02'").fetchone()[0]
        save(db, pid, Decision(title="지역별 저장", body="선택한 지역만 저장", task_ids=[tid]), p.now())
        original = dump(db, pid)
    p.migrate()
    with p.database() as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 8
        assert dump(db, pid) == original
    others = [p.create(p.Name(name=n)) for n in (
        "독서 노트", "주간 회고", "사운드 라이브러리", "오프라인 사전", "정원 관찰 기록", "여행 사진 정리", "출시 준비")]
    for key in [*others, pid]:
        p.change(UUID(key), "select")
    return p, pid, others


def verify(base):
    p, pid, others = seed(base)
    from backups import unpack
    from tasks import check_project
    from fastapi import HTTPException
    from sync_files import Command
    from transfer import dump

    folder = base / "mock"
    folder.mkdir()
    key = UUID(pid)
    p.sync.command(key, "records", Command(action="connect", root=str(folder), auto=True))
    p.sync.cycle(True)

    def files():
        return {f: (f.read_bytes(), f.stat().st_mtime_ns) for f in folder.rglob("*") if f.is_file()}

    external = files()
    assert external
    with p.database() as db:
        original = dump(db, pid)
        other = dump(db, others[0])
    p.rename(key, p.Name(name="지도 작업실"))
    with p.database() as db:
        renamed = dump(db, pid)
        assert renamed["task_events"] == original["task_events"]
        assert renamed["projects"][0]["name"] == "지도 작업실"
        original = renamed
    stamp = p.trash(key)
    try:
        p.rename(key, p.Name(name="금지"))
    except HTTPException:
        pass
    else:
        raise AssertionError("trashed project renamed")
    p.migrate()
    assert not p.projects()["selected"]
    with p.database() as db:
        try:
            check_project(db, pid)
        except HTTPException:
            pass
        else:
            raise AssertionError()
        assert dump(db, pid) == original
        assert tuple(db.execute("SELECT auto,requested FROM links").fetchone()) == (0, 0)
    p.sync.cycle(True)
    p.recover(key, stamp)
    with p.database() as db:
        assert dump(db, pid) == original
        assert db.execute("SELECT auto FROM links").fetchone()[0] == 0
    p.sync.cycle(True)
    assert files() == external
    p.change(key, "archive")
    stamp = p.trash(key)
    p.recover(key, stamp)
    p.migrate()
    assert next(x for x in p.projects()["items"] if x["id"] == pid)["archived_at"]
    targets = {pid: p.trash(key), others[1]: p.trash(UUID(others[1]))}
    before = p.projects()
    try:
        p.backups.purge({pid: stamp})
    except ValueError:
        pass
    else:
        raise AssertionError("stale deletion accepted")
    with patch.object(p.backups, "create", side_effect=OSError):
        try:
            p.backups.purge(targets)
        except OSError:
            pass
        else:
            raise AssertionError()
    assert before == p.projects()
    import backups
    with patch.object(backups, "check", side_effect=[None, None, None, ValueError("rollback")]):
        try:
            p.backups.purge(targets)
        except ValueError as e:
            assert str(e) == "rollback"
        else:
            raise AssertionError()
    assert before == p.projects()
    with p.database() as db:
        assert dump(db, pid)["task_events"] == original["task_events"]
    p.backups.purge(targets)
    with p.database() as db:
        assert not db.execute("PRAGMA foreign_key_check").fetchall()
        assert dump(db, others[0]) == other
        assert not db.execute("SELECT * FROM projects WHERE id=?", (pid,)).fetchone()
    safety = next((base / "backups").glob("*safety*.zip"))
    _, rows, selected = unpack(safety.read_bytes(), p.upgrade)
    p.backups.restore(rows, selected)
    assert before == p.projects()
    p.backups.purge({pid: targets[pid]})
    assert files() == external


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        verify(Path(tmp))
    print("Project lifecycle OK")
