import json
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator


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
    category: str
    tags: str
    milestone: str


class Update(BaseModel):
    revision: int = Field(ge=1)
    event: UUID
    action: Literal["edit", "archive", "unarchive", "trash", "restore"]
    fields: Fields | None = None


def find(db, project, key):
    row = db.execute(
        "SELECT * FROM tasks WHERE project_id=? AND id=?", (project, key)
    ).fetchone()
    if not row:
        raise HTTPException(404, "작업을 찾을 수 없습니다.")
    return dict(row)


def record(db, task, event, action, changes, recorded):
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
            "로컬 사용자",
            action,
            json.dumps(changes, ensure_ascii=False),
        ),
    )
    return task


def check_project(db, project):
    if not db.execute(
        "SELECT 1 FROM projects WHERE id=? AND archived_at IS NULL", (project,)
    ).fetchone():
        raise HTTPException(404, "활성 프로젝트를 찾을 수 없습니다.")


def changes_for(db, old, request, stamp):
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
    if not fields["title"].strip() or not fields["code"].strip():
        raise HTTPException(422, "작업 ID와 제목을 입력하세요.")
    fields["code"] = fields["code"].strip()
    if db.execute(
        "SELECT 1 FROM tasks WHERE project_id=? AND code=? AND id<>?",
        (old["project_id"], fields["code"], old["id"]),
    ).fetchone():
        raise HTTPException(422, "이미 사용 중인 작업 ID입니다.")
    diff = {k: v for k, v in fields.items() if v != old[k]}
    if "status" in diff:
        if diff["status"] == "진행 중" and not old["started_at"]:
            diff["started_at"] = stamp
        if diff["status"] == "완료":
            diff["completed_at"] = stamp
        elif old["completed_at"]:
            diff["completed_at"] = None
    return diff


def task_router(database, now):
    router = APIRouter(prefix="/api/projects/{project}/tasks")

    @router.get("")
    def tasks(project: UUID):
        with database() as db:
            check_project(db, str(project))
            return [
                dict(r)
                for r in db.execute(
                    "SELECT * FROM tasks WHERE project_id=? ORDER BY position,id",
                    (str(project),),
                )
            ]

    @router.post("")
    def create(project: UUID, data: NewTask):
        pid, key = str(project), str(data.id)
        with database() as db:
            check_project(db, pid)
            if db.execute("SELECT 1 FROM tasks WHERE id=?", (key,)).fetchone():
                return find(db, pid, key)
            number = db.execute(
                "SELECT COUNT(*)+1 FROM tasks WHERE project_id=?", (pid,)
            ).fetchone()[0]
            position = number
            while db.execute(
                "SELECT 1 FROM tasks WHERE project_id=? AND code=?", (pid, str(number))
            ).fetchone():
                number += 1
            stamp = now()
            db.execute(
                """INSERT INTO tasks(id,project_id,code,title,position,created_at,updated_at)
                       VALUES(?,?,?,?,?,?,?)""",
                (key, pid, str(number), data.title, position, stamp, stamp),
            )
            task = find(db, pid, key)
            initial = {k: [None, task[k]] for k in Fields.model_fields if task[k]}
            return record(db, task, str(uuid4()), "생성", initial, now())

    @router.put("/{key}")
    def update(project: UUID, key: UUID, request: Update):
        pid, tid = str(project), str(key)
        with database() as db:
            check_project(db, pid)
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
            diff = changes_for(db, old, request, stamp)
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
                now(),
            )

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

    return router
