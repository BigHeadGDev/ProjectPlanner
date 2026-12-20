"""Build a read-only plan, then recompute it under the write lock on approval."""

import json
import re
import sqlite3
from collections import Counter, defaultdict
from datetime import datetime, timezone
from hashlib import sha256
from uuid import UUID, uuid5, uuid4

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from categories import fallback_code, number_key, reserve_existing, reserve, display_code, code_history
from markdown_tasks import parse, section
from tasks import find, record, check_project

STATES = {
    "진행": "진행 중",
    "미시작": "예정",
    "확인": "확인 필요",
    "가정 완료": "확인 필요",
    "후보": "예정",
}
STATES.update(
    {x: x for x in ("진행 중", "예정", "완료", "검토 중", "확인 필요", "보류", "취소")}
)
KINDS = ("필수", "선택", "후보")


def migrate_imports(db):
    db.execute("""CREATE TABLE imports(
      id TEXT PRIMARY KEY,project_id TEXT NOT NULL REFERENCES projects(id),
      filename TEXT NOT NULL,source TEXT NOT NULL,digest TEXT NOT NULL,
      imported_at TEXT NOT NULL,mapping TEXT NOT NULL)""")
    db.execute("""CREATE TABLE import_items(
      batch TEXT NOT NULL REFERENCES imports(id), ordinal INTEGER NOT NULL,
      project_id TEXT NOT NULL,task_id TEXT,source_code TEXT,fingerprint TEXT NOT NULL,
      original TEXT NOT NULL,mapped TEXT NOT NULL,PRIMARY KEY(batch,ordinal),
      FOREIGN KEY(project_id,task_id) REFERENCES tasks(project_id,id)
      DEFERRABLE INITIALLY DEFERRED)""")
    db.execute("CREATE INDEX imported_tasks ON import_items(project_id,fingerprint)")
    for (pid,) in db.execute("SELECT id FROM projects"):
        reserve_existing(db, pid)
    db.execute("PRAGMA user_version=4")


class Choice(BaseModel):
    skip: bool = False
    append_notes: bool = False
    group: str = ""
    name: str = ""
    link: str = ""
    status: str = ""
    kind: str = ""


class Document(BaseModel):
    session: UUID
    project: UUID | None = None
    name: str = Field(default="", max_length=80)
    filename: str
    source: str
    columns: dict[str, list[str]] = {}
    choices: dict[str, Choice] = {}
    token: str = ""


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def digest(value):
    return sha256(value.encode()).hexdigest()


def stamp(value):
    try:
        return datetime.fromisoformat(value).astimezone(timezone.utc).isoformat()
    except (ValueError, OverflowError, OSError):
        return None


def properties(raw, choice, old):
    fields = {
        k: raw[k]
        for k in ("title", "description", "criteria", "memo", "tags", "milestone")
        if raw.get(k)
    }
    warnings = []
    state = raw.get("status", "")
    kind = choice.kind or raw.get("kind") or ("후보" if state == "후보" else "")
    if choice.status or state:
        status = STATES.get(choice.status or state)
        if status:
            fields["status"] = status
        else:
            warnings.append("상태 매핑 필요")
    if kind:
        if kind in KINDS:
            fields["kind"] = kind
        else:
            warnings.append("성격 매핑 필요")
    if raw.get("priority") in ("긴급", "높음", "보통", "낮음"):
        fields["priority"] = raw["priority"]
    for key in ("started_at", "created_at", "completed_at"):
        if key == "started_at" and old.get(key):
            continue
        if key == "completed_at" and fields.get("status", old.get("status")) != "완료":
            continue
        if raw.get(key) and stamp(raw[key]):
            fields[key] = stamp(raw[key])
    if old.get("completed_at") and fields.get("status", "완료") != "완료":
        fields["completed_at"] = None
    return fields, warnings


