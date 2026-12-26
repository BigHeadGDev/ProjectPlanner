"""Project-local request queue. Only the Planner UI can approve stored proposals."""

import json
import logging
import time
import sqlite3
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from sync_files import atomic, current, digest, safe
from tasks import Fields, NewTask, Update, check_project, find


log = logging.getLogger("planner.exchange")


def migrate(db):
    db.execute("""CREATE TABLE inbox(
        project TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
        id TEXT NOT NULL, payload TEXT NOT NULL, state TEXT NOT NULL,
        reason TEXT NOT NULL, stamp TEXT NOT NULL, delivery INTEGER DEFAULT 1, review_revision INTEGER,
        PRIMARY KEY(project,id))""")
    db.execute("ALTER TABLE links ADD COLUMN exchange INTEGER NOT NULL DEFAULT 0")
    db.execute("PRAGMA user_version=8")


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    schema_version: Literal[1]
    project_id: UUID
    request_id: UUID
    task_id: UUID
    actor: str = Field(min_length=1, max_length=80, pattern=r"^[^\r\n]+$")
    room: str = Field(min_length=1, max_length=100, pattern=r"^[^\r\n]+$")
    action: Literal[
        "create_task",
        "update_status",
        "update_priority",
        "append_note",
        "add_verification",
    ]
    expected_revision: int | None = Field(default=None, ge=1, strict=True)
    category_id: UUID | None = None
    title: str = Field(default="", max_length=250)
    status: Literal["진행 중", "검토 중", "완료"] | None = None
    priority: Literal["긴급", "높음", "보통", "낮음"] | None = None
    summary: str = Field(default="", max_length=4000)
    verification: list[str] = Field(default_factory=list, max_length=50)


class Decision(BaseModel):
    action: Literal["enable", "disable", "refresh", "approve", "reject", "retry"]
    request_id: UUID | None = None
    request_ids: list[UUID] = Field(default_factory=list, max_length=100)
    revision: int | None = None


