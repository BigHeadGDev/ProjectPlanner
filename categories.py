import json
import re
from uuid import UUID, uuid4

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field


def fallback_code(used):
    index = 0
    while True:
        suffix = ""
        n = index
        while n:
            n, digit = divmod(n - 1, 26)
            suffix = chr(65 + digit) + suffix
        code = "CAT" + suffix
        if code not in used:
            return code
        index += 1


def migrate_categories(db):
    db.execute("""CREATE TABLE categories(
        id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(id),
        name TEXT NOT NULL, code TEXT NOT NULL, position INTEGER NOT NULL,
        next_number INTEGER NOT NULL DEFAULT 1, UNIQUE(project_id,code))""")
    db.execute("ALTER TABLE tasks RENAME COLUMN category TO legacy_category")
    db.execute(
        "ALTER TABLE tasks ADD COLUMN category_id TEXT REFERENCES categories(id)"
    )
    db.execute("CREATE INDEX by_category ON tasks(project_id,category_id,position)")
    for (pid,) in db.execute("SELECT id FROM projects"):
        groups = db.execute(
            """SELECT legacy_category FROM tasks WHERE project_id=?
              GROUP BY legacy_category ORDER BY min(position),legacy_category""",
            (pid,),
        ).fetchall()
        used = set()
        for n, (name,) in enumerate(groups, 1):
            codes = db.execute(
                "SELECT code FROM tasks WHERE project_id=? AND legacy_category=? ORDER BY position",
                (pid, name),
            )
            prefix = next(
                (
                    m[1].upper()
                    for (code,) in codes
                    if (m := re.fullmatch(r"([a-zA-Z]+)-[0-9]+", code))
                ),
                None,
            )
            code = prefix if prefix and prefix not in used else fallback_code(used)
            used.add(code)
            key = str(uuid4())
            db.execute(
                "INSERT INTO categories(id,project_id,name,code,position) VALUES(?,?,?,?,?)",
                (key, pid, name if name.strip() else "미분류", code, n),
            )
            db.execute(
                "UPDATE tasks SET category_id=? WHERE project_id=? AND legacy_category=?",
                (key, pid, name),
            )
        reserve_existing(db, pid)
    db.execute("PRAGMA user_version=3")


def reserve_existing(db, pid):
    # Account for old task codes even when their prefix is registered later.
    for (code,) in db.execute("SELECT code FROM tasks WHERE project_id=?", (pid,)):
        reserve(db, pid, code)
    for (changes,) in db.execute(
        "SELECT changes FROM task_events WHERE project_id=? AND changes LIKE '%\"code\"%'",
        (pid,),
    ):
        for value in json.loads(changes).get("code", []):
            if value:
                reserve(db, pid, value)


def number_key(code):
    match = re.fullmatch(r"([A-Za-z]+)[-_]?([0-9]+)", code)
    if match:
        return match[1].upper(), match[2].lstrip("0") or "0"


def reserve(db, pid, code):
    key = number_key(code)
    if key and len(key[1]) <= 18:
        db.execute(
            "UPDATE categories SET next_number=max(next_number,?) WHERE project_id=? AND code=?",
            (int(key[1]) + 1, pid, key[0]),
        )


def category(db, pid, key):
    row = db.execute(
        "SELECT * FROM categories WHERE project_id=? AND id=?", (pid, key)
    ).fetchone()
    if not row:
        raise HTTPException(404, "카테고리를 찾을 수 없습니다.")
    return dict(row)


def issue(db, pid, key):
    group = category(db, pid, key)
    number = group["next_number"]
    while True:
        code = f"{group['code']}-{number:02d}"
        number += 1
        if not db.execute(
            "SELECT 1 FROM tasks WHERE project_id=? AND code=?", (pid, code)
        ).fetchone():
            db.execute("UPDATE categories SET next_number=? WHERE id=?", (number, key))
            return code


class Rename(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=120)


class NewCategory(Rename):
    code: str = Field(pattern=r"^[A-Za-z]+$")


class Swap(BaseModel):
    first: UUID
    second: UUID


def category_routes(router, database, check_project):
    @router.get("/categories")
    def groups(project: UUID):
        with database() as db:
            check_project(db, str(project))
            return [
                dict(r)
                for r in db.execute(
                    "SELECT * FROM categories WHERE project_id=? ORDER BY position",
                    (str(project),),
                )
            ]

    @router.post("/categories")
    def create_group(project: UUID, data: NewCategory):
        pid, key, code = str(project), str(uuid4()), data.code.upper()
        with database() as db:
            check_project(db, pid)
            if db.execute(
                "SELECT 1 FROM categories WHERE project_id=? AND code=?", (pid, code)
            ).fetchone():
                raise HTTPException(409, "이미 사용 중인 카테고리 코드입니다.")
            db.execute(
                """INSERT INTO categories(id,project_id,name,code,position)
                       SELECT ?,?,?,?,coalesce(max(position),0)+1 FROM categories WHERE project_id=?""",
                (key, pid, data.name, code, pid),
            )
            reserve_existing(db, pid)
            for (source_code,) in db.execute(
                "SELECT source_code FROM import_items WHERE project_id=? AND source_code IS NOT NULL",
                (pid,),
            ):
                reserve(db, pid, source_code)
            return category(db, pid, key)

    @router.put("/categories/{key}")
    def rename_group(project: UUID, key: UUID, data: Rename):
        with database() as db:
            check_project(db, str(project))
            db.execute(
                "UPDATE categories SET name=? WHERE project_id=? AND id=?",
                (data.name, str(project), str(key)),
            )
            return category(db, str(project), str(key))

    @router.post("/categories/swap")
    def swap_groups(project: UUID, data: Swap):
        with database() as db:
            pid = str(project)
            check_project(db, pid)
            a, b = [category(db, pid, str(key)) for key in (data.first, data.second)]
            db.executemany(
                "UPDATE categories SET position=? WHERE id=?",
                [(a["position"], b["id"]), (b["position"], a["id"])],
            )
            return [category(db, pid, row["id"]) for row in (a, b)]