def plan(db, doc):
    pid = str(doc.project or uuid5(doc.session, "project"))
    filehash = digest(doc.source)
    columns = {}
    if doc.project:
        check_project(db, pid)
        saved = db.execute(
            "SELECT mapping FROM imports WHERE project_id=? AND digest=? ORDER BY rowid DESC LIMIT 1",
            (pid, filehash),
        ).fetchone()
        if saved:
            columns = {
                str(i): table["fields"]
                for i, table in enumerate(json.loads(saved[0])["tables"])
            }
    try:
        if "document_type: project-planner-records" in doc.source[:256]:
            raise ValueError("프로젝트 기록 탭에서 가져오세요.")
        tables, source = parse(doc.source, columns | doc.columns)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    tasks = {
        r["id"]: dict(r)
        for r in db.execute(
            "SELECT * FROM tasks WHERE project_id=? ORDER BY position,id", (pid,)
        )
    }
    codes = {t["code"]: t for t in tasks.values()}
    groups = {
        r["code"]: dict(r)
        for r in db.execute(
            "SELECT * FROM categories WHERE project_id=? ORDER BY position", (pid,)
        )
    }
    by_id = {g["id"]: g["code"] for g in groups.values()}
    history = defaultdict(dict)
    exact = {}
    numbers = {k: g["next_number"] for k, g in groups.items()}
    aliases = defaultdict(set)

    def account(code, tid=None):
        pair = number_key(code)
        if pair and len(pair[1]) <= 18:
            numbers[pair[0]] = max(numbers.get(pair[0], 1), int(pair[1]) + 1)
        if tid:
            aliases[pair or code].add(tid)

    for t in tasks.values():
        account(t["code"], t["id"])
    for tid, value in code_history(db, pid):
        account(value, tid)
    for h in db.execute(
        """SELECT i.*,b.digest FROM import_items i JOIN imports b ON b.id=i.batch
                          WHERE i.project_id=? AND i.task_id IS NOT NULL ORDER BY b.rowid""",
        (pid,),
    ):
        history[h["fingerprint"]][h["task_id"]] = h
        if h["digest"] == filehash:
            exact[h["ordinal"]] = h
        if h["source_code"]:
            account(h["source_code"], h["task_id"])
    snapshot = digest(
        encode(
            [
                doc.model_dump(mode="json", exclude={"token"}),
                tasks,
                groups,
                db.execute(
                    "SELECT count(*) FROM imports WHERE project_id=?", (pid,)
                ).fetchone()[0],
            ]
        )
    )
    rows = []
    buckets = defaultdict(list)
    linked = defaultdict(list)
    suggested = {}
    group_names = {}
    confirmed = {}
    fingerprints = []
    ancestry = []
    for item in source:
        parent = item["parent"]
        path = []
        if parent is not None:
            raw = source[parent]["raw"]
            path = ancestry[parent] + [
                raw.get("uuid") or raw.get("code") or raw["title"]
            ]
        ancestry.append(path)
        fingerprints.append(digest(encode([item["path"], path, item["raw"]])))
    occurrences = Counter(fingerprints)
    for i, item in enumerate(source):
        raw = item["raw"]
        choice = doc.choices.get(str(i), Choice())
        fp = fingerprints[i]
        code = raw.get("code", "")
        pair = number_key(code)
        prior = exact.get(i)
        if not prior or prior["fingerprint"] != fp:
            matches = history[fp]
            prior = (
                next(iter(matches.values()))
                if len(matches) == 1 and occurrences[fp] == 1
                else None
            )
        uid = raw.get("uuid", "")
        try:
            uid = str(UUID(uid))
        except ValueError:
            pass
        old = (
            tasks.get(uid)
            or codes.get(code)
            or (tasks[prior["task_id"]] if prior else {})
        )
        candidates = set(aliases.get(pair or code, ())) | set(history[fp])
        prefix, name = section(
            raw.get("category", item["heading"]), pair[0] if pair else None
        )
        if not prefix:
            same = [g["code"] for g in groups.values() if g["name"] == name]
            prefix = same[0] if len(same) == 1 else pair[0] if pair else ""
        if not prefix:
            prefix = suggested.get(name) or fallback_code(
                set(groups) | set(suggested.values())
            )
        suggested.setdefault(name, prefix)
        if not old:
            for t in tasks.values():
                title = t["title"].strip().casefold()
                incoming = raw["title"].strip().casefold()
                parent = tasks.get(t["parent_id"])
                same_path = by_id[t["category_id"]] == prefix and (
                    (not parent and not item["parents"])
                    or (
                        parent
                        and item["parents"]
                        and parent["title"] == item["parents"][-1]
                    )
                )
                if title == incoming or (
                    not code
                    and same_path
                    and min(len(title), len(incoming)) >= 4
                    and (title in incoming or incoming in title)
                ):
                    candidates.add(t["id"])
        reasons = []
        if choice.link == "new":
            old = {}
        elif choice.link:
            old = tasks.get(choice.link, {})
            if not old:
                reasons.append("연결 대상 없음")
        elif not prior and (
            (not old and candidates)
            or (uid and uid != old.get("id"))
            or (old and code and old["code"] != code)
        ):
            reasons.append("기존 작업과 대조 필요")
        if not old and code and aliases.get(pair or code):
            reasons.append("이미 발급된 번호 · 기존 작업에 연결하거나 제외하세요")
        if code in codes and codes[code] != old:
            reasons.append("같은 ID 사용 중")
        if old:
            candidates.add(old["id"])
            if old["archived_at"] or old["deleted_at"]:
                reasons.append(
                    "휴지통 · 먼저 복원"
                    if old["deleted_at"]
                    else "보관 중 · 먼저 보관 해제"
                )
        if pair and len(pair[1]) > 18:
            reasons.append("번호 범위 초과")
        previous = (
            json.loads(prior["mapped"])
            if prior and prior["task_id"] == old.get("id")
            else {}
        )
        if previous:
            confirmed[i] = previous["fields"]
        group = (
            choice.group.strip().upper()
            or (by_id[old["category_id"]] if previous else None)
            or (
                by_id[old["category_id"]] if old and not raw.get("category") else prefix
            )
        )
        if not re.fullmatch("[A-Z]+", group):
            reasons.append("영문 코드 필요")
        if choice.name.strip() and group not in groups:
            group_names[group] = choice.name.strip()
        group_names.setdefault(
            group, groups[group]["name"] if group in groups else name
        )
        fields, warnings = properties(raw, choice, old)
        if item.get("notes"):
            memo = old.get("memo", "")
            additions = [fields.pop("memo", "")]
            if choice.append_notes:
                additions.extend(item["notes"])
            for text in additions:
                if text and text not in memo.splitlines() and text != memo:
                    memo = memo + "\n" + text if memo else text
            if memo:
                fields["memo"] = memo
        if previous:
            for key in ("status", "kind"):
                if not getattr(choice, key) and key in previous["fields"]:
                    fields[key] = previous["fields"][key]
            warnings = [
                w
                for w in warnings
                if ("status" if "상태" in w else "kind") not in fields
            ]
        reasons.extend(warnings)
        row = dict(
            index=i,
            **item,
            group=group,
            fields=fields,
            code=old.get("code", code),
            target=old.get("id"),
            fingerprint=fp,
            skip=choice.skip,
            reasons=reasons,
            candidates=sorted(candidates),
            id=old.get("id", str(uuid5(doc.session, f"task-{i}"))),
        )
        rows.append(row)
        if not choice.skip:
            if old:
                linked[old["id"]].append(row)
            if code:
                buckets[pair or code].append(row)
            elif not prior and not old:
                buckets[
                    (group, tuple(item["parents"]), raw["title"].casefold())
                ].append(row)
    for bucket in buckets.values():
        if len(bucket) > 1:
            for row in bucket:
                if (
                    row["index"] not in confirmed
                    and not doc.choices.get(str(row["index"]), Choice()).link
                ):
                    row["reasons"].append("문서 내 중복 후보")
            counts = Counter(number_key(r["code"]) or r["code"] for r in bucket if r["code"])
            for row in bucket:
                if counts[number_key(row["code"]) or row["code"]] > 1:
                    row["reasons"].append("동일 ID 중복")
    for bucket in linked.values():
        if len(bucket) > 1:
            for row in bucket:
                row["reasons"].append("연결 대상 중복")
    parent_codes = {r["raw"].get("code") or r["code"]: r["index"] for r in rows if r["code"]}
    for row in rows:
        if row["raw"].get("parent_code") in parent_codes:
            row["parent"] = parent_codes[row["raw"]["parent_code"]]
        group = row["group"]
        row["name"] = group_names[group]
        fields = row["fields"]
        old = tasks.get(row["target"], {})
        if row["parent"] is not None:
            fields["parent_id"] = rows[row["parent"]]["id"]
        fields["category_id"] = groups.get(group, {}).get(
            "id", str(uuid5(doc.session, "category-" + group))
        )
        diff = {k: [old.get(k), v] for k, v in fields.items() if v != old.get(k)}
        previous_fields = confirmed.get(row["index"], {})
        if not doc.choices.get(str(row["index"]), Choice()).link and any(
            key in previous_fields and previous_fields[key] == proposed
            for key, (_, proposed) in diff.items()
        ):
            row["reasons"].append("이전 가져오기 이후 작업이 변경됨 · 연결 확인 필요")
        parent = row["parent"]
        if parent is not None and (rows[parent]["skip"] or rows[parent]["reasons"]):
            row["reasons"].append("상위 작업 확인 필요")
        if not row["skip"] and not row["reasons"]:
            account(row["raw"].get("code", ""))
        row["diff"] = diff
        row["type"] = (
            "제외"
            if row["skip"]
            else "충돌"
            if row["reasons"]
            else "신규"
            if not old
            else "변경"
            if diff
            else "변경 없음"
        )
    # Allocate only after every accepted explicit prefix has been reserved.
    for row in rows:
        group = row["group"]
        moving = row["type"] == "변경" and "category_id" in row["diff"]
        if moving or (not row["code"] and row["type"] == "신규"):
            number = numbers.get(group, 1)
            if moving:
                row["diff"]["code"] = [row["code"], display_code(group, number)]
            row["code"] = display_code(group, number)
            numbers[group] = number + 1
    return dict(
        rows=rows,
        groups=list(groups.values()),
        tables=tables,
        token=snapshot,
        project=pid,
        digest=filehash,
        tasks=[
            {
                k: t[k]
                for k in (
                    "id",
                    "title",
                    "code",
                    "category_id",
                    "archived_at",
                    "deleted_at",
                )
            }
            for t in tasks.values()
        ],
    )


