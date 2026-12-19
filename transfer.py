"""Versioned, portable project data. External connections never participate."""

import json
import re
from collections import Counter
from datetime import datetime
from hashlib import sha256
from uuid import UUID, uuid4

import decisions
from tasks import Fields

TABLES = (
    "projects",
    "categories",
    "tasks",
    "task_events",
    "imports",
    "import_items",
) + decisions.TABLES
FORMAT = "project-planner.project"


def require(ok, message="파일 형식 또는 참조 관계가 올바르지 않습니다."):
    if not ok:
        raise ValueError(message)


def dump(db, pid):
    data = {"format": FORMAT, "version": 2}
    for table in TABLES:
        col = "id" if table == "projects" else "project_id"
        data[table] = [
            dict(r)
            for r in db.execute(
                f"SELECT * FROM {table} WHERE {col}=? ORDER BY rowid", (pid,)
            )
        ]
    require(len(data["projects"]) == 1, "프로젝트를 찾을 수 없습니다.")
    return data


def validate(db, data):
    require(
        data["format"] == FORMAT
        and type(data["version"]) is int
        and data["version"] in (1, 2),
        "지원하지 않는 프로젝트 이전 형식입니다.",
    )
    if data["version"] == 1:
        for table in decisions.TABLES:
            require(table not in data)
            data[table] = []
        data["version"] = 2
    require(len(data["projects"]) == 1)
    pid = data["projects"][0]["id"]
    ids = set()
    for table in TABLES:
        schema = {r[1]: r for r in db.execute(f"PRAGMA table_info({table})")}
        require(isinstance(data[table], list))
        for row in data[table]:
            require(row.keys() == schema.keys())
            if table != "projects":
                require(row["project_id"] == pid)
            if "id" in row:
                uid = row["id"]
                require(
                    isinstance(uid, str) and str(UUID(uid)) == uid and uid not in ids,
                    "UUID 중복 또는 오류",
                )
                ids.add(uid)
            for k, v in row.items():
                if v is None:
                    require(not schema[k][3])
                    continue
                require(type(v) is (int if schema[k][2] == "INTEGER" else str))
                if k.endswith("_at"):
                    datetime.fromisoformat(v)
                if k in ("mapping", "changes", "date_sources", "original", "mapped"):
                    require(isinstance(json.loads(v), dict))
            if table in ("categories", "tasks", "projects"):
                require(row.get("title", row.get("name", "")).strip())
            if table == "categories":
                require(re.fullmatch("[A-Z]+", row["code"]) and row["next_number"] > 0)
            if table == "tasks":
                Fields(**{k: row[k] for k in Fields.model_fields})
                require(row["code"].strip() and row["revision"] >= 1)
            if table == "imports":
                require(sha256(row["source"].encode()).hexdigest() == row["digest"])
    groups = {r["id"] for r in data["categories"]}
    tasks = {t["id"]: t for t in data["tasks"]}
    batches = {i["id"] for i in data["imports"]}
    for t in tasks.values():
        require(t["category_id"] in groups)
        seen = set()
        node = t
        while node["parent_id"] is not None:
            key = node["parent_id"]
            require(key in tasks and key not in seen, "상위 작업 누락 또는 순환")
            seen.add(key)
            node = tasks[key]
    for e in data["task_events"]:
        require(
            all(
                isinstance(pair, list) and len(pair) == 2
                for pair in json.loads(e["changes"]).values()
            ),
            "이력 데이터 오류",
        )
        require(
            e["task_id"] in tasks
            and 1 <= e["sequence"] <= tasks[e["task_id"]]["revision"]
        )
    for i in data["import_items"]:
        require(
            i["batch"] in batches and (i["task_id"] is None or i["task_id"] in tasks)
        )
    for table in ("tasks", "categories"):
        codes = Counter(r["code"] for r in data[table])
        require(all(n == 1 for n in codes.values()), "표시 ID 또는 카테고리 코드 중복")
    decisions.validate_context(data, tasks)
    return pid


