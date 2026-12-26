"""Windows only. Target only the test instance's top-level window, never broadcast."""
import ctypes as c
import json
import os
from pathlib import Path
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
from urllib.request import urlopen
from uuid import uuid4
from playwright.sync_api import sync_playwright, expect

w = c.windll.user32
exe = Path(sys.argv[1]).resolve(strict=True)
home = Path(tempfile.mkdtemp(prefix="planner-close-"))
def port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return str(s.getsockname()[1])
app = port()
base = "http://127.0.0.1:" + app

def run(case):
    debug = port()
    env = dict(os.environ, PLANNER_HOME=str(home), PLANNER_PORT=app,
               PLANNER_EXIT_ON_CLOSE="1", WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS=
               "--remote-debugging-address=127.0.0.1 --remote-debugging-port=" + debug)
    proc = subprocess.Popen([exe], cwd=exe.parent, env=env)
    handles = []
    @c.WINFUNCTYPE(c.c_int, c.c_void_p, c.c_void_p)
    def find(h, _):
        pid = c.c_ulong()
        w.GetWindowThreadProcessId(h, c.byref(pid))
        caption = c.create_unicode_buffer(128)
        w.GetWindowTextW(h, caption, 128)
        if pid.value == proc.pid and w.IsWindowVisible(h) and caption.value == "Project Planner":
            handles.append(h)
        return 1

    def send(msg, value=0):
        handles.clear()
        w.EnumWindows(find, 0)
        if proc.poll() is not None or len(handles) != 1:
            raise RuntimeError("Cannot identify isolated Planner window")
        result = c.c_size_t()
        assert w.SendMessageTimeoutW(handles[0], msg, value, 0, 2, 2500, c.byref(result))
        return result.value

    try:
        url = "http://127.0.0.1:" + debug
        for _ in range(100):
            try:
                if any(x["url"].rstrip("/") == base for x in json.load(urlopen(url+"/json/list",timeout=.4))):
                    break
            except OSError:
                pass
            time.sleep(.15)
        with sync_playwright() as pw:
            browser = pw.chromium.connect_over_cdp(url)
            page = next(t for ctx in browser.contexts for t in ctx.pages if t.url.rstrip("/") == base)
            page.set_default_timeout(4000)
            def post(route, data):
                response = page.request.post(base+route, headers={"Origin":base}, data=data)
                assert response.ok, response.status
                return response.json()
            if case == "edit":
                pid = post("/api/projects", {"name":"종료 시험"})
                path = "/api/projects/"+pid+"/tasks"
                cat = post(path+"/categories", {"name":"임시","code":"QA"})
                post(path,dict(id=str(uuid4()), category_id=cat["id"],title="종료 테스트"))
                post("/api/projects/"+pid+"/select", {})
                page.reload()
            page.locator(".tasklink").first.click()
            memo = page.locator('textarea[aria-label="메모"]')
            if case == "edit":
                memo.fill("닫기 직전")
                send(16)
            else:
                expect(memo).to_have_value("닫기 직전")
                if case == "session":
                    assert send(0x11) == 1
                    send(0x16, 0)
                    with sqlite3.connect(home/"planner.sqlite3") as db:
                        db.execute("CREATE TRIGGER fail_save BEFORE UPDATE ON tasks BEGIN SELECT RAISE(ABORT, 'isolated failure'); END")

                    memo.fill("미확인 편집")
                    send(16)
                    expect(page.get_by_role("status").filter(has_text="저장 실패")).to_be_visible()
                    page.wait_for_timeout(700)
                    expect(memo).to_be_enabled()
                    expect(memo).to_have_value("미확인 편집")
                    assert send(0x11) == 1
                    send(0x16, 1)
                else:
                    expect(page.get_by_text("저장 확인이 끝나지 않은 입력",exact=False).first).to_be_attached()
                    assert "미확인 편집" in page.get_by_label("복구용 입력").input_value()
                    send(16)
            assert proc.wait(timeout=12) == 0
            with socket.socket() as probe:
                assert probe.connect_ex(("127.0.0.1", int(app))) != 0
        with sqlite3.connect(home/"planner.sqlite3") as db:
            assert db.execute("SELECT memo FROM tasks").fetchone()[0] == "닫기 직전"
        print(case, "OK", flush=True)
    finally:
        if proc.poll() is None:
            with sqlite3.connect(home/"planner.sqlite3") as db:
                db.execute("DROP TRIGGER IF EXISTS fail_save")
            if proc.poll() is None:
                send(16)

if __name__ == "__main__":
    for case in ("edit","session","recover"):
        run(case)
