"""Consistent offline snapshots and transactional replacement of planner data."""

import io
import os
import json
import sqlite3
import threading
import zipfile
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from sync_files import atomic, current, digest, safe
from sync_files import validate as directory
from transfer import TABLES, dump, insert, require, validate

LIMIT = 256 * 1024 * 1024
VERSION = 8
APP = "ProjectPlanner/8"


def memory():
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA trusted_schema=OFF")
    db.execute("PRAGMA foreign_keys=ON")
    return db


def check(db):
    require(
        db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        and not db.execute("PRAGMA foreign_key_check").fetchone(),
        "SQLite 무결성 검사 실패",
    )


def unpack(blob, upgrade):
    require(len(blob) <= LIMIT + 1048576, "백업 크기 제한 초과")
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        require(
            sorted(z.namelist()) == ["manifest.json", "planner.sqlite3"],
            "허용되지 않은 ZIP 구성입니다.",
        )
        require(z.getinfo("planner.sqlite3").file_size <= LIMIT, "복원 DB 한도 256 MiB를 초과했습니다.")
        for f in z.infolist():
            require(
                f.orig_filename == f.filename
                and not f.flag_bits & 1
                and f.compress_type in (0, 8)
                and f.file_size <= (16384 if f.filename == "manifest.json" else LIMIT)
                and f.file_size <= max(1, f.compress_size) * 300,
                "비정상 압축 파일입니다.",
            )
        meta = json.loads(z.read("manifest.json"))
        require(
            meta["format"] == "ProjectPlanner.backup"
            and type(meta["version"]) is int
            and type(meta["schema"]) is int
            and meta["version"] == 1
            and 1 <= meta["schema"] <= VERSION,
            "지원하지 않는 백업 버전입니다.",
        )
        datetime.fromisoformat(meta["created"])
        raw = z.read("planner.sqlite3")
    require(digest(raw) == meta["sha256"], "백업 해시가 일치하지 않습니다.")
    with closing(memory()) as db, closing(memory()) as reference:
        db.deserialize(raw)
        db.execute("PRAGMA trusted_schema=OFF")
        require(db.execute("PRAGMA user_version").fetchone()[0] == meta["schema"])
        upgrade(reference, meta["schema"])

        def schema(conn):
            return {
                (r[0], r[1]): " ".join(r[2].split())
                for r in conn.execute(
                    "SELECT type,name,sql FROM sqlite_schema WHERE sql IS NOT NULL"
                )
            }

        require(schema(db) == schema(reference), "DB 스키마가 일치하지 않습니다.")
        check(db)
        upgrade(db)
        check(db)
        projects = [
            dump(db, row[0])
            for row in db.execute("SELECT id FROM projects ORDER BY rowid")
        ]
        for data in projects:
            pid = validate(db, data)
            state = db.execute("SELECT * FROM project_state WHERE project_id=?", (pid,)).fetchone()
            if state:
                data["state"] = dict(state)
        selected = db.execute(
            "SELECT project_id FROM selection WHERE slot=1"
        ).fetchone()[0]
        return meta, projects, selected


