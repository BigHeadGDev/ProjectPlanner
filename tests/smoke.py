"""Run from repository root after building. Uses Edge and a disposable database."""

import json
import os
import socket
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from urllib.request import urlopen

from playwright.sync_api import sync_playwright, expect

cmd = [sys.executable, "planner.py"]


@contextmanager
def running():
    proc = subprocess.Popen(["cmd.exe", "/d", "/c", "Start.cmd"], env=env, stdin=subprocess.PIPE)
    try:
        for _ in range(100):
            assert proc.poll() is None
            try:
                with urlopen(url + "/health", timeout=1) as response:
                    if json.load(response)["planner"]:
                        break
            except OSError:
                time.sleep(0.1)
        else:
            raise TimeoutError
        yield
    finally:
        if proc.poll() is None:
            proc.communicate(b"\n", timeout=10)
            assert proc.returncode == 0


with tempfile.TemporaryDirectory() as tmp, socket.socket() as other:
    other.bind(("127.0.0.1", 0))
    port = other.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    env = dict(
        os.environ, PLANNER_HOME=tmp, PLANNER_PORT=str(port), PLANNER_NO_BROWSER="1"
    )
    conflict = subprocess.run(cmd, env=env, capture_output=True, timeout=20)
    assert conflict.returncode and b"unavailable" in conflict.stderr, conflict.stderr
    other.close()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="msedge")
        page = browser.new_page(viewport={"width": 1240, "height": 760})
        page.set_default_timeout(5000)

        def click(name):
            page.get_by_role("button", name=name, exact=True).click()

        def state():
            return page.request.get(url + "/api/projects").json()

        with running():
            duplicate = subprocess.check_output(cmd, env=env, timeout=10)
            assert b"Already running" in duplicate
            page.goto(url)
            for title in ["개인 포트폴리오", "웹 개발 스터디", "게임 프로토타입"]:
                click("새 프로젝트")
                page.get_by_label("프로젝트 이름").fill(title)
                click("만들기")
                expect(page.locator(".project").last).to_be_enabled()
                expect(page.locator(".project").first).to_contain_text(title)
            first, *rest = state()["items"]
            row = page.locator(".row").filter(has_text="게임 프로토타입")
            row.get_by_title("이름 변경").click()
            page.get_by_label("프로젝트 이름").fill("게임 프로토타입 제작")
            click("저장")
            expect(row).to_contain_text("제작")
            row.get_by_title("보관", exact=True).click()
            expect(row).to_have_count(0)
            click("프로젝트 보관함")
            row.get_by_title("보관 해제").click()
            expect(row).to_have_count(0)
            click("프로젝트")
            row.locator(".project").click()
            expect(page.locator("h1")).to_have_text("게임 프로토타입 제작")
            saved = state()
            assert saved["selected"] == first["id"] == saved["items"][0]["id"]
            assert saved["items"][1:] == rest
            click("프로젝트 목록")
            page.screenshot(path="screenshots/projects.png")
        with running():
            page.reload()
            expect(page.locator("h1")).to_have_text("게임 프로토타입 제작")
            assert state() == saved
        browser.close()
        print("PASS")