def apply_plan(db, doc, preview, now):
    db.execute("PRAGMA defer_foreign_keys=ON")
    pid = preview["project"]
    batch = str(doc.session)
    stamp_now = now()
    if doc.token != preview["token"]:
        raise HTTPException(
            409, "데이터가 변경되었습니다. 다시 분석한 뒤 차이를 확인하세요."
        )
    rows = preview["rows"]
    accepted = [r for r in rows if not r["skip"]]
    if not accepted or any(r["reasons"] for r in accepted):
        raise HTTPException(422, "충돌을 해결하거나 제외하고 적용할 항목을 선택하세요.")
    if not doc.project:
        if not doc.name.strip():
            raise HTTPException(422, "새 프로젝트 이름을 입력하세요.")
        db.execute(
            "INSERT INTO projects VALUES(?,?,?,?,NULL)",
            (pid, doc.name.strip(), stamp_now, stamp_now),
        )
    db.execute(
        "INSERT INTO imports VALUES(?,?,?,?,?,?,?)",
        (
            batch,
            pid,
            doc.filename,
            doc.source,
            preview["digest"],
            stamp_now,
            encode(
                {"tables": preview["tables"], "choices": doc.model_dump()["choices"]}
            ),
        ),
    )
    groups = {g["code"] for g in preview["groups"]}
    for r in accepted:
        if r["group"] not in groups:
            groups.add(r["group"])
            db.execute(
                """INSERT INTO categories(id,project_id,name,code,position)
                          SELECT ?,?,?,?,coalesce(max(position),0)+1 FROM categories WHERE project_id=?""",
                (r["fields"]["category_id"], pid, r["name"], r["group"], pid),
            )
    reserve_existing(db, pid)
    for (code,) in db.execute(
        "SELECT source_code FROM import_items WHERE project_id=? AND source_code IS NOT NULL",
        (pid,),
    ):
        reserve(db, pid, code)
    for r in accepted:
        reserve(db, pid, r["raw"].get("code", ""))
        reserve(db, pid, r["code"])
    position = db.execute(
        "SELECT coalesce(max(position),0) FROM tasks WHERE project_id=?", (pid,)
    ).fetchone()[0]
    parents = {
        t["id"]: t["parent_id"]
        for t in db.execute("SELECT id,parent_id FROM tasks WHERE project_id=?", (pid,))
    }
    for r in rows:
        key = r["id"]
        fields = r["fields"]
        db.execute(
            "INSERT INTO import_items VALUES(?,?,?,?,?,?,?,?)",
            (
                batch,
                r["index"],
                pid,
                None if r["skip"] else key,
                None if r["skip"] else r["raw"].get("code"),
                r["fingerprint"],
                encode({k: r[k] for k in ("path", "parents", "raw", "parent")}),
                encode({k: r[k] for k in ("type", "group", "code", "fields")}),
            ),
        )
        if r["skip"] or r["type"] == "변경 없음":
            continue
        if "parent_id" in fields:
            parents[key] = fields["parent_id"]
            seen = {key}
            parent = parents[key]
            while parent:
                if parent in seen:
                    raise HTTPException(
                        409, "상하위 작업이 순환합니다. 연결 대상을 다시 선택하세요."
                    )
                seen.add(parent)
                parent = parents.get(parent)
        new = not r["target"]
        if new:
            position += 1
            db.execute(
                """INSERT INTO tasks(id,project_id,code,title,position,created_at,updated_at,category_id)
                          VALUES(?,?,?,?,?,?,?,?)""",
                (
                    key,
                    pid,
                    r["code"],
                    fields["title"],
                    position,
                    fields.get("created_at", stamp_now),
                    stamp_now,
                    fields["category_id"],
                ),
            )
        old = find(db, pid, key)
        dates = json.loads(old["date_sources"])
        for k in ("started_at", "created_at", "completed_at"):
            if k in fields or new:
                dates[k] = {
                    "source": "Markdown",
                    "accuracy": "정확" if fields.get(k) else "미상",
                }
        # Only parser-defined column names enter SQL. Raw headers never do.
        diff = r["diff"]
        values = {k: pair[1] for k, pair in diff.items()}
        values.update(
            updated_at=stamp_now,
            imported_at=stamp_now,
            date_sources=encode(dates),
            revision=1 if new else old["revision"] + 1,
        )
        assignments = ",".join(f"{k}=?" for k in values)
        db.execute(
            f"UPDATE tasks SET {assignments} WHERE project_id=? AND id=?",
            (*values.values(), pid, key),
        )
        if new:
            diff["code"] = [None, r["code"]]
        record(
            db,
            find(db, pid, key),
            str(uuid4()),
            "가져오기" if new else "가져오기 변경",
            diff,
            now(),
            "가져오기",
        )
    db.execute("UPDATE selection SET project_id=?", (pid,))
    return {"project": pid}


