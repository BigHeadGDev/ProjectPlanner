"""Focused parser and read-only import plan regressions using synthetic data."""

import unittest
import sqlite3
from uuid import uuid4

from categories import migrate_categories
from imports import Document, migrate_imports, plan
from tasks import migrate_tasks
from markdown_tasks import parse


HEADER = "| ID | 작업 | 상태 | 완료 기준 |\n|---|---|---|---|\n"
ROADMAP = f"""# Studio9 release
## WX · Layout
- General notes before a table
{HEADER}| WX01 | Grid | 진행 | Resize |
- WX01: Keep both margins
- Design details
- TMP18: Sample data
## WX · Details
{HEADER}| WX02 | Icons | 완료 | Review |
- WX02: See WX01 too
## MN–OP · Release
{HEADER}| MN01 | Package | 확인 | Test |
| OP09 | Publish | 후보 | Sign |
- MN01: Check signature. OP09: Check publication
- [ ] Manual sign-off
## Environment
| ID | Title | Status |
|---|---|---|
| SDK2 | Runtime | Ready |
- Not a task
"""


class Recognition(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.row_factory = sqlite3.Row
        self.db.execute("CREATE TABLE projects(id TEXT PRIMARY KEY, archived_at TEXT)")
        migrate_tasks(self.db)
        migrate_categories(self.db)
        migrate_imports(self.db)

    def preview(self, source, **options):
        return plan(
            self.db,
            Document(source=source, filename="sample.md", session=uuid4(), **options),
        )["rows"]

    def test_table_scope_and_notes(self):
        rows = self.preview(ROADMAP)
        self.assertEqual(
            [r["code"] for r in rows[:4]], ["WX01", "WX02", "MN01", "OP09"]
        )
        self.assertEqual([r["group"] for r in rows[:4]], ["WX", "WX", "MN", "OP"])
        self.assertEqual([r["type"] for r in rows], ["신규"] * 5)
        self.assertEqual(rows[4]["fields"]["title"], "Manual sign-off")
        self.assertEqual(rows[0]["fields"]["status"], "진행 중")
        self.assertEqual(rows[0]["fields"]["criteria"], "Resize")
        self.assertEqual(rows[0]["notes"], ["Keep both margins"])
        self.assertNotIn("memo", rows[0]["fields"])
        self.assertFalse(any("notes" in r for r in rows[1:]))

    def test_memo_is_explicit_additive_and_repeatable(self):
        pid, gid, tid = [str(uuid4()) for _ in range(3)]
        self.db.execute("INSERT INTO projects(id) VALUES(?)", (pid,))
        self.db.execute(
            "INSERT INTO categories(id,project_id,name,code,position) VALUES(?,?,'Layout','WX',1)",
            (gid, pid),
        )
        self.db.execute(
            """INSERT INTO tasks(id,project_id,category_id,code,title,memo,position,created_at,updated_at)
                        VALUES(?,?,?,'WX01','Grid','Existing',1,'','')""",
            (tid, pid, gid),
        )

        def proposed(append):
            return self.preview(
                ROADMAP, project=pid, choices={"0": {"append_notes": append}}
            )[0]["fields"]["memo"]

        self.assertEqual(proposed(False), "Existing")
        self.assertEqual(proposed(True), "Existing\nKeep both margins")
        self.db.execute("UPDATE tasks SET memo=?", (proposed(True),))
        self.assertEqual(proposed(True), "Existing\nKeep both margins")

    def test_real_duplicates_remain_conflicts(self):
        row = "| K01 | Example | 예정 | Check |\n"
        for duplicate in (row, "- [x] K01 Example\n"):
            rows = self.preview(HEADER + row + duplicate + "- K01: Unclear")
            self.assertEqual([r["type"] for r in rows], ["충돌", "충돌"])
            self.assertFalse(any("notes" in r for r in rows))

    def test_non_table_lists_and_heading_hierarchy(self):
        for prefix in ("", "# Outline\n"):
            _, rows = parse(
                prefix + "- Parent\n  - Child\n- [x] Done\n  - [ ] Follow up", {}
            )
            self.assertEqual([r["parent"] for r in rows], [None, 0, None, 2])
        _, rows = parse(
            "# Plan\n## [XX] Features\n### XX02 Draft\n- [ ] Detail\n## Later\n- Publish",
            {},
        )
        self.assertEqual([r["parent"] for r in rows], [None, 0, None])
        _, rows = parse(ROADMAP + "## Other\n- Plan\n  - Next", {})
        self.assertEqual(rows[-1]["parent"], len(rows) - 2)
