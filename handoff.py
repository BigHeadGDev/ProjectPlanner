"""Local, deterministic Markdown. Raw imports and connection paths are not queried."""

import json
import re
from typing import Literal

from pydantic import BaseModel, Field

from decisions import context

PROFILE = {
    "intro": "프로젝트 소개 및 목표",
    "stack": "기술 스택 및 버전",
    "environment": "개발 환경",
    "principles": "사용자가 지정한 작업 원칙 및 제약",
    "resources": "참고 자료",
    "note": "사용자 인계 메모",
}
EXTRA = {
    "background": "문제 및 배경",
    "alternatives": "검토한 대안",
    "reason": "결정 이유",
    "risks": "위험 및 후속 작업",
    "commits": "관련 커밋",
    "files": "관련 파일",
}
BASE = [
    "intro",
    "stack",
    "environment",
    "principles",
    "resources",
    "note",
    "progress",
    "active",
    "next",
    "hold",
    "recent",
    "decisions",
]
PRESETS = {
    "brief": ["progress", "active", "next", "recent"],
    "standard": BASE,
    "detail": BASE + ["roadmap", "history"],
}


class Options(BaseModel):
    preset: Literal["brief", "standard", "detail", "custom"] = "standard"
    sections: list[str] = []
    scope: Literal["all", "groups", "tasks"] = "all"
    ids: list[str] = []
    recent: int = Field(default=5, ge=0, le=500)
    limit: int = Field(default=10, ge=0, le=500)
    private: bool = False
    notes: bool = False
    changes: bool = False


def quote(value):
    return "\n".join("> " + line for line in str(value).splitlines())


def mask(text):
    # Suppress the remainder of a line containing an absolute local path,
    # including spaces in user and directory names.
    return re.sub(
        r"(?i)(?:file:/+|(?<!\w)[a-z]:[\\/]|\\\\|(?<![\w:/])(?:~/|/(?!/)))[^\r\n]*",
        "[로컬 경로 제외]",
        text,
    )


def valid(row):
    return row["status"] == "채택" and not row["archived_at"] and not row["successor"]


def decisions_md(rows, codes, detail=True, notes=True, all_rows=None):
    titles = {d["id"]: d["title"] for d in (all_rows or rows)}
    lines = []
    for d in rows:
        title = d["title"].replace("\n", " ")
        lines.append(
            f"### {title} · {d['status']}" + (" · 보관" if d["archived_at"] else "")
        )
        lines.append(quote(d["body"]))
        if d["decided_at"]:
            lines.append("결정 시각 · " + d["decided_at"])
        if d["successor"]:
            lines.append("대체 결정 · " + titles.get(d["successor"], "범위 밖"))
        linked = [codes[k] for k in d["task_ids"] if k in codes]
        if linked:
            lines.append("관련 작업 · " + ", ".join(linked))
        for k, label in EXTRA.items():
            if d[k] and (k in ("commits", "files", "reason", "risks") or notes):
                lines.append(label + "\n" + quote(d[k]))
        if detail:
            lines.append(
                "UUID · "
                + d["id"]
                + "  \n생성 · "
                + d["created_at"]
                + "  \n수정 · "
                + d["updated_at"]
            )
    return "\n\n".join(lines) or "기록 없음"


def decision_report(rows, codes):
    current = [d for d in rows if valid(d)]
    other = [d for d in rows if not valid(d)]
    return mask(
        "# 의사결정 기록\n\n## 현재 유효한 결정\n\n"
        + decisions_md(current, codes)
        + "\n\n## 검토 및 과거 기록\n\n"
        + decisions_md(other, codes, all_rows=rows)
        + "\n"
    )


