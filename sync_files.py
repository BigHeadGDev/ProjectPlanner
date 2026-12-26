"""Optional one-way projections. Never hold a planner write transaction during file I/O."""

import hashlib
import json
import msvcrt
import os
import sqlite3
import subprocess
import tempfile
import threading
from contextlib import closing, contextmanager
from pathlib import Path
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from reports import reports


def migrate_sync(db):
    db.execute("""CREATE TABLE outputs(folder TEXT PRIMARY KEY,project TEXT NOT NULL REFERENCES projects(id),
        manifest TEXT NOT NULL DEFAULT '{}',success TEXT)""")
    db.execute("""CREATE TABLE links(project TEXT NOT NULL REFERENCES projects(id),kind TEXT NOT NULL,
        root TEXT NOT NULL,folder TEXT UNIQUE REFERENCES outputs(folder),auto INTEGER NOT NULL,
        version INTEGER NOT NULL DEFAULT 1, synced INTEGER DEFAULT 0,requested INTEGER DEFAULT 0,
        error TEXT DEFAULT '', conflict TEXT,notice TEXT DEFAULT '',PRIMARY KEY(project,kind))""")
    for table in ("projects", "tasks", "categories", "task_events"):
        for op in ("INSERT", "UPDATE"):
            key = "id" if table == "projects" else "project_id"
            db.execute(f"""CREATE TRIGGER sync_{table}_{op} AFTER {op} ON {table}
                BEGIN UPDATE links SET version=version+1 WHERE project=NEW.{key}; END""")
    db.execute("PRAGMA user_version=5")


def validate(root):
    path = Path(root)
    if (
        not path.is_absolute()
        or path.drive.startswith("\\")
        or ":" in str(path)[2:]
        or ".." in path.parts
    ):
        raise ValueError("기존 로컬 폴더의 절대 경로를 입력하세요.")
    if any(
        p.rstrip(" .").lower() == ".git" or p.endswith((" ", ".")) for p in path.parts
    ):
        raise ValueError(".git 내부 또는 잘못된 경로입니다.")
    if any(
        (p / "HEAD").is_file() and (p / "objects").is_dir() and (p / "refs").is_dir()
        for p in (path, *path.parents)
    ):
        raise ValueError("Git 내부 폴더는 사용할 수 없습니다.")
    if (
        not path.is_dir()
        or path.resolve(strict=True) != path
        or any(p.is_junction() or p.is_symlink() for p in [path, *path.parents])
    ):
        raise ValueError("폴더를 찾을 수 없거나 링크 경로입니다.")
    return path


def safe(path):
    if path.is_symlink() or path.is_junction() or path.resolve() != path:
        raise ValueError(f"링크 경로 차단: {path.name}")
    if (
        path.is_dir()
        and (path / "HEAD").is_file()
        and (path / "objects").is_dir()
        and (path / "refs").is_dir()
    ):
        raise ValueError("Git 내부 폴더는 사용할 수 없습니다.")
    return path


def git_notice(root):
    def git(*args):
        return subprocess.run(
            [
                "git",
                "--no-optional-locks",
                "-c",
                "core.fsmonitor=false",
                "-C",
                str(root),
                *args,
            ],
            capture_output=True,
            timeout=4,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )

    try:
        if git("rev-parse", "--is-inside-work-tree").returncode:
            return "Git 저장소를 확인하지 못했습니다."
        tracked = git("ls-files", "--", ".planner")
        if tracked.stdout:
            return "주의 · .planner 안에 Git 추적 파일이 있습니다."
        if (
            tracked.returncode
            or git("check-ignore", "-q", "--", ".planner/").returncode
        ):
            return "주의 · .planner/ Git 제외 설정을 확인하세요."
        return ".planner/ Git 제외 확인"
    except (OSError, subprocess.TimeoutExpired):
        return "Git 확인 불가 · 추적 및 제외 상태를 직접 확인하세요."


def digest(data):
    return hashlib.sha256(data).hexdigest()


def current(path):
    try:
        return digest(safe(path).read_bytes())
    except FileNotFoundError:
        return None


def atomic(path, data, expected):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        tmp = Path(f.name)
        try:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
            f.close()
            if current(path) != expected:
                raise ValueError(f"{path.name} 쓰기 중 외부 변경")
            if expected is None:
                tmp.rename(path)  # Windows rename fails if destination appeared
            else:
                tmp.replace(path)
        finally:
            f.close()
            tmp.unlink(missing_ok=True)


