"""Deterministic read models from one SQLite snapshot."""

import json
from collections import defaultdict
from datetime import datetime, timezone

from decisions import context
from handoff import decision_report, mask, valid


def encode(value, pretty=False):
    return (
        json.dumps(
            value, ensure_ascii=False, sort_keys=True, indent=2 if pretty else None
        )
        + "\n"
    )


def progress(rows):
    if not rows:
        return "집계 대상 없음"
    count = sum(t["status"] == "완료" for t in rows)
    return f"{count}/{len(rows)} · {int(count * 100 / len(rows) + 0.5)}%"


def brief(value):
    return " ".join(value.split())[:100]


def reports(db, pid, records, include=False):
    state_data = context(db, pid) if records or include else None
    decision_events = (
        db.execute(
            "SELECT * FROM decision_events WHERE project_id=? ORDER BY recorded_at,decision_id,sequence",
            (pid,),
        ).fetchall()
        if records
        else []
    )
    project = dict(db.execute("SELECT * FROM projects WHERE id=?", (pid,)).fetchone())
    groups = [
        dict(r)
        for r in db.execute(
            "SELECT id,name,code,position FROM categories WHERE project_id=? ORDER BY position,id",
            (pid,),
        )
    ]
    tasks = [
        dict(r)
        for r in db.execute(
            """SELECT t.id,t.project_id,t.category_id,t.parent_id,t.position,t.code,t.title,t.status,
        t.priority,t.kind,t.tags,t.milestone,t.description,t.criteria,t.memo,t.revision,
        t.created_at,t.updated_at,t.started_at,t.completed_at,t.archived_at,t.deleted_at,t.imported_at,t.date_sources
        FROM tasks t JOIN categories c ON c.id=t.category_id WHERE t.project_id=? ORDER BY c.position,c.id,t.position,t.id""",
            (pid,),
        )
    ]
    events = []
    if records:
        events = db.execute(
            """SELECT id,project_id,task_id,sequence,occurred_at,recorded_at,actor,action,changes FROM task_events
            WHERE project_id=? ORDER BY recorded_at,task_id,sequence,id""",
            (pid,),
        ).fetchall()
    # Release the dedicated read snapshot before formatting a potentially long history.
    db.rollback()
    codes = {t["id"]: t["code"] for t in tasks}
    for t in tasks:
        t["date_sources"] = json.loads(t["date_sources"])
        if t["date_sources"].get("created_at", {}).get("accuracy") == "미상":
            t["created_at"] = None
        for field in ("created_at", "started_at", "completed_at"):
            if t[field] and t["date_sources"].get(field, {}).get("accuracy") != "정확":
                t["date_sources"][field] = {"source": "로컬", "accuracy": "정확"}
            elif not t[field] and field != "created_at":
                t["date_sources"].pop(field, None)
        t["source"] = "Markdown 연동" if t["imported_at"] else "로컬"
    live = [t for t in tasks if not t["deleted_at"]]
    counted = [t for t in live if t["status"] != "취소"]
    parents = {t["parent_id"] for t in counted}
    leaves = [t for t in counted if t["id"] not in parents]
    required = [t for t in leaves if t["kind"] == "필수"]
    active = [t for t in counted if not t["archived_at"]]
    title = "# " + project["name"]
    state = [title, f"전체 {progress(leaves)} · 필수 {progress(required)}"]

    def section(name, rows):
        state.append("## " + name)
        for t in rows[:5]:
            date = t["completed_at"] if t["status"] == "완료" else None
            state.append(
                f"- {brief(t['code'])} · {t['status']} · {t['priority']} · {brief(t['title'])}"
                + (" · " + date if date else "")
            )
        if not rows:
            state.append("없음")
        if len(rows) > 5:
            state.append(f"외 {len(rows) - 5}개")

    section("진행 중", [t for t in active if t["status"] == "진행 중"])
    section(
        "확인 및 검토", [t for t in active if t["status"] in ("확인 필요", "검토 중")]
    )
    priority = ["긴급", "높음", "보통", "낮음"]
    for status, name in [
        ("예정", "다음 작업 후보 (자동 선정 · 중요도와 수동 순서)"),
        ("보류", "주요 보류"),
    ]:
        section(
            name,
            sorted(
                [t for t in active if t["status"] == status],
                key=lambda t: priority.index(t["priority"]),
            ),
        )
    section(
        "최근 완료",
        sorted(
            [t for t in counted if t["status"] == "완료" and t["completed_at"]],
            key=lambda t: t["completed_at"],
            reverse=True,
        ),
    )
    road = [title]
    for group in groups:
        key = group["id"]
        rate = progress([t for t in leaves if t["category_id"] == key])
        road.append(f"## {group['name']} ({group['code']}) · {rate}")
        for t in live:
            if t["category_id"] != key:
                continue
            line = f"### {t['code']} {t['title']} · {t['status']} · {t['kind']} · {t['priority']}"
            if t["archived_at"]:
                line += " · 보관"
            if t["parent_id"]:
                line += " · 상위 " + codes[t["parent_id"]]
            road.append(line)
            for k, label in [
                ("description", "설명"),
                ("criteria", "완료 기준"),
                ("memo", "메모"),
            ]:
                if t[k]:
                    road.append(f"**{label}**\n\n" + t[k])
    if state_data:
        adopted = [mask(brief(d["title"])) for d in state_data["rows"] if valid(d)]
        if adopted:
            state.append(
                "## 유효한 결정\n\n" + "\n".join("- " + s for s in adopted[:3])
            )
    files = {
        "CURRENT_STATE.md": "\n\n".join(state) + "\n",
        "ROADMAP.md": "\n\n".join(road) + "\n",
        "tasks.json": encode(
            dict(
                schema_version=1,
                project=project,
                categories=groups,
                tasks=tasks if records else live,
            ),
            True,
        ),
    }
    if state_data:
        files["DECISIONS.md"] = decision_report(state_data["rows"], codes)
    if records:
        audit = defaultdict(list)
        for e in decision_events:
            month = (
                datetime.fromisoformat(e["recorded_at"])
                .astimezone(timezone.utc)
                .strftime("%Y-%m")
            )
            audit[month].append(
                encode(dict(e, snapshot=json.loads(e["snapshot"]), schema_version=1))
            )
        for month, entries in audit.items():
            files[f"decision-history/{month}.jsonl"] = "".join(entries)
        files["PROJECT.md"] = (
            f"{title}\n\n프로젝트 UUID: {pid}\n\n월별 이력은 기록 시각(UTC) 기준입니다. 자동 생성 파일은 읽기 전용으로 사용하세요.\n"
        )
        months = defaultdict(list)
        # Keep past JSONL entries stable when the current display ID changes.
        event_codes = {}
        for row in sorted(events, key=lambda r: r["sequence"], reverse=True):
            tid = row["task_id"]
            event_codes[row["id"]] = codes[tid]
            before = json.loads(row["changes"]).get("code", [None])[0]
            if before:
                codes[tid] = before
        for row in events:
            event = dict(row)
            event["changes"] = json.loads(event["changes"])
            event.update(
                schema_version=1,
                code=event_codes[event["id"]],
                source={
                    "가져오기": "import",
                    "로컬 사용자": "user",
                    "시스템": "system",
                    "AI": "ai",
                }.get(event["actor"], "unknown"),
            )
            month = (
                datetime.fromisoformat(event["recorded_at"])
                .astimezone(timezone.utc)
                .strftime("%Y-%m")
            )
            months[month].append(encode(event))
        for month, lines in months.items():
            files[f"history/{month}.jsonl"] = "".join(lines)
    return {name: text.replace("\r\n", "\n").encode() for name, text in files.items()}
