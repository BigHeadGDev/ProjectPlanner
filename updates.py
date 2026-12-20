"""Opt-in release metadata checks. Never fetch assets or follow API redirects."""
import http.client
import json
import os
import re
import threading
import webbrowser
from datetime import datetime, timezone
from uuid import uuid4

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

REPO = "BigHeadGDev/ProjectPlanner"
PAGE = f"https://github.com/{REPO}/releases"
LIMIT = 512 * 1024


def version(value):
    if isinstance(value, str) and re.fullmatch(r"v?(?:0|[1-9][0-9]{0,8})(?:\.(?:0|[1-9][0-9]{0,8})){2}", value):
        return tuple(map(int, value.removeprefix("v").split(".")))
    return ()


def latest():
    conn = http.client.HTTPSConnection("api.github.com", timeout=5)
    try:
        conn.request("GET", f"/repos/{REPO}/releases/latest", headers={
            "User-Agent": "ProjectPlanner", "Accept": "application/vnd.github+json",
        })
        response = conn.getresponse()
        if response.status in (403, 429):
            raise HTTPException(429, "GitHub 요청 한도 또는 접근 제한으로 확인할 수 없습니다.")
        if response.status != 200:
            raise ValueError("GitHub response")
        raw = response.read(LIMIT + 1)
        if len(raw) > LIMIT:
            raise ValueError("oversize")
        return json.loads(raw)
    finally:
        conn.close()


class Preferences(BaseModel):
    auto: bool | None = None
    skip: str | None = None


class Updates:
    def __init__(self, home, current):
        self.path = home / "updates.json"
        self.current = current
        self.lock = threading.RLock()
        self.checking = threading.Lock()
        self.started = False
        self.data = dict(auto=False, skipped="", latest="", notes="", checked="", attempt="")
        try:
            cached = json.loads(self.path.read_bytes())
            if isinstance(cached, dict):
                for key, default in self.data.items():
                    if type(cached.get(key)) is type(default):
                        self.data[key] = cached[key]
        except (OSError, ValueError):
            pass
        self.router = APIRouter(prefix="/api/updates")
        self.router.get("")(self.status)
        self.router.put("")(self.configure)
        self.router.post("/check")(self.check)
        self.router.post("/open")(self.open_page)

    def save(self, **changes):
        value = self.data | changes
        temp = self.path.with_suffix(f".{uuid4().hex}.tmp")
        try:
            temp.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
            temp.replace(self.path)
        except OSError as exc:
            raise HTTPException(500, "업데이트 설정을 저장하지 못했습니다.") from exc
        finally:
            temp.unlink(missing_ok=True)
        self.data = value

    def status(self):
        with self.lock:
            return dict(self.data, current=self.current,
                        available=version(self.data["latest"]) > version(self.current),
                        notify=False)

    def configure(self, settings: Preferences):
        with self.lock:
            changes = {}
            if settings.auto is not None:
                changes["auto"] = settings.auto
            if settings.skip is not None:
                if settings.skip and (settings.skip != self.data["latest"] or not self.status()["available"]):
                    raise HTTPException(409, "버전 정보가 변경되었습니다. 다시 확인하세요.")
                changes["skipped"] = settings.skip
            self.save(**changes)
            return self.status()

    def check(self, startup: bool = False):
        # Sync endpoints run in FastAPI's worker pool, outside the UI and DB locks.
        if not self.checking.acquire(blocking=False):
            raise HTTPException(409, "이미 업데이트를 확인하고 있습니다.")
        try:
            with self.lock:
                now = datetime.now(timezone.utc)
                if startup:
                    if self.started or not self.data["auto"]:
                        return self.status()
                    self.started = True
                    try:
                        last = datetime.fromisoformat(self.data["attempt"])
                        if (now - last).total_seconds() < 86400:
                            return self.status()
                    except (ValueError, TypeError):
                        pass
                self.save(attempt=now.isoformat())
            try:
                info = latest()
                tag = info["tag_name"]
                if info["prerelease"] is not False or info["draft"] is not False or not version(tag):
                    raise ValueError("not stable")
                notes = (info.get("body") or "").strip()[:1800]
            except (OSError, ValueError, KeyError, TypeError, AttributeError, http.client.HTTPException) as exc:
                raise HTTPException(503, "업데이트 확인 실패 · 인터넷 연결 또는 GitHub 상태를 확인하세요.") from exc
            with self.lock:
                self.save(latest=tag, notes=notes, checked=datetime.now(timezone.utc).isoformat())
                state = self.status()
                state["notify"] = state["available"] and (
                    not startup or (state["auto"] and version(tag) != version(state["skipped"]))
                )
                return state
        finally:
            self.checking.release()

    def open_page(self, release: bool = False):
        tag = self.status()["latest"]
        url = PAGE + ("/tag/" + tag if release and version(tag) else "/latest")
        if hasattr(os, "startfile"):
            os.startfile(url)
        elif not webbrowser.open(url):
            raise HTTPException(500, "브라우저를 열지 못했습니다.")
        return True
