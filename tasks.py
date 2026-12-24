from collections import defaultdict
import json
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator
from categories import (Codes, Swap, category, category_routes, code_history,
                        display_code, issue, number_key, reserve)


def migrate_tasks(db):
    db.execute("""CREATE TABLE tasks(
        id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(id),
        code TEXT NOT NULL, title TEXT NOT NULL, description TEXT NOT NULL DEFAULT '',
        criteria TEXT NOT NULL DEFAULT '', memo TEXT NOT NULL DEFAULT '',
        status TEXT NOT NULL DEFAULT '예정', priority TEXT NOT NULL DEFAULT '보통',
        kind TEXT NOT NULL DEFAULT '필수', category TEXT NOT NULL DEFAULT '',
        tags TEXT NOT NULL DEFAULT '', milestone TEXT NOT NULL DEFAULT '',
        parent_id TEXT, position INTEGER NOT NULL,
        created_at TEXT NOT NULL, started_at TEXT, completed_at TEXT,
        updated_at TEXT NOT NULL, archived_at TEXT, deleted_at TEXT, imported_at TEXT,
        date_sources TEXT NOT NULL DEFAULT '{}', revision INTEGER NOT NULL DEFAULT 1,
        UNIQUE(project_id,code), UNIQUE(project_id,id),
        FOREIGN KEY(project_id,parent_id) REFERENCES tasks(project_id,id))""")
    db.execute("""CREATE TABLE task_events(
        id TEXT PRIMARY KEY, project_id TEXT NOT NULL, task_id TEXT NOT NULL,
        sequence INTEGER NOT NULL, occurred_at TEXT NOT NULL, recorded_at TEXT NOT NULL,
        actor TEXT NOT NULL, action TEXT NOT NULL, changes TEXT NOT NULL,
        reason TEXT, related_commit TEXT,
        UNIQUE(task_id,sequence),
        FOREIGN KEY(project_id,task_id) REFERENCES tasks(project_id,id))""")
    db.execute("PRAGMA user_version = 2")


class NewTask(BaseModel):
    id: UUID
    category_id: UUID
    title: str

    @field_validator("title")
    @classmethod
    def required(cls, value):
        if not value.strip():
            raise ValueError("제목을 입력하세요.")
        return value.strip()