def import_router(database, now):
    router = APIRouter(prefix="/api/imports")

    @router.post("/preview")
    def preview(doc: Document):
        with database() as db:
            return plan(db, doc)

    @router.post("/apply")
    def apply(doc: Document):
        with database() as db:
            if db.execute(
                "SELECT 1 FROM imports WHERE id=?", (str(doc.session),)
            ).fetchone():
                raise HTTPException(
                    409, "이미 적용한 요청입니다. 프로젝트를 다시 열어 확인하세요."
                )
            try:
                return apply_plan(db, doc, plan(db, doc), now)
            except sqlite3.IntegrityError as exc:
                raise HTTPException(
                    409, "저장 조건이 맞지 않아 적용을 취소했습니다. 다시 분석하세요."
                ) from exc

    @router.get("/{project}")
    def originals(project: UUID):
        with database() as db:
            check_project(db, str(project))
            return [
                dict(r)
                for r in db.execute(
                    "SELECT id,filename,imported_at FROM imports WHERE project_id=? ORDER BY rowid DESC",
                    (str(project),),
                )
            ]

    @router.get("/{project}/{batch}")
    def original(project: UUID, batch: UUID):
        with database() as db:
            check_project(db, str(project))
            row = db.execute(
                "SELECT source FROM imports WHERE project_id=? AND id=?",
                (str(project), str(batch)),
            ).fetchone()
            if not row:
                raise HTTPException(404)
            return row[0]

    return router
