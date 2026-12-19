"""Project context, decision revisions and immutable replacement links."""

import json
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict

from tasks import check_project

TABLES = ("profiles", "decisions", "decision_tasks", "decision_events")


def migrate(db):
    db.execute("ALTER TABLE links ADD COLUMN decisions INTEGER NOT NULL DEFAULT 0")
    db.execute("""CREATE TABLE profiles(project_id TEXT PRIMARY KEY REFERENCES projects(id),
        revision INTEGER NOT NULL, content TEXT NOT NULL)""")
    db.execute("""CREATE TABLE decisions(id TEXT PRIMARY KEY,project_id TEXT NOT NULL REFERENCES projects(id),
        title TEXT NOT NULL, body TEXT NOT NULL, background TEXT NOT NULL, alternatives TEXT NOT NULL,
        reason TEXT NOT NULL, risks TEXT NOT NULL, commits TEXT NOT NULL, files TEXT NOT NULL,
        status TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL, decided_at TEXT,
        archived_at TEXT, successor TEXT, revision INTEGER NOT NULL, UNIQUE(project_id,id),
        FOREIGN KEY(project_id,successor) REFERENCES decisions(project_id,id))""")
    db.execute("""CREATE TABLE decision_tasks(project_id TEXT NOT NULL,decision_id TEXT NOT NULL,task_id TEXT NOT NULL,
        PRIMARY KEY(decision_id,task_id),FOREIGN KEY(project_id,decision_id) REFERENCES decisions(project_id,id),
        FOREIGN KEY(project_id,task_id) REFERENCES tasks(project_id,id))""")
    db.execute("""CREATE TABLE decision_events(id TEXT PRIMARY KEY,project_id TEXT NOT NULL,decision_id TEXT NOT NULL,
        sequence INTEGER NOT NULL,recorded_at TEXT NOT NULL,action TEXT NOT NULL,snapshot TEXT NOT NULL,
        UNIQUE(decision_id,sequence), FOREIGN KEY(project_id,decision_id) REFERENCES decisions(project_id,id))""")
    for table in ("decisions", "profiles"):
        for op in ("INSERT", "UPDATE"):
            db.execute(f"""CREATE TRIGGER sync_{table}_{op} AFTER {op} ON {table}
                BEGIN UPDATE links SET version=version+1 WHERE project=NEW.project_id; END""")
    db.execute("PRAGMA user_version=6")


class Profile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    intro: str = ""
    stack: str = ""
    environment: str = ""
    principles: str = ""
    resources: str = ""
    note: str = ""
    revision: int = 0


class Decision(BaseModel):
    title: str
    body: str
    background: str = ""
    alternatives: str = ""
    reason: str = ""
    risks: str = ""
    commits: str = ""
    files: str = ""
    status: Literal["검토 중", "채택", "보류", "기각", "대체됨"] = "검토 중"
    task_ids: list[UUID] = []
    revision: int = 0
    id: UUID | None = None
    replaces: UUID | None = None
    archived: bool = False


def context(db, pid):
    profile = db.execute("SELECT * FROM profiles WHERE project_id=?", (pid,)).fetchone()
    links = {}
    for r in db.execute(
        "SELECT * FROM decision_tasks WHERE project_id=? ORDER BY rowid", (pid,)
    ):
        links.setdefault(r["decision_id"], []).append(r["task_id"])
    rows = [
        dict(r, task_ids=links.get(r["id"], []))
        for r in db.execute(
            "SELECT * FROM decisions WHERE project_id=? ORDER BY updated_at DESC,id",
            (pid,),
        )
    ]
    return {
        "profile": dict(json.loads(profile["content"]), revision=profile["revision"])
        if profile
        else Profile().model_dump(),
        "rows": rows,
    }


def ensure(ok, message="다른 화면에서 변경했습니다. 다시 열어 확인하세요."):
    if not ok:
        raise HTTPException(409, message)


def persist(db, row, action):
    tasks = row["task_ids"]
    fields = {k: v for k, v in row.items() if k != "task_ids"}
    keys = list(fields)
    db.execute(
        f"""INSERT INTO decisions({",".join(keys)}) VALUES({",".join("?" for _ in keys)})
        ON CONFLICT(id) DO UPDATE SET {",".join(k + "=excluded." + k for k in keys)}""",
        tuple(fields.values()),
    )
    pid, key = row["project_id"], row["id"]
    db.execute("DELETE FROM decision_tasks WHERE decision_id=?", (key,))
    db.executemany(
        "INSERT INTO decision_tasks VALUES(?,?,?)", [(pid, key, t) for t in tasks]
    )
    db.execute(
        "INSERT INTO decision_events VALUES(?,?,?,?,?,?,?)",
        (
            str(uuid4()),
            pid,
            key,
            row["revision"],
            row["updated_at"],
            action,
            json.dumps(row, ensure_ascii=False),
        ),
    )