class Fields(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str
    code: str
    description: str
    criteria: str
    memo: str
    status: Literal["예정", "진행 중", "확인 필요", "검토 중", "완료", "보류", "취소"]
    priority: Literal["긴급", "높음", "보통", "낮음"]
    kind: Literal["필수", "선택", "후보"]
    category_id: str
    tags: str
    milestone: str


class Order(BaseModel):
    ids: list[UUID]
    revisions: dict[str, int]
    target: UUID | None = None
    moving: UUID | None = None


class Update(BaseModel):
    revision: int = Field(ge=1)
    event: UUID
    action: Literal["edit", "archive", "unarchive", "trash", "restore"]
    fields: Fields | None = None


class BatchItem(Update):
    id: UUID


def find(db, project, key):
    row = db.execute(
        "SELECT * FROM tasks WHERE project_id=? AND id=?", (project, key)
    ).fetchone()
    if not row:
        raise HTTPException(404, "작업을 찾을 수 없습니다.")
    return dict(row)


def record(db, task, event, action, changes, recorded, actor="로컬 사용자"):
    db.execute(
        """INSERT INTO task_events
        (id,project_id,task_id,sequence,occurred_at,recorded_at,actor,action,changes)
        VALUES(?,?,?,?,?,?,?,?,?)""",
        (
            event,
            task["project_id"],
            task["id"],
            task["revision"],
            task["updated_at"],
            recorded,
            actor,
            action,
            json.dumps(changes, ensure_ascii=False),
        ),
    )
    return task


def check_project(db, project):
    if not db.execute(
        "SELECT 1 FROM projects LEFT JOIN project_state ON id=project_id WHERE id=? AND archived_at IS NULL AND deleted_at IS NULL", (project,)
    ).fetchone():
        raise HTTPException(404, "활성 프로젝트를 찾을 수 없습니다.")


def changes_for(db, old, request, stamp, codes=None):
    action = request.action
    if action == "restore" and old["deleted_at"]:
        return {"deleted_at": None}
    if old["deleted_at"]:
        raise HTTPException(409, "휴지통에서 먼저 복원하세요.")
    if action == "trash":
        return {"deleted_at": stamp}
    if action == "unarchive" and old["archived_at"]:
        return {"archived_at": None}
    if old["archived_at"]:
        raise HTTPException(409, "먼저 보관을 해제하세요.")
    if action == "archive":
        return {"archived_at": stamp}
    if action != "edit" or not request.fields:
        raise HTTPException(422, "잘못된 변경입니다.")
    fields = request.fields.model_dump()
    if not fields["title"].strip():
        raise HTTPException(422, "제목을 입력하세요.")
    pid = old["project_id"]
    group = category(db, pid, fields["category_id"])
    moving = old["category_id"] != group["id"]
    if moving or fields["code"] != old["code"]:
        codes = codes or Codes(db, pid)
        if moving:
            if fields["code"] != old["code"]:
                raise HTTPException(422, "작업 ID를 먼저 저장한 후 카테고리를 변경하세요.")
            fields["code"] = codes.allocate(group["code"])
        else:
            fields["code"] = codes.manual(old, group["code"], fields["code"])
        codes.add(old["id"], fields["code"])
        reserve(db, pid, fields["code"])
    diff = {k: v for k, v in fields.items() if v != old[k]}
    if "status" in diff:
        if diff["status"] == "진행 중" and not old["started_at"]:
            diff["started_at"] = stamp
        if diff["status"] == "완료":
            diff["completed_at"] = stamp
        elif old["completed_at"]:
            diff["completed_at"] = None
    return diff


class Cleanup(BaseModel):
    # Exact approved proposals, including the revision seen by the user.
    selected: dict[str, tuple[int, str, str]]


def ordered_tasks(db, pid):
    return db.execute(
        """SELECT t.*, c.code AS prefix FROM tasks t JOIN categories c ON t.category_id=c.id
           WHERE t.project_id=? ORDER BY c.position,t.position,t.id""", (pid,)
    )


def cleanup_plan(db, pid):
    codes = Codes(db, pid)
    rows = []
    for task in ordered_tasks(db, pid):
        tid, old, prefix = task["id"], task["code"], task["prefix"]
        key = number_key(old.strip())
        original = (tid, old) in codes.originals
        target = None
        if not key or len(key[1]) > 18 or key[1] == "0":
            reason = "외부 또는 비표준 ID 유지"
        elif codes.owners[key] - {tid}:
            reason = "충돌 · 같은 번호를 사용하는 다른 작업 또는 이력"
        elif key[0] == prefix and old == display_code(prefix, int(key[1])):
            continue
        elif task["deleted_at"] or task["archived_at"]:
            reason = "휴지통 또는 보관함 · 복원 후 정리"
        elif original:
            reason = "Markdown 원본 ID 유지"
        elif key[0] != prefix:
            reason = "카테고리 불일치"
            target = codes.allocate(prefix)
        else:
            reason = "형식 통일"
            target = display_code(prefix, int(key[1]))
        rows.append(dict(id=tid, title=task["title"], prefix=prefix, old=old,
                         target=target, reason=reason, revision=task["revision"]))
    return rows


def task_router(database, now, backups=None):
    router = APIRouter(prefix="/api/projects/{project}/tasks")
    category_routes(router, database, check_project)

    @router.post("/swap")
    def swap_tasks(project: UUID, data: Swap):
        pid = str(project)
        with database() as db:
            check_project(db, pid)
            a, b = [find(db, pid, str(key)) for key in (data.first, data.second)]
            if (
                a["category_id"] != b["category_id"]
                or a["id"] == b["id"]
                or any(t["deleted_at"] or t["archived_at"] for t in (a, b))
            ):
                raise HTTPException(
                    409, "같은 카테고리의 일반 작업만 정렬할 수 있습니다."
                )
            result = []
            for row, target in ((a, b), (b, a)):
                db.execute(
                    "UPDATE tasks SET position=?,updated_at=?,revision=revision+1 WHERE id=?",
                    (target["position"], now(), row["id"]),
                )
                result.append(
                    record(
                        db,
                        find(db, pid, row["id"]),
                        str(uuid4()),
                        "순서 변경",
                        {"position": [row["position"], target["position"]]},
                        now(),
                    )
                )
            return result

    @router.get("")
    def tasks(project: UUID):
        with database() as db:
            check_project(db, str(project))
            previous = defaultdict(set)
            for tid, code in code_history(db, str(project)):
                previous[tid].add(code)
            return [
                dict(r, previous_codes=sorted(previous[r["id"]] - {r["code"]}))
                for r in db.execute(
                    "SELECT * FROM tasks WHERE project_id=? ORDER BY position,id",
                    (str(project),),
                )
            ]

    @router.post("")
    def create(project: UUID, data: NewTask):
        pid = str(project)
        with database() as db:
            check_project(db, pid)
            return new_in_db(db, pid, data)

    def new_in_db(db, pid, data, actor="로컬 사용자", kind="필수"):
        key = str(data.id)
        if db.execute("SELECT 1 FROM tasks WHERE id=?", (key,)).fetchone():
            return find(db, pid, key)
        code = issue(db, pid, str(data.category_id))
        position = db.execute(
            "SELECT coalesce(max(position),0)+1 FROM tasks WHERE project_id=?",
            (pid,),
        ).fetchone()[0]
        stamp = now()
        db.execute(
            """INSERT INTO tasks(id,project_id,code,title,position,created_at,updated_at,category_id,kind)
                   VALUES(?,?,?,?,?,?,?,?,?)""",
            (
                key,
                pid,
                code,
                data.title,
                position,
                stamp,
                stamp,
                str(data.category_id),
                kind,
            ),
        )
        task = find(db, pid, key)
        initial = {k: [None, task[k]] for k in Fields.model_fields if task[k]}
        return record(db, task, str(uuid4()), "생성", initial, now(), actor)

    @router.put("/{key}")
    def update(project: UUID, key: UUID, request: Update):
        pid, tid = str(project), str(key)
        with database() as db:
            check_project(db, pid)
            return apply(db, pid, tid, request)

    @router.post("/batch")
    def batch(project: UUID, data: list[BatchItem]):
        pid = str(project)
        with database() as db:
            check_project(db, pid)
            rank = {t["id"]: i for i, t in enumerate(ordered_tasks(db, pid))}
            codes = Codes(db, pid)
            ordered = sorted(data, key=lambda r: rank.get(str(r.id), -1))
            return [apply(db, pid, str(row.id), row, codes=codes) for row in ordered]

    @router.get("/cleanup")
    def preview_codes(project: UUID):
        with database() as db:
            check_project(db, str(project))
            return cleanup_plan(db, str(project))

    @router.post("/cleanup")
    def clean_codes(project: UUID, data: Cleanup):
        pid = str(project)
        if not data.selected or backups is None:
            raise HTTPException(422, "변경 대상을 선택하세요.")
        with backups.lock, backups.sync.exclusive(), database() as db:
            check_project(db, pid)
            plan = {r["id"]: (r["revision"], r["old"], r["target"])
                    for r in cleanup_plan(db, pid) if r["target"]}
            if any(plan.get(k) != v for k, v in data.selected.items()):
                raise HTTPException(409, "목록이 변경되었습니다. 미리보기를 다시 여세요.")
            try:
                path, _ = backups.create("safety")
            except Exception as exc:
                raise HTTPException(409, "안전 백업 실패로 ID 정리를 중단했습니다.") from exc
            codes = Codes(db, pid)
            result = []
            for tid, (revision, _, code) in data.selected.items():
                task = find(db, pid, tid)
                fields = {k: task[k] for k in Fields.model_fields}
                fields["code"] = code
                req = Update(revision=revision, event=uuid4(), action="edit", fields=Fields(**fields))
                result.append(apply(db, pid, tid, req, codes=codes))
            return {"tasks": result, "backup": path.name}

    def apply(db, pid, tid, request, position=None, codes=None, actor="로컬 사용자"):
        old = find(db, pid, tid)
        if request.revision != old["revision"]:
            # A response may have been lost after the transaction committed.
            if db.execute(
                "SELECT 1 FROM task_events WHERE task_id=? AND sequence=? AND id=?",
                (tid, old["revision"], str(request.event)),
            ).fetchone():
                return old
            raise HTTPException(
                409, "다른 화면에서 변경했습니다. 입력을 복사한 뒤 새로고침하세요."
            )
        stamp = now()
        diff = changes_for(db, old, request, stamp, codes)
        if position is not None and position != old["position"]:
            diff["position"] = position
        if not diff:
            return old
        assignments = ",".join(f"{k}=?" for k in diff)
        db.execute(
            f"UPDATE tasks SET {assignments},updated_at=?,revision=revision+1 WHERE id=? AND project_id=?",
            (*diff.values(), stamp, tid, pid),
        )
        labels = {
            "archive": "보관",
            "unarchive": "보관 해제",
            "trash": "휴지통 이동",
            "restore": "복원",
            "edit": "상태 변경" if "status" in diff else "속성 변경",
        }
        changes = {k: [old[k], v] for k, v in diff.items()}
        return record(
            db,
            find(db, pid, tid),
            str(request.event),
            labels[request.action],
            changes,
            now(), actor,
        )

    @router.post("/order")
    def order(project: UUID, data: Order):
        pid = str(project)
        ids = list(map(str, data.ids))
        conflict = HTTPException(
            409, "목록이 변경됐습니다. 새로고침 후 다시 시도하세요."
        )
        with database() as db:
            check_project(db, pid)
            if not data.target:
                groups = {
                    r["id"]: r["position"]
                    for r in db.execute(
                        "SELECT * FROM categories WHERE project_id=?", (pid,)
                    )
                }
                if groups != data.revisions or sorted(ids) != sorted(groups):
                    raise conflict
                db.executemany(
                    "UPDATE categories SET position=? WHERE id=?", enumerate(ids, 1)
                )
                return [dict(category(db, pid, k)) for k in ids]
            target = str(data.target)
            category(db, pid, target)
            rows = {
                r["id"]: dict(r)
                for r in db.execute(
                    """SELECT * FROM tasks WHERE project_id=? AND (category_id=? OR id=?)
                AND deleted_at IS NULL AND archived_at IS NULL""",
                    (pid, target, str(data.moving)),
                )
            }
            if sorted(ids) != sorted(rows) or data.revisions != {
                k: r["revision"] for k, r in rows.items()
            }:
                raise conflict
            # Reuse the destination's position slots, leaving other groups untouched.
            result = []
            for key, pos in zip(ids, sorted(r["position"] for r in rows.values())):
                old = rows[key]
                if old["position"] == pos and old["category_id"] == target:
                    continue
                fields = {k: old[k] for k in Fields.model_fields}
                fields["category_id"] = target
                request = Update(
                    revision=old["revision"],
                    event=uuid4(),
                    action="edit",
                    fields=Fields(**fields),
                )
                result.append(apply(db, pid, key, request, pos))
            return result

    @router.get("/{key}/events")
    def history(project: UUID, key: UUID):
        with database() as db:
            find(db, str(project), str(key))
            return [
                dict(r) | {"changes": json.loads(r["changes"])}
                for r in db.execute(
                    "SELECT * FROM task_events WHERE project_id=? AND task_id=? ORDER BY sequence DESC",
                    (str(project), str(key)),
                )
            ]

    router.new_in_db = new_in_db
    router.apply_in_db = apply
    return router
