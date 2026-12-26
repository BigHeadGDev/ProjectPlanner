import hashlib
import logging
from logging.handlers import RotatingFileHandler
import http.client
import json
import os
import socket
import sys
import sqlite3
import exchange
import threading
import time
import webbrowser
from contextlib import asynccontextmanager, closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID, uuid4

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict

import decisions
from updates import Updates
from backups import Backups
from categories import migrate_categories
from data_api import routes
from imports import import_router, migrate_imports
from sync_files import Sync, migrate_sync
from tasks import migrate_tasks, task_router

VERSION = "1.5.2"
HOST = "127.0.0.1"
PORT = int(os.getenv("PLANNER_PORT", "47821"))
URL = f"http://{HOST}:{PORT}"
ROOT = Path(
    os.getenv("PLANNER_HOME") or Path(os.environ["LOCALAPPDATA"]) / "ProjectPlanner"
).resolve()
INSTANCE = hashlib.sha256(str(ROOT).lower().encode()).hexdigest()
DIST = Path(__file__).parent / "dist"


@asynccontextmanager
async def lifespan(app):
    log = logging.getLogger("planner")
    handler = RotatingFileHandler(ROOT / "diagnostics.log", maxBytes=512*1024,
                                  backupCount=2, encoding="utf8", delay=True)
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    log.addHandler(handler)
    sync.start()
    backups.start()
    try:
        yield
    finally:
        sync.stop.set()
        backups.stop.set()
        sync.finish()
        backups.finish()
        log.removeHandler(handler)
        handler.close()


app = FastAPI(openapi_url=None, lifespan=lifespan)
desktop = False


@contextmanager
def database():
    with closing(sqlite3.connect(ROOT / "planner.sqlite3")) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        db.execute("BEGIN IMMEDIATE")
        yield db


def migrate():
    ROOT.mkdir(parents=True, exist_ok=True)
    backups.before_upgrade()
    with database() as db:
        upgrade(db)


def upgrade(db, target=8):
    version = db.execute("PRAGMA user_version").fetchone()[0]
    if version == 0:
        db.execute("""CREATE TABLE projects(
                id TEXT PRIMARY KEY, name TEXT NOT NULL, created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL, archived_at TEXT)""")
        db.execute(
            "CREATE TABLE selection(slot INTEGER PRIMARY KEY CHECK(slot=1), project_id TEXT REFERENCES projects(id))"
        )
        db.execute("INSERT INTO selection VALUES(1, NULL)")
        db.execute("PRAGMA user_version = 1")
        version = 1
    if target == 1:
        return
    if version == 1:
        migrate_tasks(db)
        version = 2
    if target == 2:
        return
    if version == 2:
        migrate_categories(db)
        version = 3
    if target == 3:
        return
    if version == 3:
        migrate_imports(db)
        version = 4
    if target == 4:
        return
    if version == 4:
        migrate_sync(db)
        version = 5
    if target == 5:
        return
    if version == 5:
        decisions.migrate(db)
        version = 6
    if target == 6:
        return
    if version == 6:
        db.execute("""CREATE TABLE project_state(
            project_id TEXT PRIMARY KEY REFERENCES projects(id),
            opened INTEGER, deleted_at TEXT)""")
        db.execute("""INSERT INTO project_state(project_id,opened)
            SELECT project_id,1 FROM selection WHERE project_id IS NOT NULL""")
        db.execute("""CREATE TRIGGER remember_open AFTER UPDATE OF project_id ON selection
            WHEN NEW.project_id IS NOT NULL BEGIN
            INSERT INTO project_state(project_id,opened)
            VALUES(NEW.project_id,(SELECT COALESCE(MAX(opened),0)+1 FROM project_state))
            ON CONFLICT(project_id) DO UPDATE SET opened=excluded.opened;
            END""")
        db.execute("PRAGMA user_version=7")
        version=7
    if target==7:return
    if version==7:
        exchange.migrate(db)
    elif version != 8:
        raise RuntimeError("지원하지 않는 DB 버전입니다. 프로그램 버전을 확인하세요.")


@app.middleware("http")
async def local_only(request: Request, call_next):
    if request.headers.get("host") != f"{HOST}:{PORT}" or (
        request.method != "GET" and request.headers.get("origin") != URL
    ):
        from fastapi.responses import Response

        return Response(status_code=403)
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Frame-Options"] = "DENY"
    return response


EXIT_FLAG = ROOT / "exit-on-close"


FORGET_WINDOW = ROOT / "forget-window"
updates = Updates(ROOT, VERSION)
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
APP_ID = "BigHeadGDev.ProjectPlanner"