class Command(BaseModel):
    action: Literal["connect", "disconnect", "run", "open", "keep", "replace"]
    root: str = ""
    auto: bool = False
    decisions: bool = False
    token: str = ""


class Sync:
    def __init__(self, root, database, now):
        self.root, self.database, self.now = root, database, now
        self.lock = threading.Lock()
        self.stop = threading.Event()
        self.active = None
        self.router = APIRouter(prefix="/api/projects/{project}/sync")
        self.router.add_api_route("", self.status, methods=["GET"])
        self.router.add_api_route("/{kind}", self.command, methods=["POST"])

    @contextmanager
    def exclusive(self):
        # A development server on another port can use the same planner home.
        with self.lock, (self.root / "sync.lock").open("a+b") as handle:
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
            try:
                yield
            finally:
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)

    def status(self, project: UUID):
        with self.database() as db:
            result = {}
            for r in db.execute(
                "SELECT links.*,manifest,success FROM links JOIN outputs USING(folder) WHERE links.project=?",
                (str(project),),
            ):
                row = dict(r)
                row["manifest"] = json.loads(row["manifest"])
                row["conflict"] = json.loads(row["conflict"] or "null")
                row["running"] = self.active == r["folder"]
                result[row["kind"]] = row
            return result

    def command(self, project: UUID, kind: Literal["ai", "records"], data: Command):
        pid = str(project)
        try:
            with self.exclusive():
                with self.database() as db:
                    if db.execute("SELECT 1 FROM project_state WHERE project_id=? AND deleted_at IS NOT NULL", (pid,)).fetchone():
                        raise ValueError("휴지통에 있는 프로젝트입니다.")
                if data.action == "connect":
                    root = validate(data.root.strip())
                    folder = safe(root / (".planner" if kind == "ai" else pid))
                    name = os.path.normcase(str(folder))
                    notice = git_notice(root) if kind == "ai" else ""
                    with self.database() as db:
                        if not db.execute(
                            "SELECT 1 FROM projects WHERE id=?", (pid,)
                        ).fetchone():
                            raise ValueError("잘못된 프로젝트")
                        db.execute(
                            "INSERT OR IGNORE INTO outputs(folder,project) VALUES(?,?)",
                            (name, pid),
                        )
                        if (
                            db.execute(
                                "SELECT project FROM outputs WHERE folder=?", (name,)
                            ).fetchone()[0]
                            != pid
                        ):
                            raise ValueError("다른 프로젝트에 연결된 폴더입니다.")
                        db.execute(
                            """INSERT OR REPLACE INTO links(project,kind,root,folder,auto,notice,decisions) VALUES(?,?,?,?,?,?,?)""",
                            (
                                pid,
                                kind,
                                str(root),
                                name,
                                data.auto,
                                notice,
                                data.decisions,
                            ),
                        )
                    return
                with self.database() as db:
                    link = db.execute(
                        "SELECT * FROM links WHERE project=? AND kind=?", (pid, kind)
                    ).fetchone()
                    if not link:
                        raise ValueError("연결을 먼저 저장하세요.")
                    key = link["folder"]
                    if data.action == "disconnect":
                        db.execute("DELETE FROM links WHERE folder=?", (key,))
                        return
                    if data.action == "run":
                        db.execute(
                            "UPDATE links SET requested=1,error='',conflict=NULL WHERE folder=?",
                            (key,),
                        )
                        return
                folder = self.folder(link)
                if data.action == "open":
                    if not folder.is_dir():
                        raise ValueError("먼저 동기화하세요.")
                    os.startfile(folder)
                    return
                conflict = json.loads(link["conflict"] or "null")
                if not conflict or conflict["token"] != data.token:
                    raise ValueError("충돌 상태를 다시 확인하세요.")
                if data.action == "keep":
                    with self.database() as db:
                        db.execute(
                            "UPDATE links SET auto=0,requested=0,error='외부 파일 유지 · 자동 중지',conflict=NULL WHERE folder=?",
                            (key,),
                        )
                    return
                self.run(link, conflict)
        except (ValueError, OSError, sqlite3.Error) as e:
            raise HTTPException(409, str(e)) from e

    def folder(self, link):
        root = validate(link["root"])
        folder = root / (
            ".planner" if link["kind"] == "ai" else str(UUID(link["project"]))
        )
        if os.path.normcase(str(folder)) != link["folder"]:
            raise ValueError("출력 경로 불일치")
        return safe(folder)

    def snapshot(self, link):
        with closing(sqlite3.connect(self.root / "planner.sqlite3")) as db:
            db.row_factory = sqlite3.Row
            db.execute("BEGIN")
            manifest = json.loads(
                db.execute(
                    "SELECT manifest FROM outputs WHERE folder=?", (link["folder"],)
                ).fetchone()[0]
            )
            files = reports(
                db, link["project"], link["kind"] == "records", bool(link["decisions"])
            )
            return manifest, files

    def journal(self, key, manifest):
        with self.database() as db:
            db.execute(
                "UPDATE outputs SET manifest=? WHERE folder=?",
                (json.dumps(manifest), key),
            )

    def run(self, link, approval=None):
        key = self.active = link["folder"]
        conflict = None
        name = ""
        try:
            folder = self.folder(link)
            folder.mkdir(exist_ok=True)
            manifest, files = self.snapshot(link)
            identity = safe(folder / "tasks.json")
            if identity.exists():
                try:
                    owner = json.loads(identity.read_bytes())["project"]["id"]
                except (ValueError, KeyError, TypeError):
                    owner = None
                if owner and owner != link["project"]:
                    raise ValueError(
                        "tasks.json이 다른 프로젝트 소유입니다. 다른 폴더를 연결하세요."
                    )
            # Check all paths before publishing. A pending hash allows recovery after a crash between rename and journal commit.
            plan = []
            for name, data in files.items():
                path = folder / name
                safe(path.parent).mkdir(exist_ok=True)
                actual = current(path)
                info = manifest.get(name, {})
                wanted = digest(data)
                if actual and actual == info.get("pending"):
                    info = {"hash": actual, "success": self.now()}
                    manifest[name] = info
                previous = info.get("hash")
                if actual != previous:
                    if (
                        approval
                        and approval["name"] == name
                        and approval["actual"] == actual
                    ):
                        if actual:
                            backup = path.with_name(
                                path.name + "." + uuid4().hex + ".bak"
                            )
                            original = path.read_bytes()
                            if digest(original) != actual:
                                raise ValueError("외부 파일이 다시 변경됐습니다.")
                            atomic(backup, original, None)
                        manifest[name] = {**info, "pending": wanted}
                        self.journal(key, manifest)
                        atomic(path, data, actual)
                        manifest[name] = {"hash": wanted, "success": self.now()}
                        self.journal(key, manifest)
                        continue
                    conflict = dict(
                        name=name, actual=actual, expected=previous, token=str(uuid4())
                    )
                    raise ValueError(
                        "외부 변경 또는 삭제" if previous else "기존 미관리 파일"
                    )
                if actual != wanted:
                    plan.append((name, actual, wanted))
                elif "pending" in info:
                    info.pop("pending")
            for name, actual, wanted in plan:
                manifest.setdefault(name, {})["pending"] = wanted
            if plan:
                self.journal(key, manifest)
            for name, actual, wanted in plan:
                atomic(folder / name, files[name], actual)
                manifest[name] = {"hash": wanted, "success": self.now()}
            with self.database() as db:
                db.execute(
                    "UPDATE outputs SET manifest=?,success=? WHERE folder=?",
                    (json.dumps(manifest), self.now(), key),
                )
                db.execute(
                    "UPDATE links SET synced=?,requested=0,error='',conflict=NULL WHERE folder=?",
                    (link["version"], key),
                )
        except Exception as e:
            with self.database() as db:
                db.execute(
                    "UPDATE links SET error=?,conflict=? WHERE folder=?",
                    (
                        (name + " · " if name else "") + str(e),
                        json.dumps(conflict),
                        key,
                    ),
                )
        finally:
            self.active = None

    def cycle(self, first=False):
        with self.exclusive():
            if self.stop.is_set():
                return
            if hasattr(self, "exchange"):
                self.exchange.cycle()
            with closing(sqlite3.connect(self.root / "planner.sqlite3")) as db:
                db.row_factory = sqlite3.Row
                links = db.execute(
                    """SELECT * FROM links WHERE NOT EXISTS (
                        SELECT 1 FROM project_state WHERE project_id=links.project AND deleted_at IS NOT NULL
                    ) AND (requested OR (auto AND (version!=synced OR ?))) AND (error='' OR ?)""",
                    (first, first),
                ).fetchall()
            for link in links:
                if self.stop.is_set():
                    return
                self.run(link)

    def worker(self):
        first = True
        while not self.stop.wait(1):
            try:
                self.cycle(first)
            except (sqlite3.Error, OSError):
                pass
            else:
                first = False

    def start(self):
        self.stop.clear()
        self.thread = threading.Thread(target=self.worker)
        self.thread.start()

    def finish(self):
        self.stop.set()
        self.thread.join()
