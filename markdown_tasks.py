"""Local, text-only recognition. No Markdown or HTML rendering."""

import re


ALIASES = {
    "code": "id 작업id 작업번호 번호",
    "title": "작업 작업명 할일 제목 작업제목 작업내용 항목 task title todo",
    "status": "상태 진행상태 진행현황 status",
    "kind": "성격 작업성격 구분 필수여부 kind",
    "criteria": "완료기준 완료조건 검증기준 criteria",
    "memo": "메모 비고 note memo",
    "description": "설명 상세 설명문 상세설명 description",
    "category": "카테고리 분류 category",
    "priority": "중요도 우선순위 priority",
    "tags": "태그 tags",
    "milestone": "마일스톤 milestone",
    "uuid": "uuid 작업uuid",
    "completed_at": "완료일 완료시각 완료일자 completed_at",
    "started_at": "시작일 최초시작 started_at",
    "created_at": "생성일 생성시각 created_at",
}
KEYS = {v: k for k, names in ALIASES.items() for v in names.split()}
REFERENCE = re.compile(
    r"^(?:참고|참조|자료|환경|개발 환경|설치 환경|시스템 환경|부록|일반 설명|개요|references?\b|environment\b)",
    re.I,
)
HEADING = re.compile(r"^ {0,3}(#{1,6})\s+(.+?)\s*#*\s*$")
ITEM = re.compile(r"^(\s*)(?:[-+*]|\d+[.)])\s+(.+)")
CHECK = re.compile(r"^\[([ xX])\]\s*(.*)")
IDENT = re.compile(
    r"^(?:\[([A-Za-z]+[-_]?[0-9]+)\]|([A-Za-z]+[-_]?[0-9]+))(?:\s*[:.]\s*|\s+)(.+)"
)
PREFIX = re.compile(
    r"^(?:\[([A-Za-z]+)\]|\(([A-Za-z]+)\)|([A-Za-z]+)\s*[:·–-])\s*(.*)$"
)


def column(label):
    return KEYS.get(re.sub(r"[\s*'" + chr(96) + r"]", "", label).lower(), "")


def cells(line):
    return [
        s.strip().replace(r"\|", "|")
        for s in re.split(r"(?<!\\)\|", line.strip().strip("|"))
    ]


def section(heading):
    if re.fullmatch("[A-Z]{1,12}", heading):
        return heading, heading
    m = PREFIX.match(heading)
    if m:
        return next(x for x in m.groups()[:3] if x).upper(), m[4] or heading
    m = re.match(r"(.+?)\s*[\[(]([A-Z]+)[\])]$", heading)
    return (m[2], m[1]) if m else ("", heading)


def task_text(text):
    values = {}
    check = CHECK.match(text)
    if check:
        values["status"] = "완료" if check[1].lower() == "x" else "예정"
        text = check[2]
    match = IDENT.match(text)
    if match:
        values["code"] = match[1] or match[2]
        text = match[3]
    values["title"] = text.strip()
    return values


def parse(source, mappings):
    lines = source.lstrip("\ufeff").expandtabs(4).splitlines()
    headings = []
    stack = []
    tables = []
    rows = []
    fence = ""
    last = None

    def add(raw, parent=None):
        nonlocal last
        last = None
        if not raw.get("title"):
            return
        path = [h[1] for h in headings if h[2] is None]
        last = len(rows)
        rows.append(
            dict(
                raw=raw, heading=path[-1] if path else "일반", path=path, parent=parent
            )
        )

    i = 0
    while i < len(lines):
        line = lines[i]
        i += 1
        stripped = line.strip()
        if fence:
            if stripped.startswith(fence):
                fence = ""
            continue
        if stripped.startswith((chr(96) * 3, "~~~")):
            fence = stripped[:3]
            last = None
            continue
        if not stripped:
            continue
        h = HEADING.match(line)
        if h:
            stack = []
            last = None
            level = len(h[1])
            headings = [v for v in headings if v[0] < level]
            text = h[2].strip()
            task_heading = re.match(r"^(?:작업|task)\s*[:：]\s*(.+)$", text, re.I)
            if (IDENT.match(text) or CHECK.match(text) or task_heading) and not any(
                REFERENCE.match(v[1]) for v in headings
            ):
                add(
                    task_text(task_heading[1] if task_heading else text),
                    next((v[2] for v in reversed(headings) if v[2] is not None), None),
                )
            headings.append((level, text, last))
            continue
        parent = next((v[2] for v in reversed(headings) if v[2] is not None), None)
        reference = any(REFERENCE.match(v[1]) for v in headings)
        if (
            "|" in line
            and i < len(lines)
            and "|" in lines[i]
            and all(re.fullmatch(r":?-+:?", x) for x in cells(lines[i]))
        ):
            stack = []
            last = None
            header = cells(line)
            auto = [column(s) for s in header]
            confident = (
                not reference
                and "title" in auto
                and (
                    any(
                        v in auto
                        for v in ("status", "code", "criteria", "kind", "uuid")
                    )
                    or any(
                        s.strip() in ("작업", "작업명", "할 일", "Task") for s in header
                    )
                )
            )
            key = str(len(tables))
            fields = mappings.get(key, auto if confident else [""] * len(header))
            if len(fields) != len(header) or any(
                k and k not in ALIASES for k in fields
            ):
                raise ValueError("표의 열 매핑을 확인하세요.")
            tables.append(dict(header=header, fields=fields))
            i += 1
            while i < len(lines) and "|" in lines[i] and not HEADING.match(lines[i]):
                values = cells(lines[i])
                i += 1
                add({k: v for k, v in zip(fields, values) if k and v}, parent)
            last = None
            continue
        if reference:
            continue
        bullet = ITEM.match(line)
        body = bullet[2].strip() if bullet else stripped
        prop = re.match(r"^(?:\*\*)?([^:：]{1,20})[:：]\s*(.*)", body)
        if (
            prop
            and last is not None
            and column(prop[1]) in set(ALIASES) - {"title"}
            and prop[2].removeprefix("**").strip()
        ):
            rows[last]["raw"][column(prop[1])] = prop[2].removeprefix("**").strip()
            continue
        if bullet:
            depth = len(bullet[1])
            while stack and stack[-1][0] >= depth:
                stack.pop()
            if (
                CHECK.match(body)
                or IDENT.match(body)
                or stack
                or parent is not None
                or (headings and not body.startswith(("[", "http")))
            ):
                add(task_text(body), stack[-1][1] if stack else parent)
                if last is not None:
                    stack.append((depth, last))
        elif not CHECK.match(stripped):
            last = None
            stack = []
        else:
            add(task_text(stripped), parent)
    for row in rows:
        parents = []
        p = row["parent"]
        while p is not None:
            parents.append(rows[p]["raw"]["title"])
            p = rows[p]["parent"]
        row["parents"] = parents[::-1]
    return tables, rows