def startup(enabled=None):
    if not desktop or not getattr(sys, "frozen", False):
        return None
    import winreg
    exe = Path(sys.executable)
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            rf"Software\Microsoft\Windows\CurrentVersion\Uninstall\{APP_ID}_is1") as record:
            location = winreg.QueryValueEx(record, "InstallLocation")[0]
    except FileNotFoundError:
        return None
    if exe != Path(location) / "ProjectPlanner.exe":
        return None
    command = f'"{exe}"'
    if enabled is None or not enabled:
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
                if winreg.QueryValueEx(key, APP_ID)[0] != command:
                    return False
        except FileNotFoundError:
            return False
        if enabled is None:
            return True
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
        if enabled:
            winreg.SetValueEx(key, APP_ID, 0, winreg.REG_SZ, command)
        else:
            winreg.DeleteValue(key, APP_ID)
    return enabled


@app.get("/api/window")
def window_preferences():
    return {"exit": EXIT_FLAG.exists(), "remember": not FORGET_WINDOW.exists(),
            "startup": startup(), "version": VERSION}


@app.put("/api/window")
def set_window_exit(enabled: bool, option: str = "exit"):
    try:
        if option == "startup":
            if startup(enabled) is None:
                raise HTTPException(400, "설치형에서만 사용할 수 있습니다.")
        elif option == "remember":
            if enabled:
                FORGET_WINDOW.unlink(missing_ok=True)
            else:
                FORGET_WINDOW.touch()
                (ROOT / "window.json").unlink(missing_ok=True)
        elif option == "exit":
            if enabled:
                EXIT_FLAG.touch()
            else:
                EXIT_FLAG.unlink(missing_ok=True)
        else:
            raise HTTPException(400, "지원하지 않는 설정입니다.")
    except OSError as exc:
        raise HTTPException(500, "설정을 저장하지 못했습니다.") from exc
    return window_preferences()


@app.post("/api/window/reset")
def reset_preferences():
    from updates import Preferences
    startup(False)
    updates.configure(Preferences(auto=False, skip=""))
    for path in (EXIT_FLAG, FORGET_WINDOW, ROOT / "window.json"):
        path.unlink(missing_ok=True)
    return True


@app.post("/api/window/folder")
def open_data_folder():
    os.startfile(ROOT)
    return True


@app.get("/health")
def health():
    return {"planner": INSTANCE, "pid": os.getpid(), "desktop": desktop, "version": VERSION}


@app.get("/api/projects")
def projects():
    with database() as db:
        return {
            "items": [
                dict(row)
                for row in db.execute("""SELECT p.*,s.opened,s.deleted_at,
                    CASE WHEN s.deleted_at IS NOT NULL THEN
                        (SELECT count(*) FROM tasks WHERE project_id=p.id) END AS tasks,
                    CASE WHEN s.deleted_at IS NOT NULL THEN
                        (SELECT count(*) FROM task_events WHERE project_id=p.id) +
                        (SELECT count(*) FROM decision_events WHERE project_id=p.id) END AS events,
                    CASE WHEN s.deleted_at IS NOT NULL THEN
                        (SELECT count(*) FROM decisions WHERE project_id=p.id) END AS decisions,
                    CASE WHEN s.deleted_at IS NOT NULL THEN
                        (SELECT count(*) FROM imports WHERE project_id=p.id) END AS imports
                    FROM projects p LEFT JOIN project_state s ON p.id=s.project_id
                    ORDER BY updated_at DESC""")
            ],
            "selected": db.execute("SELECT project_id FROM selection").fetchone()[0],
        }


class Name(BaseModel):
    model_config = ConfigDict(
        str_strip_whitespace=True, str_min_length=1, str_max_length=80
    )
    name: str


def now():
    return datetime.now(timezone.utc).isoformat()


sync = Sync(ROOT, database, now)
backups = Backups(ROOT, database, sync, upgrade)
app.include_router(updates.router)
app.include_router(routes(backups))
app.include_router(decisions.router(database, now))
app.include_router(sync.router)
tasks_api = task_router(database, now, backups)
app.include_router(tasks_api)
sync.exchange = exchange.Exchange(database, sync, now, tasks_api.new_in_db, tasks_api.apply_in_db)
app.include_router(sync.exchange.router)
app.include_router(import_router(database, now))


@app.post("/api/projects")
def create(data: Name):
    key, stamp = str(uuid4()), now()
    with database() as db:
        db.execute(
            "INSERT INTO projects VALUES(?,?,?,?,NULL)", (key, data.name, stamp, stamp)
        )
    return key


@app.put("/api/projects/{key}")
def rename(key: UUID, data: Name):
    with database() as db:
        if not db.execute(
            """UPDATE projects SET name=?, updated_at=? WHERE id=? AND NOT EXISTS
            (SELECT 1 FROM project_state WHERE project_id=projects.id AND deleted_at IS NOT NULL)""",
            (data.name, now(), str(key)),
        ).rowcount:
            raise HTTPException(404)