class Exchange:
    def __init__(self, database, sync, now, create, apply):
        self.database, self.sync, self.now = database, sync, now
        self.create, self.apply = create, apply
        self.errors = {}
        self.notices = {}
        self.delivery_errors = set()
        self.router = APIRouter(prefix="/api/projects/{project}/exchange")
        self.router.get("")(self.status)
        self.router.post("")(self.command)

    def status(self, project: UUID):
        pid = str(project)
        with self.database() as db:
            link = db.execute(
                "SELECT exchange FROM links WHERE project=? AND kind='ai'", (pid,)
            ).fetchone()
            rows = db.execute(
                """SELECT id,payload,state,reason,stamp FROM inbox WHERE project=?
               AND (state IN ('pending','conflict','failed') OR id IN
               (SELECT id FROM inbox WHERE project=? AND state IN ('applied','rejected') ORDER BY stamp DESC LIMIT 100))
               ORDER BY stamp DESC""",
                (pid, pid),
            ).fetchall()
            invalid = [self.errors[pid]] if pid in self.errors else []
            # The conflicts directory is an archive, not a queue of active alerts.
            notice = self.notices.get(pid) if link and link[0] else None
            if link and link[0] and any(k == pid for k, _ in self.delivery_errors.copy()):
                invalid.append("일부 처리 결과를 기록하지 못했습니다. results 폴더를 확인하세요.")

            def describe(row):
                result = dict(row)
                q = result["payload"] = json.loads(row["payload"])
                field = {"update_status": "status", "update_priority": "priority"}.get(
                    q["action"]
                )
                if field and row["state"] == "applied":
                    rev = row["reason"].rpartition(" · revision ")[2]
                    event = db.execute(
                        "SELECT changes FROM task_events WHERE project_id=? AND task_id=? AND sequence=?",
                        (pid, q["task_id"], rev),
                    ).fetchone()
                    if event:
                        result["before"] = json.loads(event[0]).get(field, [q[field]])[
                            0
                        ]
                return result

            return {
                "invalid": invalid,
                "notice": notice,
                "enabled": bool(link and link[0]),
                "connected": bool(link),
                "rows": [describe(r) for r in rows],
            }

    def command(self, project: UUID, body: Decision):
        pid = str(project)
        with self.sync.exclusive():
            with self.database() as db:
                check_project(db, pid)
                link = db.execute(
                    "SELECT * FROM links WHERE project=? AND kind='ai'", (pid,)
                ).fetchone()
                if not link:
                    raise HTTPException(409, "AI 열람 폴더를 먼저 연결하세요.")
                if body.action in ("enable", "disable"):
                    db.execute(
                        "UPDATE links SET exchange=? WHERE project=? AND kind='ai'",
                        (body.action == "enable", pid),
                    )
                    return {"ok": True}
                if not link["exchange"]:
                    raise HTTPException(409, "연동이 꺼져 있습니다.")
                if body.request_ids and (
                    body.action not in ("approve", "reject") or body.request_id
                ):
                    raise HTTPException(
                        422, "승인 또는 거절만 일괄 처리할 수 있습니다."
                    )
                ids = body.request_ids or [body.request_id]
                for rid in dict.fromkeys(ids) if body.action != "refresh" else ():
                    row = db.execute(
                        "SELECT * FROM inbox WHERE project=? AND id=?",
                        (pid, str(rid)),
                    ).fetchone()
                    if not row or row["state"] not in ("pending", "failed", "conflict"):
                        raise HTTPException(409, "처리할 수 없는 요청입니다.")
                    if body.request_ids and row["state"] != "pending":
                        raise HTTPException(409, "승인 대기 목록이 변경됐습니다.")
                    req = Request.model_validate_json(row["payload"])
                    if body.action == "reject":
                        state, reason = "rejected", "사용자 거절"
                    else:
                        if (body.action == "approve") != (row["state"] == "pending"):
                            raise HTTPException(409, "요청 상태를 다시 확인하세요.")
                        state, reason = self.process(
                            db,
                            req,
                            body.action == "approve",
                            row["review_revision"]
                            if body.action == "approve"
                            else body.revision,
                        )
                    db.execute(
                        "UPDATE inbox SET state=?,reason=?,stamp=?,delivery=1,review_revision=? WHERE project=? AND id=?",
                        (state, reason, self.now(), body.revision, pid, row["id"]),
                    )
            self.scan(link)
        return {"ok": True}

    def process(self, db, q, approved=False, revision=None):
        pid, tid = str(q.project_id), str(q.task_id)
        actor = f"Codex · {q.actor} / {q.room}"
        db.execute("SAVEPOINT incoming")
        try:
            if q.action == "create_task":
                if not q.title or not q.category_id:
                    raise ValueError("제목과 카테고리 필요")
                if db.execute("SELECT 1 FROM tasks WHERE id=?", (tid,)).fetchone():
                    raise ValueError("이미 사용한 작업 UUID")
                if not approved:
                    return "pending", "등록 승인 대기"
                task = self.create(
                    db,
                    pid,
                    NewTask(id=q.task_id, title=q.title, category_id=q.category_id),
                    actor,
                    kind="후보",
                )
            else:
                old = find(db, pid, tid)
                if old["deleted_at"] or old["archived_at"]:
                    raise ValueError("비활성 작업")
                if not q.expected_revision:
                    raise ValueError("revision 필요")
                if old["revision"] != (
                    revision if revision is not None else q.expected_revision
                ):
                    raise HTTPException(409, "현재 revision " + str(old["revision"]))
                fields = {k: old[k] for k in Fields.model_fields}
                if q.action == "update_status":
                    if not q.status:
                        raise ValueError("상태 필요")
                    fields["status"] = q.status
                elif q.action == "update_priority":
                    if not q.priority:
                        raise ValueError("중요도 필요")
                    fields["priority"] = q.priority
                else:
                    verify = q.action == "add_verification"
                    content = "\n".join([q.summary, *q.verification]).strip()
                    if not content:
                        raise ValueError("내용 필요")
                    fields["memo"] = (
                        old["memo"]
                        + "\n\n["
                        + ("검증" if verify else "메모")
                        + f" · {q.room}]\n"
                        + content
                    ).strip()
                if not approved and (
                    q.action == "update_priority"
                    or q.action == "update_status"
                    and (
                        q.status == "완료" or old["status"] in ("완료", "취소", "보류")
                    )
                ):
                    return "pending", "변경 승인 대기"
                task = self.apply(
                    db,
                    pid,
                    tid,
                    Update(
                        revision=old["revision"],
                        event=uuid4(),
                        action="edit",
                        fields=Fields(**fields),
                    ),
                    actor=actor,
                )
            return "applied", f"{task['code']} · revision {task['revision']}"
        except (ValueError, HTTPException, sqlite3.IntegrityError) as e:
            db.execute("ROLLBACK TO incoming")
            return (
                "conflict" if getattr(e, "status_code", 0) == 409 else "failed"
            ), str(getattr(e, "detail", e))[:300]
        finally:
            db.execute("RELEASE incoming")

    def cycle(self):
        with self.database() as db:
            links = db.execute("""SELECT l.* FROM links l JOIN projects p ON p.id=l.project
                LEFT JOIN project_state s ON s.project_id=p.id WHERE l.exchange AND l.kind='ai'
                AND p.archived_at IS NULL AND s.deleted_at IS NULL""").fetchall()
        for link in links:
            if self.sync.stop.is_set():
                return
            try:
                self.scan(link)
            except (OSError, ValueError, sqlite3.Error, HTTPException) as e:
                if link["project"] not in self.errors:
                    log.exception("Request scan failed: %s", link["project"])
                self.errors[link["project"]] = "요청 폴더와 연결 상태를 확인하세요."
            else:
                self.errors.pop(link["project"], None)

    def scan(self, link):
        pid = link["project"]
        base = self.sync.folder(link)
        identity = safe(base / "tasks.json")
        if identity.exists() and any(
            (safe(base / "exchange") / "inbox").glob("*.json")
        ):
            doc = json.loads(identity.read_bytes())
            if (
                not isinstance(doc, dict)
                or not isinstance(doc.get("project"), dict)
                or doc["project"].get("id") != pid
            ):
                raise ValueError("프로젝트 식별 불일치")
        folder = safe(base / "exchange")
        for name in ("inbox", "results", "processed", "conflicts"):
            safe(folder / name).mkdir(parents=True, exist_ok=True)
        handled = 0
        for path in sorted((folder / "inbox").glob("*.json")):
            if self.sync.stop.is_set() or handled >= 50:
                break
            stamp = None
            try:
                if path.is_symlink() or path.is_junction() or not path.is_file():
                    continue
                safe(path)
                stamp = path.stat()
                if stamp.st_size > 65536:
                    raise ValueError("64 KiB 한도")
                raw = path.read_bytes()
                q = Request.model_validate_json(raw.decode("utf-8-sig"))
                rid = str(q.request_id)
                if str(q.project_id) != pid or path.name != rid + ".json":
                    raise ValueError("프로젝트 또는 파일명 불일치")
                payload = q.model_dump_json()
                with self.database() as db:
                    check_project(db, pid)
                    row = db.execute(
                        "SELECT payload FROM inbox WHERE project=? AND id=?", (pid, rid)
                    ).fetchone()
                    if row:
                        if payload != row[0]:
                            raise ValueError("UUID 재사용")
                        db.execute(
                            "UPDATE inbox SET delivery=1 WHERE project=? AND id=?",
                            (pid, rid),
                        )
                    else:
                        state, reason = self.process(db, q)
                        db.execute(
                            "INSERT INTO inbox VALUES(?,?,?,?,?,?,1,NULL)",
                            (pid, rid, payload, state, reason, self.now()),
                        )
                if current(path) == digest(raw):
                    dest = folder / "processed" / path.name
                    if dest.exists():
                        dest = dest.with_name(rid + "-" + uuid4().hex + ".json")
                    path.rename(dest)
                handled += 1
            except OSError:
                # A producer may still hold the file. Retry without blocking later IDs.
                continue
            except ValueError as exc:
                if stamp is None:
                    continue
                # Allow interrupted direct writers one more scan before isolation.
                if (isinstance(exc, ValidationError) and exc.errors()[0]["type"] == "json_invalid"
                        and 0 <= time.time() - stamp.st_mtime < 2):
                    continue
                try:
                    now = safe(path).stat()
                    if (stamp.st_ino, stamp.st_size, stamp.st_mtime_ns) != (
                        now.st_ino, now.st_size, now.st_mtime_ns
                    ):
                        continue
                    token = uuid4().hex
                    dest = folder / "conflicts" / (token + ".json")
                    path.rename(dest)
                    reason = "요청 형식 또는 식별자가 올바르지 않습니다."
                    if isinstance(exc, ValidationError):
                        details = exc.errors(include_input=False, include_url=False, include_context=False)
                        if any(e["loc"] == ("request_id",) and e["type"] == "missing" for e in details):
                            reason = "요청 ID가 없습니다."
                    else:
                        details = str(exc)
                    log.warning("Quarantined %r as %s: %s", path.name, token, details)
                    self.notices[pid] = {
                        "key": token,
                        "message": reason + " 원본을 conflicts에 보관했습니다.",
                    }
                    atomic(dest.with_suffix(".txt"), (path.name + " " + reason).encode(), None)
                except (OSError, ValueError):
                    log.exception("Cannot isolate or annotate request %r", path.name)
        if self.sync.stop.is_set():
            return
        with self.database() as db:
            for row in db.execute(
                "SELECT * FROM inbox WHERE project=? AND delivery=1", (pid,)
            ).fetchall():
                try:
                    path = safe(folder / "results" / (row["id"] + ".json"))
                    out = {k: row[k] for k in ("project", "id", "state", "reason", "stamp")}
                    out["task_id"] = json.loads(row["payload"])["task_id"]
                    atomic(
                        path, json.dumps(out, ensure_ascii=False).encode(), current(path)
                    )
                    db.execute(
                        "UPDATE inbox SET delivery=0 WHERE project=? AND id=?",
                        (pid, row["id"]),
                    )
                    self.delivery_errors.discard((pid, row["id"]))
                except (OSError, ValueError):
                    item = (pid, row["id"])
                    if item not in self.delivery_errors:
                        log.exception("Cannot deliver request %s", row["id"])
                        self.delivery_errors.add(item)
                    continue