def generate(db, pid, opt):
    from reports import progress

    state = context(db, pid)
    name = db.execute("SELECT name FROM projects WHERE id=?", (pid,)).fetchone()[0]
    tasks = [
        dict(r)
        for r in db.execute(
            """SELECT t.*,c.name group_name FROM tasks t JOIN categories c ON c.id=t.category_id
        WHERE t.project_id=? AND t.deleted_at IS NULL ORDER BY c.position,t.position,t.id""",
            (pid,),
        )
    ]
    # Only expose a known uncertainty label, never the full imported row.
    uncertain = {
        r[0]
        for r in db.execute(
            """SELECT i.task_id FROM import_items i
        JOIN imports b ON b.id=i.batch JOIN tasks t ON t.id=i.task_id
        WHERE i.project_id=? AND b.imported_at=t.imported_at
        AND json_extract(i.original,'$.raw.status')='가정 완료'
        AND t.status='확인 필요' AND NOT EXISTS(
            SELECT 1 FROM task_events e WHERE e.task_id=t.id AND e.recorded_at>b.imported_at
            AND e.actor!='가져오기' AND json_extract(e.changes,'$.status') IS NOT NULL)""",
            (pid,),
        )
    }
    parents = {t["parent_id"] for t in tasks if t["status"] != "취소"}
    scope = set(opt.ids)
    if opt.scope != "all":
        key = "category_id" if opt.scope == "groups" else "id"
        tasks = [t for t in tasks if t[key] in scope]
        if not tasks:
            raise ValueError("인계할 카테고리나 작업을 선택하세요.")
    codes = {t["id"]: t["code"] for t in tasks}
    rows = [
        r
        for r in state["rows"]
        if opt.scope == "all" or set(r["task_ids"]).intersection(codes)
    ]
    sections = PRESETS.get(opt.preset, opt.sections)
    lines = [
        "# 작업 인계 · " + name,
        "범위 · "
        + {"all": "프로젝트 전체", "groups": "선택 카테고리", "tasks": "선택 작업"}[
            opt.scope
        ]
        + f" ({len(tasks)}개)",
    ]
    profile = state["profile"]
    for k, label in PROFILE.items():
        if k in sections and profile[k]:
            lines.append(
                "## "
                + label
                + "\n\n"
                + (profile[k] if k == "principles" else quote(profile[k]))
            )

    def section(key, title, entries):
        if key in sections:
            lines.append(
                "## " + title + "\n\n" + ("\n".join(entries) or "해당 기록 없음")
            )

    leaves = [t for t in tasks if t["id"] not in parents and t["status"] != "취소"]
    section(
        "progress",
        "범위 내 진행률",
        [
            "전체 "
            + progress(leaves)
            + " · 필수 "
            + progress([t for t in leaves if t["kind"] == "필수"])
        ],
    )
    active = [t for t in tasks if not t["archived_at"]]

    def line(t):
        date = (
            (" · " + (t["completed_at"] or "완료일 미상"))
            if t["status"] == "완료"
            else ""
        )
        return (
            f"- {t['code']} · {t['title']} · {t['status']} · {t['priority']}"
            + (" · 가져온 상태: 가정 완료" if t["id"] in uncertain else "")
            + date
            + (" · 보관" if t["archived_at"] else "")
        )

    section(
        "active",
        "진행 및 확인 · 검토",
        [line(t) for t in active if t["status"] in ("진행 중", "확인 필요", "검토 중")],
    )
    section(
        "hold",
        "보류 및 미해결 사항",
        [line(t) for t in active if t["status"] == "보류"]
        + [
            f"- 결정 {d['status']} · {d['title']}"
            for d in rows
            if not d["archived_at"] and d["status"] in ("검토 중", "보류")
        ],
    )
    recent = sorted(
        [t for t in tasks if t["status"] == "완료" and t["completed_at"]],
        key=lambda t: t["completed_at"],
        reverse=True,
    )
    section("recent", "최근 완료", [line(t) for t in recent[: opt.recent]])
    unknown = [t for t in tasks if t["status"] == "완료" and not t["completed_at"]]
    if unknown and "recent" in sections:
        lines.append(f"완료일 미상 {len(unknown)}건은 최근 완료에서 제외했습니다.")
    candidates = sorted(
        [t for t in active if t["status"] == "예정"],
        key=lambda t: ["긴급", "높음", "보통", "낮음"].index(t["priority"]),
    )
    section(
        "next",
        "다음 작업 후보 · 자동 추천 (중요도 및 수동 순서)",
        [line(t) for t in candidates[:5]],
    )
    adopted = sorted(
        [d for d in rows if valid(d)], key=lambda d: d["decided_at"] or "", reverse=True
    )
    if "decisions" in sections:
        lines.append(
            "## 현재 유효한 결정\n\n"
            + decisions_md(adopted[: opt.limit], codes, False, opt.notes)
        )
    if "roadmap" in sections:
        last = None
        lines.append("## 로드맵")
        for t in tasks:
            if last != t["category_id"]:
                last = t["category_id"]
                lines.append("### " + t["group_name"].replace("\n", " "))
            parent = codes.get(t["parent_id"])
            lines.append(line(t) + (" · 상위 " + parent if parent else ""))
            if opt.notes:
                for k, label in [
                    ("description", "설명"),
                    ("criteria", "완료 기준"),
                    ("memo", "참고 메모"),
                ]:
                    if t[k]:
                        lines.append(quote(label + " · " + t[k]))
    if "history" in sections:
        history = []
        ids = {d["id"] for d in rows}
        for table in ("task_events", "decision_events"):
            for e in db.execute(
                f"SELECT * FROM {table} WHERE project_id=? ORDER BY recorded_at,id",
                (pid,),
            ):
                if table == "task_events":
                    if e["task_id"] not in codes:
                        continue
                    title = codes[e["task_id"]]
                    extra = json.loads(e["changes"]) if opt.changes else None
                else:
                    if e["decision_id"] not in ids:
                        continue
                    s = json.loads(e["snapshot"])
                    title = s["title"] + " · " + s["status"]
                    extra = {k: s[k] for k in ("body", *EXTRA)} if opt.changes else None
                history.append(
                    f"- {e['recorded_at']} · {title} · {e['action']} · #{e['sequence']}"
                    + (
                        "\n" + quote(json.dumps(extra, ensure_ascii=False))
                        if extra
                        else ""
                    )
                )
        section(
            "history",
            "변경 이력 · 과거 시점의 참고 기록",
            sorted(history, reverse=True),
        )
    text = "\n\n".join(lines) + "\n"
    return text if opt.private else mask(text)