class Purge(BaseModel):
    confirmed: bool
    targets: dict[UUID, str]


@app.post("/api/trash/purge")
def purge(data: Purge):
    if not data.confirmed or not data.targets:
        raise HTTPException(400)
    try:
        backups.purge({str(k): v for k, v in data.targets.items()})
    except (OSError, ValueError, sqlite3.Error, RuntimeError) as exc:
        raise HTTPException(409, "대상 변경 또는 안전 백업·삭제 실패. 삭제하지 않았습니다.") from exc


@app.post("/api/projects/{key}/trash")
def trash(key: UUID):
    target, stamp = str(key), now()
    with sync.exclusive(), database() as db:
        if not db.execute("SELECT 1 FROM projects WHERE id=?", (target,)).fetchone():
            raise HTTPException(404)
        if not db.execute("""INSERT INTO project_state(project_id,deleted_at) VALUES(?,?)
            ON CONFLICT(project_id) DO UPDATE SET deleted_at=excluded.deleted_at
            WHERE deleted_at IS NULL""", (target, stamp)).rowcount:
            raise HTTPException(409)
        db.execute("UPDATE selection SET project_id=NULL WHERE project_id=?", (target,))
        db.execute("UPDATE links SET auto=0,requested=0,exchange=0 WHERE project=?", (target,))
    return stamp


@app.post("/api/projects/{key}/recover")
def recover(key: UUID, deleted_at: str):
    with sync.exclusive(), database() as db:
        if not db.execute("""UPDATE project_state SET deleted_at=NULL
            WHERE project_id=? AND deleted_at=?""", (str(key), deleted_at)).rowcount:
            raise HTTPException(409)


@app.post("/api/projects/{key}/{action}")
def change(key: UUID, action: str):
    target = str(key)
    with database() as db:
        row = db.execute(
            "SELECT archived_at FROM projects LEFT JOIN project_state ON id=project_id WHERE id=? AND deleted_at IS NULL", (target,)
        ).fetchone()
        if not row:
            raise HTTPException(404)
        if action == "select":
            if row[0]:
                raise HTTPException(409)
            db.execute("UPDATE selection SET project_id=?", (target,))
        elif action in ("archive", "restore"):
            stamp = now()
            archived = stamp if action == "archive" else None
            db.execute(
                "UPDATE projects SET archived_at=?, updated_at=? WHERE id=?",
                (archived, stamp, target),
            )
            if archived:
                db.execute(
                    "UPDATE selection SET project_id=NULL WHERE project_id=?", (target,)
                )
        else:
            raise HTTPException(404)


def ready(own=False, development=False):
    for _ in range(30):
        try:
            with closing(http.client.HTTPConnection(HOST, PORT, timeout=0.35)) as conn:
                conn.request("GET", "/health")
                info = json.loads(conn.getresponse().read(1024))
                if (
                    development
                    and isinstance(info, dict)
                    and info.get("desktop")
                    and info.get("planner") == INSTANCE
                ):
                    raise SystemExit(
                        "트레이에서 Project Planner를 종료한 뒤 개발 서버를 실행하세요."
                    )
                return (
                    isinstance(info, dict)
                    and info.get("planner") == INSTANCE
                    and (not own or info.get("pid") == os.getpid())
                )
        except (OSError, http.client.HTTPException, ValueError):
            time.sleep(0.1)
    return False


def console(server):
    if ready(own=True):
        print(f"Project Planner  {URL}", flush=True)
        if not os.getenv("PLANNER_NO_BROWSER"):
            webbrowser.open(URL)
        try:
            input("종료하려면 Enter 키를 누르세요.\n")
        except (EOFError, OSError):
            return
        server.should_exit = True


def main():
    if not (DIST / "index.html").exists():
        raise SystemExit("먼저 npm run build를 실행하세요.")
    app.mount("/", StaticFiles(directory=DIST, html=True))
    with socket.socket() as sock:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        try:
            sock.bind((HOST, PORT))
        except OSError:
            if ready(development=True):
                print("Already running", URL)
                if not os.getenv("PLANNER_NO_BROWSER"):
                    webbrowser.open(URL)
                return
            raise SystemExit(f"Port {PORT} unavailable. PLANNER_PORT 값을 변경하세요.")
        migrate()
        server = uvicorn.Server(
            uvicorn.Config(app, host=HOST, port=PORT, access_log=False)
        )
        threading.Thread(target=console, args=(server,), daemon=True).start()
        # Keep the listening socket owned by this process until graceful shutdown.
        try:
            server.run(sockets=[sock])
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
