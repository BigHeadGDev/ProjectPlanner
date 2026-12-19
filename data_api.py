"""Local backup and transfer endpoints."""

import json
import os
import sqlite3
import zipfile
from contextlib import closing, contextmanager
from pathlib import Path
from uuid import UUID

from fastapi import APIRouter, Body, HTTPException, Response

from backups import LIMIT, memory, unpack, pack
from windows_backup import MAGIC, transform
from handoff import Options, generate
from sync_files import atomic, current, digest, safe
from sync_files import validate as directory
from transfer import dump, insert, markdown, require


@contextmanager
def guard():
    try:
        yield
    except HTTPException:
        raise
    except Exception as exc:
        detail = (
            str(exc)
            if isinstance(exc, (ValueError, OSError, sqlite3.Error, zipfile.BadZipFile))
            else "파일 구조 또는 참조를 확인하세요."
        )
        raise HTTPException(422, detail[:300] or "유효하지 않은 데이터입니다.") from exc


def native_dialog(window, kind, **options):
    # Windows shell dialogs require an STA thread owned by the desktop form.
    from System import Action

    result = []

    def choose():
        try:
            result.append(window.create_file_dialog(kind, **options))
        except Exception as exc:
            result.append(exc)

    window.native.Invoke(Action(choose))
    if isinstance(result[0], Exception):
        raise result[0]
    return result[0]


def routes(service):
    router = APIRouter(prefix="/api/data")

    @router.get("")
    def status():
        with guard():
            return service.status() | {"native": bool(getattr(service, "window", None))}

    @router.post("/folder")
    def folder():
        with guard():
            if not getattr(service, "window", None):
                return None
            import webview

            pick = native_dialog(service.window, webview.FileDialog.FOLDER)
            return pick[0] if pick else None

    @router.post("/settings")
    def settings(body: dict):
        with guard(), service.lock:
            path = body["path"].strip()
            if path:
                directory(path)
            if path != service.settings["path"]:
                service.checked = None
            service.save(path=path, auto=bool(body["auto"]))
            service.error = ""

    @router.post("/backup")
    def backup(open_folder: bool = False):
        with guard(), service.lock:
            if open_folder:
                os.startfile(service.folder())
                return
            path, _ = service.create("manual")
            return path.name

    @router.post("/windows-copy")
    def windows_copy():
        with guard(), service.lock:
            raw, _ = pack(service.file, "manual")
            unpack(raw, service.upgrade)
            protected = transform(raw)
            require(len(protected) <= LIMIT + 1048576, "보호 사본 용량 초과")
            require(transform(protected, decrypt=True) == raw, "보호 사본 검증 실패")
        return send(protected, "ppwin", "Planner-Windows")

    @router.post("/handoff/{pid}")
    def preview(pid: UUID, options: Options):
        with guard(), service.database() as db:
            return generate(db, str(pid), options)

    @router.post("/export/{pid}")
    def export(pid: UUID, body: dict):
        with guard():
            if "records" in body:
                from records import export as export_records
                with service.database() as db:
                    text = export_records(db, str(pid), body["records"])
                return send(text.encode(), "md", "PROJECT_RECORDS")
            if "handoff" in body:
                text = preview(pid, Options(**body["handoff"]))
                require(text == body["text"], "내용이 변경되었습니다. 다시 미리보세요.")
                return send(text.encode(), "md", "HANDOFF")
            with service.database() as db:
                data = dump(db, str(pid))
            ext = "json" if body.get("json") else "md"
            payload = (
                json.dumps(data, ensure_ascii=False, indent=2)
                if ext == "json"
                else markdown(data, body)
            ).encode()
            return send(payload, ext, "Planner")

    def send(payload, ext, filename):
        if getattr(service, "window", None):
            import webview

            chosen = native_dialog(
                service.window,
                webview.FileDialog.SAVE,
                save_filename=filename + "." + ext,
                file_types=(f"Planner (*.{ext})",),
            )
            if not chosen:
                return Response(status_code=204)
            path = safe(Path(chosen[0]))
            directory(str(path.parent))
            require(path.suffix.lower() == "." + ext, "파일 확장자를 확인하세요.")
            require(
                not path.is_relative_to(service.root),
                "사용자 데이터 폴더 밖에 저장하세요.",
            )
            atomic(path, payload, current(path))
            return Response(status_code=201)
        return Response(payload, media_type="application/octet-stream")

    @router.post("/load")
    def load(
        body: bytes = Body(default=b"", media_type="application/octet-stream"),
        name: str = "",
        project: bool = False,
        copy: bool = False,
        approve: str = "",
    ):
        with guard():
            if name:
                require(
                    not project
                    and Path(name).name == name
                    and name.startswith("Planner-")
                    and name.endswith(".zip")
                    and ":" not in name
                )
                path = safe(service.folder() / name)
                require(path.stat().st_size <= LIMIT + 1048576)
                body = path.read_bytes()
            require(0 < len(body) <= LIMIT + 1048576)
            token = digest(body + str(copy).encode() + str(project).encode())
            if approve:
                require(approve == token, "선택한 파일 또는 방식이 변경됐습니다.")
            if project:
                data = json.loads(body)
                with closing(memory()) as tmp:
                    service.upgrade(tmp)
                    insert(tmp, data)
                    tmp.commit()
                projects = [data]
                meta = {"created": None, "kind": "project"}
                with service.database() as db:
                    if approve:
                        return {"id": insert(db, data, copy)}
                    conflict = bool(
                        db.execute(
                            "SELECT 1 FROM projects WHERE id=?",
                            (data["projects"][0]["id"],),
                        ).fetchone()
                    )
            else:
                if body.startswith(MAGIC):
                    body = transform(body, decrypt=True)
                meta, projects, selected = unpack(body, service.upgrade)
                if approve:
                    return {"safety": service.restore(projects, selected)}
                conflict = False
            return dict(
                token=token,
                conflict=conflict,
                created=meta["created"],
                names=[d["projects"][0]["name"] for d in projects],
                tasks=sum(len(d["tasks"]) for d in projects),
                events=sum(len(d["task_events"]) for d in projects),
            )

    return router