def clone(data):
    keys = {
        row["id"]: str(uuid4())
        for table in TABLES
        for row in data[table]
        if "id" in row
    }
    for table in TABLES:
        for row in data[table]:
            for k in (
                "id",
                "project_id",
                "category_id",
                "task_id",
                "parent_id",
                "batch",
                "decision_id",
                "successor",
            ):
                if row.get(k):
                    row[k] = keys[row[k]]
            if table == "decision_events":
                decisions.remap_snapshot(row, keys)
            for field in ("mapping", "mapped", "changes"):
                if field not in row:
                    continue
                obj = json.loads(row[field])
                if field == "mapping":
                    for choice in obj.get("choices", {}).values():
                        if choice.get("link") in keys:
                            choice["link"] = keys[choice["link"]]
                for k in ("category_id", "parent_id"):
                    if field == "changes" and k in obj:
                        obj[k] = [keys.get(v, v) for v in obj[k]]
                    if field == "mapped" and k in obj.get("fields", {}):
                        obj["fields"][k] = keys.get(obj["fields"][k], obj["fields"][k])
                row[field] = json.dumps(obj, ensure_ascii=False, sort_keys=True)
    project = data["projects"][0]
    project.update(name=project["name"][:74] + " (복사본)", archived_at=None)


def insert(db, data, copy=False):
    pid = validate(db, data)
    if copy:
        clone(data)
        pid = data["projects"][0]["id"]
    require(
        not db.execute("SELECT 1 FROM projects WHERE id=?", (pid,)).fetchone(),
        "이미 있는 프로젝트 UUID입니다. 복사본을 선택하세요.",
    )
    if not db.in_transaction:db.execute("BEGIN")
    db.execute("PRAGMA defer_foreign_keys=ON")
    for table in TABLES:
        cols = [r[1] for r in db.execute(f"PRAGMA table_info({table})")]
        db.executemany(
            f"INSERT INTO {table} VALUES({','.join('?' for _ in cols)})",
            ([r[k] for k in cols] for r in data[table]),
        )
    require(not db.execute("PRAGMA foreign_key_check").fetchone())
    return pid


def escape(text):
    return "".join(
        "<br>"
        if c == "\n"
        else f"&#{ord(c)};"
        if c in "\\|&<>*_~[]#" + chr(96) + "\t\r"
        else c
        for c in text
    )


def markdown(data, options):
    groups = sorted(data["categories"], key=lambda g: g["position"])
    tasks = sorted(data["tasks"], key=lambda t: t["position"])
    codes = {t["id"]: t["code"] for t in tasks}
    lines = [
        "<!-- ProjectPlanner table v1 -->",
        "# 로드맵 · " + escape(data["projects"][0]["name"]),
    ]
    columns = {
        "code": "ID",
        "title": "작업",
        "status": "상태",
        "parent": "상위 ID",
        "kind": "작업 성격",
        "priority": "중요도",
        "archive": "보관",
    }
    for field, label in [
        ("description", "설명"),
        ("criteria", "완료 기준"),
        ("memo", "메모"),
    ]:
        if options.get(field):
            columns[field] = label

    def line(values):
        return "| " + " | ".join(map(escape, values)) + " |"

    ids = set(options.get("ids", []))
    count = 0
    for g in groups:
        rows = []
        for t in tasks:
            if (
                t["category_id"] != g["id"]
                or t["deleted_at"]
                or (t["archived_at"] and not options.get("archive"))
            ):
                continue
            scope = options.get("scope", "all")
            if scope in ("selected", "results") and t["id"] not in ids:
                continue
            if scope == "categories" and g["id"] not in ids:
                continue
            if scope in ("done", "open") and (t["status"] == "완료") != (
                scope == "done"
            ):
                continue
            t = dict(
                t,
                parent=codes.get(t["parent_id"], ""),
                archive="보관" if t["archived_at"] else "",
            )
            if options.get("simple"):
                parts = [
                    t["status"],
                    t["archive"],
                    "상위 " + t["parent"] if t["parent"] else "",
                ]
                text = (
                    "- ["
                    + ("x" if t["status"] == "완료" else " ")
                    + "] "
                    + escape(
                        t["code"]
                        + " "
                        + t["title"]
                        + " · "
                        + " · ".join(filter(None, parts))
                    )
                )
                for field in ("description", "criteria", "memo"):
                    if field in columns and t[field]:
                        text += "\n  - " + columns[field] + ": " + escape(t[field])
                rows.append(text)
            else:
                rows.append(line(t[k] for k in columns))
        if rows:
            count += len(rows)
            lines += ["", f"## [{g['code']}] " + escape(g["name"]), ""]
            if not options.get("simple"):
                lines += [line(columns.values()), line(["---"] * len(columns))]
            lines += rows
    require(count, "내보낼 작업이 없습니다.")
    return "\n".join(lines) + "\n"
