"""Local, text-only recognition. No Markdown or HTML rendering."""

import html
import re
from collections import Counter


ALIASES = {
    "parent_code": "상위id",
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
MULTI_PREFIX = re.compile(
    r"^\[?([A-Z]+(?:\s*[/,&–—-]\s*[A-Z]+)+)\]?\s*(?:[:·]\s*|\s+)(.+)$"
)
NOTE = re.compile(r"^\[?([A-Za-z]+[-_]?[0-9]+)\]?\s*[:：]\s*(.+)$")
MENTION = re.compile(r"(?<![A-Za-z0-9])([A-Za-z]+[-_]?[0-9]+)(?![A-Za-z0-9])")


def column(label):
    return KEYS.get(re.sub(r"[\s*'" + chr(96) + r"]", "", label).lower(), "")


def cells(line):
    return [
        s.strip().replace(r"\|", "|")
        for s in re.split(r"(?<!\\)\|", line.strip().strip("|"))
    ]


def section(heading, task_prefix=None):
    mixed = MULTI_PREFIX.match(heading)
    if mixed:
        codes = re.findall("[A-Z]+", mixed[1])
        return (task_prefix if task_prefix in codes else "", mixed[2])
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


def scan_tables(lines, mappings):
    """Identify table boundaries before interpreting any bullets in a section."""
    section_id = 0
    table_sections = set()
    headings = []
    blocks = {}
    tables = []
    fence = ""
    i = 0
    while i < len(lines):
        line = lines[i]
        i += 1
        stripped = line.strip()
        if fence:
            lines[i - 1] = ""
            if stripped.startswith(fence):
                fence = ""
            continue
        if stripped.startswith((chr(96) * 3, "~~~")):
            fence = stripped[:3]
            lines[i - 1] = ""
            continue
        if not stripped:
            continue
        h = HEADING.match(line)
        if h:
            section_id = i
            level = len(h[1])
            headings = [v for v in headings if v[0] < level]
            headings.append((level, h[2].strip()))
            continue
        reference = any(REFERENCE.match(v[1]) for v in headings)
        if (
            "|" in line
            and i < len(lines)
            and "|" in lines[i]
            and all(re.fullmatch(r":?-+:?", x) for x in cells(lines[i]))
        ):
            start = i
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
            if confident or "title" in fields:
                table_sections.add(section_id)
            records = []
            i += 1
            while i < len(lines) and "|" in lines[i] and not HEADING.match(lines[i]):
                values = cells(lines[i])
                i += 1
                raw = {k: v for k, v in zip(fields, values) if k and v}
                if raw.get("title"):
                    records.append(raw)
            blocks[start] = (i, records)
    return tables, blocks, table_sections


def parse(source, mappings):
    lines = source.lstrip("\ufeff").expandtabs(4).splitlines()
    tables, blocks, table_sections = scan_tables(lines, mappings)
    explicit = Counter(
        raw["code"]
        for _, records in blocks.values()
        for raw in records
        if raw.get("code")
    )
    for line in lines:
        bullet = ITEM.match(line)
        body = bullet[2] if bullet else line.strip()
        if CHECK.match(body) and (code := task_text(body).get("code")):
            explicit[code] += 1
    headings = []
    stack = []
    rows = []
    notes = {}
    last = None
    section_id = 0
    single_title = sum(bool(re.match(r"^ {0,3}#\s", line)) for line in lines) == 1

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

    def reference_note(body):
        match = NOTE.match(body)
        if not match or match[1] not in explicit:
            leading = IDENT.match(body)
            return bool(leading and (leading[1] or leading[2]) in explicit)
        code, text = match.groups()
        # Other document IDs and additional labelled clauses make attribution ambiguous.
        if explicit[code] == 1 and not any(
            m[1] != code
            and (m[1] in explicit or text[m.end() :].lstrip().startswith((":", "：")))
            for m in MENTION.finditer(text)
        ):
            notes.setdefault(code, []).append(text)
        return True

    i = 0
    while i < len(lines):
        line = lines[i]
        i += 1
        stripped = line.strip()
        if not stripped:
            continue
        h = HEADING.match(line)
        if h:
            section_id = i
            stack = []
            last = None
            level = len(h[1])
            headings = [v for v in headings if v[0] < level]
            text = h[2].strip()
            task_heading = re.match(r"^(?:작업|task)\s*[:：]\s*(.+)$", text, re.I)
            document_title = level == 1 and single_title and bool(table_sections)
            if not any(REFERENCE.match(v[1]) for v in headings) and (
                task_heading
                or CHECK.match(text)
                or (
                    not document_title
                    and IDENT.match(text)
                    and not reference_note(text)
                )
            ):
                add(
                    task_text(task_heading[1] if task_heading else text),
                    next((v[2] for v in reversed(headings) if v[2] is not None), None),
                )
            headings.append((level, text, last))
            continue
        parent = next((v[2] for v in reversed(headings) if v[2] is not None), None)
        if i in blocks:
            i, records = blocks[i]
            for raw in records:
                add(raw, parent)
            stack = []
            last = None
            continue
        if any(REFERENCE.match(v[1]) for v in headings):
            continue
        bullet = ITEM.match(line)
        body = bullet[2].strip() if bullet else stripped
        if not CHECK.match(body) and reference_note(body):
            last = None
            stack = []
            continue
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
            if CHECK.match(body) or (
                section_id not in table_sections
                and (
                    IDENT.match(body)
                    or stack
                    or parent is not None
                    or not body.startswith(("[", "http"))
                )
            ):
                add(task_text(body), stack[-1][1] if stack else parent)
                if last is not None:
                    stack.append((depth, last))
        elif not CHECK.match(stripped):
            last = None
            stack = []
        else:
            add(task_text(stripped), parent)
    counts = Counter(row["raw"].get("code") for row in rows)
    for row in rows:
        code = row["raw"].get("code")
        if code in notes and counts[code] == 1:
            row["notes"] = list(dict.fromkeys(notes[code]))
        parents = []
        p = row["parent"]
        while p is not None:
            parents.append(rows[p]["raw"]["title"])
            p = rows[p]["parent"]
        row["parents"] = parents[::-1]
    if source.lstrip("\ufeff").startswith("<!-- ProjectPlanner table v1 -->"):
        for row in rows:
            row["raw"] = {
                k: html.unescape(v.replace("<br>", "\n")) for k, v in row["raw"].items()
            }
            row["heading"] = html.unescape(row["heading"])
    return tables, rows