def pack(path, kind):
    with closing(sqlite3.connect(path)) as source, closing(memory()) as target:
        source.backup(target)
        check(target)
        version = target.execute("PRAGMA user_version").fetchone()[0]
        raw = target.serialize()
    require(len(raw) <= LIMIT, "백업 DB 한도 256 MiB를 초과했습니다.")
    meta = dict(
        format="ProjectPlanner.backup",
        version=1,
        app=APP,
        schema=version,
        created=datetime.now(timezone.utc).isoformat(),
        kind=kind,
        sha256=digest(raw),
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.json", json.dumps(meta))
        z.writestr("planner.sqlite3", raw)
    return buffer.getvalue(), meta


class Backups:
    def __init__(self, root, database, sync, upgrade):
        self.root, self.database, self.sync, self.upgrade = (
            root,
            database,
            sync,
            upgrade,
        )
        self.file = root / "planner.sqlite3"
        self.config = root / "backup-settings.json"
        self.lock = threading.RLock()
        self.stop = threading.Event()
        self.error = ""
        self.checked = None
        self.settings = {"auto": True, "path": "", "owned": []}
        if self.config.exists():
            try:
                config = json.loads(self.config.read_bytes())
                require(
                    isinstance(config, dict)
                    and isinstance(config["owned"], list)
                    and isinstance(config["path"], str)
                    and type(config["auto"]) is bool
                )
                self.settings.update(config)
            except (OSError, ValueError, KeyError):
                self.settings["auto"] = False
                self.error = "백업 설정 읽기 실패 · 경로와 설정을 다시 저장하세요."

    def save(self, **updates):
        settings = self.settings | updates
        atomic(self.config, json.dumps(settings).encode(), current(self.config))
        self.settings = settings

    def folder(self):
        if self.settings["path"]:
            return directory(self.settings["path"])
        path = safe(self.root / "backups")
        path.mkdir(exist_ok=True)
        return directory(str(path))

    def create(self, kind):
        folder = self.folder()
        blob, meta = pack(self.file, kind)
        path = (
            folder / f"Planner-{kind}-{datetime.now():%Y%m%d-%H%M%S}-{uuid4().hex}.zip"
        )
        atomic(path, blob, None)
        require(current(path) == digest(blob))
        unpack(blob, self.upgrade)
        return path, meta

    def before_upgrade(self):
        if self.file.exists():
            with closing(sqlite3.connect(self.file)) as db:
                v = db.execute("PRAGMA user_version").fetchone()[0]
            if 0 < v < VERSION:
                self.create("migration")

    def auto(self, today=None):
        today = today or datetime.now().date().isoformat()
        with self.lock:
            if not self.settings["auto"] or self.settings.get("day") == today:
                return
            stamp = self.file.stat().st_mtime_ns
            if self.checked == (today, stamp):
                return
            # Exclude bookkeeping written by sync itself.
            with closing(sqlite3.connect(self.file)) as db:
                db.execute("BEGIN")
                if (
                    not self.settings.get("fingerprint")
                    and not db.execute("SELECT 1 FROM projects").fetchone()
                ):
                    return
                from hashlib import sha256

                h = sha256()
                for table in TABLES + ("selection", "project_state", "inbox"):
                    for row in db.execute(f"SELECT * FROM {table} ORDER BY rowid"):
                        h.update(json.dumps(row, ensure_ascii=False).encode())
                for row in db.execute(
                    "SELECT project,kind,root,auto,decisions,exchange FROM links ORDER BY project,kind"
                ):
                    h.update(json.dumps(row).encode())
                fingerprint = h.hexdigest()
            if fingerprint == self.settings.get("fingerprint"):
                self.checked = (today, stamp)
                return
            path, meta = self.create("auto")
            owned = self.settings["owned"] + [[str(path), current(path)]]
            self.save(
                day=today, fingerprint=fingerprint, owned=owned, success=meta["created"]
            )
            for name, checksum in owned[:-14]:
                old = Path(name)
                if (
                    old.parent == path.parent
                    and old.name.startswith("Planner-auto-")
                    and old.suffix == ".zip"
                    and current(old) == checksum
                ):
                    old.unlink()
            self.save(owned=owned[-14:])
            self.error = ""

    def worker(self):
        while True:
            try:
                self.auto()
            except Exception as exc:
                self.error = str(exc)
            if self.stop.wait(60):
                break

    def start(self):
        self.stop.clear()
        self.thread = threading.Thread(target=self.worker, daemon=True)
        self.thread.start()

    def finish(self):
        self.stop.set()
        self.thread.join()
        try:
            self.auto()
        except Exception as exc:
            self.error = str(exc)

    def status(self):
        with self.lock:
            rows = []
            try:
                folder = self.folder()
                for path in sorted(
                    folder.glob("Planner-*.zip"),
                    key=lambda p: p.stat().st_mtime,
                    reverse=True,
                ):
                    try:
                        with zipfile.ZipFile(safe(path)) as z:
                            require(z.getinfo("manifest.json").file_size <= 16384)
                            meta = json.loads(z.read("manifest.json"))
                            require(
                                meta["format"] == "ProjectPlanner.backup"
                                and type(meta["kind"]) is str
                            )
                            datetime.fromisoformat(meta["created"])
                            rows.append(
                                dict(
                                    name=path.name,
                                    created=meta["created"],
                                    kind=meta["kind"],
                                    size=path.stat().st_size,
                                    too_large=(path.stat().st_size > LIMIT+1048576 or
                                               z.getinfo("planner.sqlite3").file_size > LIMIT),
                                )
                            )
                    except Exception:
                        continue
            except Exception as exc:
                self.error = str(exc)
            return dict(
                path=self.settings["path"],
                default=str(self.root / "backups"),
                auto=self.settings["auto"],
                success=self.settings.get("success"),
                error=self.error,
                windows=os.name=="nt",
                db_size=self.file.stat().st_size,
                limit=LIMIT,
                files=rows,
            )

    def purge(self, targets):
        # Same lock order as restore. Reject stale confirmations, including
        # a project restored and trashed again while the dialog was open.
        with self.lock, self.sync.exclusive(), self.database() as db:
            for pid, stamp in targets.items():
                require(db.execute(
                    "SELECT 1 FROM project_state WHERE project_id=? AND deleted_at=?",
                    (pid, stamp),
                ).fetchone())
            self.create("safety")
            db.execute("PRAGMA defer_foreign_keys=ON")
            for pid in targets:
                for table in ("links", "outputs"):
                    db.execute(f"DELETE FROM {table} WHERE project=?", (pid,))
                for table in ("project_state", *reversed(TABLES)):
                    key = "id" if table == "projects" else "project_id"
                    db.execute(f"DELETE FROM {table} WHERE {key}=?", (pid,))
            check(db)

    def restore(self, projects, selected):
        # Lock order matches the sync worker. BEGIN IMMEDIATE excludes every
        # other writer while a second read connection backs up committed data.
        with self.lock, self.sync.exclusive(), self.database() as db:
            safety, _ = self.create("safety")
            db.execute("PRAGMA defer_foreign_keys=ON")
            for table in ("links", "outputs", "project_state", "selection", *reversed(TABLES)):
                db.execute(f"DELETE FROM {table}")
            for data in projects:
                insert(db, data)
                if state := data.get("state"):
                    db.execute("INSERT INTO project_state VALUES(:project_id,:opened,:deleted_at)", state)
            db.execute("INSERT INTO selection VALUES(1,?)", (selected,))
            check(db)
        return safety.name