def save(db, pid, form, stamp, *, new_id=None):
    rows = {r["id"]: r for r in context(db, pid)["rows"]}
    key = str(form.id or new_id or uuid4())
    old = rows.get(key)
    ensure(
        (old and old["revision"] == form.revision)
        or (not form.id and form.revision == 0)
    )
    ensure(form.title.strip() and form.body.strip(), "제목과 결정 내용을 입력하세요.")
    ensure(
        bool(old and old["successor"]) == (form.status == "대체됨"),
        "대체 관계를 확인하세요.",
    )
    ids = list(dict.fromkeys(map(str, form.task_ids)))
    ensure(
        set(ids)
        <= {
            r[0] for r in db.execute("SELECT id FROM tasks WHERE project_id=?", (pid,))
        },
        "연결할 작업을 확인하세요.",
    )
    prior = rows.get(str(form.replaces))
    if form.replaces:
        ensure(
            prior
            and prior["id"] != key
            and not prior["successor"]
            and not prior["archived_at"]
            and not form.archived
            and form.status == "채택",
            "다른 활성 결정을 선택하고 새 결정을 채택하세요.",
        )
    action = "수정" if old else "생성"
    row = dict(
        old
        or dict(
            id=key,
            project_id=pid,
            created_at=stamp,
            decided_at=None,
            archived_at=None,
            successor=None,
        )
    )
    if form.archived != bool(row["archived_at"]):
        row["archived_at"] = stamp if form.archived else None
        action = "보관" if form.archived else "복원"
    if form.status in ("채택", "기각") and form.status != row.get("status"):
        row["decided_at"] = stamp
    row.update(
        form.model_dump(exclude={"id", "task_ids", "revision", "replaces", "archived"}),
        task_ids=ids,
    )
    if row != old or prior:
        row.update(revision=form.revision + 1, updated_at=stamp)
        persist(db, row, "대체 결정 채택" if prior else action)
    if prior:
        prior.update(
            successor=key,
            status="대체됨",
            updated_at=stamp,
            revision=prior["revision"] + 1,
        )
        persist(db, prior, "대체됨")
    return key


def router(database, now):
    api = APIRouter(prefix="/api/projects/{pid}/context")

    @api.get("")
    def get(pid: UUID):
        with database() as db:
            check_project(db, str(pid))
            return context(db, str(pid))

    @api.put("/profile")
    def profile(pid: UUID, form: Profile):
        with database() as db:
            check_project(db, str(pid))
            ensure(context(db, str(pid))["profile"]["revision"] == form.revision)
            db.execute(
                "INSERT OR REPLACE INTO profiles VALUES(?,?,?)",
                (
                    str(pid),
                    form.revision + 1,
                    form.model_dump_json(exclude={"revision"}),
                ),
            )

    @api.post("/decision")
    def edit(pid: UUID, form: Decision):
        with database() as db:
            check_project(db, str(pid))
            return save(db, str(pid), form, now())

    @api.post("/records")
    def records(pid: UUID, body: dict):
        from records import exchange
        with database() as db:
            return exchange(db, str(pid), body, now)

    @api.get("/{key}/events")
    def history(pid: UUID, key: UUID):
        with database() as db:
            return [
                dict(r, snapshot=json.loads(r["snapshot"]))
                for r in db.execute(
                    "SELECT * FROM decision_events WHERE project_id=? AND decision_id=? ORDER BY sequence DESC",
                    (str(pid), str(key)),
                )
            ]

    return api


def validate_context(data, tasks):
    def valid(condition):
        if not condition:
            raise ValueError("결정 이력 또는 연결 관계가 올바르지 않습니다.")

    valid(len(data["profiles"]) <= 1)
    for p in data["profiles"]:
        Profile.model_validate_json(p["content"])
    rows = {r["id"]: r for r in data["decisions"]}
    for r in rows.values():
        Decision.model_validate(r)
        valid(
            r["title"].strip()
            and r["body"].strip()
            and (r["status"] == "대체됨") == bool(r["successor"])
        )
        seen = {r["id"]}
        key = r["successor"]
        while key:
            valid(key in rows and key not in seen)
            seen.add(key)
            key = rows[key]["successor"]
    for link in data["decision_tasks"]:
        valid(link["decision_id"] in rows and link["task_id"] in tasks)
    counts = {}
    for e in data["decision_events"]:
        key = e["decision_id"]
        snap = json.loads(e["snapshot"])
        valid(
            key in rows
            and 1 <= e["sequence"] <= rows[key]["revision"]
            and snap["id"] == key
            and snap["project_id"] == e["project_id"]
            and snap["revision"] == e["sequence"]
            and set(snap["task_ids"]) <= tasks.keys()
            and (not snap["successor"] or snap["successor"] in rows)
        )
        if e["sequence"] == rows[key]["revision"]:
            valid(all(snap[k] == v for k, v in rows[key].items()))
            valid(
                set(snap["task_ids"])
                == {
                    r["task_id"]
                    for r in data["decision_tasks"]
                    if r["decision_id"] == key
                }
            )
        counts[key] = counts.get(key, 0) + 1
    for key, r in rows.items():
        valid(counts.get(key) == r["revision"])


def remap_snapshot(row, keys):
    snap = json.loads(row["snapshot"])
    for k in ("project_id", "id", "successor"):
        if snap[k]:
            snap[k] = keys[snap[k]]
    snap["task_ids"] = [keys[k] for k in snap["task_ids"]]
    row["snapshot"] = json.dumps(snap, ensure_ascii=False)
