"""Step 8.1 UI, synthetic data in an isolated server."""
import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.request import urlopen
from uuid import UUID

from playwright.sync_api import expect, sync_playwright
from lifecycle import seed


def exercise(page, url, pid):
    page.set_default_timeout(3500)
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("dialog", lambda d: d.accept())
    page.goto(url)

    def click(name):
        page.get_by_role("button", name=name, exact=True).click()

    def item(name):
        return page.get_by_role("menuitem", name=name, exact=True)

    def snap(name):
        page.wait_for_timeout(240)
        page.screenshot(path="screenshots/81-" + name + ".png")

    def task(code):
        return page.locator(".taskrow").filter(has_text=code)

    def project(name):
        return page.locator(".row").filter(has_text=name)

    toggle = page.locator(".theme:visible")
    expect(page.locator(".taskrow")).to_have_count(11)
    expect(page.locator("aside>button[title]")).to_have_count(5)
    click("가져오기")
    expect(page.get_by_label("대상 프로젝트")).to_have_value(pid)
    page.locator("dialog[open] [title=닫기]").click()
    page.locator("h1 span").dblclick()
    page.locator("dialog[open] input").fill("산책 지도 연구실")
    click("저장")
    expect(page.locator("aside>button[title]").first).to_have_text("산책 지도 연구실")
    task("UX-02").locator(".check").click()
    expect(task("UX-02")).to_have_attribute("data-state", "진행 중")
    page.mouse.move(0, 0)
    snap("roadmap-dark")
    toggle.click()
    page.reload()
    expect(toggle).to_have_attribute("aria-checked", "true")
    expect(page.locator("h1")).to_contain_text("산책 지도 연구실")
    snap("roadmap-light")
    page.get_by_title("사이드바 접기").click()
    toggle.click()
    page.get_by_title("사이드바 펼치기").click()
    task("UX-02").locator(".tasklink").click(button="right")
    item("상태 변경").hover()
    expect(item("검토 중")).to_be_visible()
    snap("menu")
    item("확인 필요").click()
    expect(task("UX-02")).to_have_attribute("data-state", "확인 필요")
    page.set_viewport_size({"width": 960, "height": 590})
    task("QA-03").locator(".dots").click()
    page.keyboard.press("ArrowDown")
    page.keyboard.press("ArrowRight")
    expect(page.locator(".popup")).to_have_count(2)
    for el in page.locator(".popup").all():
        box = el.bounding_box()
        assert box["x"] >= 0 and box["y"] >= 0
        assert box["x"] + box["width"] <= 960 and box["y"] + box["height"] <= 590
    page.keyboard.press("Escape")
    page.keyboard.press("Escape")
    expect(task("QA-03").locator(".dots")).to_be_focused()
    page.set_viewport_size({"width": 1400, "height": 920})
    click("다중 선택")
    task("UX-01").locator("input").check()
    task("UX-03").click(button="right")
    expect(page.locator(".bulk b")).to_have_text("1개 선택")
    page.keyboard.press("Escape")
    task("UX-02").locator("input").check()
    page.get_by_label("일괄 변경").select_option("trash")
    click("적용")
    expect(page.locator(".taskrow")).to_have_count(9)
    click("실행 취소")
    expect(page.locator(".taskrow")).to_have_count(11)
    click("선택 종료")
    for code in ["MAP-01", "MAP-02"]:
        task(code).locator(".dots").click()
        item("휴지통으로 이동").click()
        expect(task(code)).to_have_count(0)
    page.locator(".notices>div").filter(has_text="MAP-01").locator("button").click()
    expect(task("MAP-01")).to_have_count(1)
    expect(task("MAP-02")).to_have_count(0)
    click("실행 취소")
    click("프로젝트")
    project("산책 지도 연구실").click(button="right")
    item("동기화 설정").click()
    page.locator(".syncPanel [title=닫기]").click()
    project("산책 지도 연구실").locator(".dots").click()
    item("내보내기").click()
    page.locator(".dataPanel[open] [title=닫기]").click()
    click("Markdown 가져오기")
    expect(page.get_by_label("대상 프로젝트")).to_have_value("")
    page.locator("dialog[open] [title=닫기]").click()
    page.mouse.move(1, 1)
    snap("list-dark")
    toggle.click()
    page.mouse.move(1, 1)
    snap("list-light")
    project("산책 지도 연구실").locator(".dots").click()
    item("휴지통으로 이동").click()
    click("휴지통으로 이동")
    expect(project("산책 지도 연구실")).to_have_count(0)
    snap("undo")
    click("실행 취소")
    expect(project("산책 지도 연구실")).to_have_count(1)
    for title in ["산책 지도 연구실", "출시 준비"]:
        project(title).locator(".dots").click()
        item("휴지통으로 이동").click()
        click("휴지통으로 이동")
        expect(project(title)).to_have_count(0)
    click("프로젝트 관리")
    expect(project("독서 노트")).to_have_count(1)
    page.wait_for_timeout(5050)
    snap("archive")
    click("휴지통")
    snap("trash")
    click("휴지통 비우기")
    snap("purge")
    click("2개 영구 삭제")
    expect(page.locator(".row:not(.head)")).to_have_count(0)
    click("프로젝트")
    for _ in range(4):
        page.locator(".row .dots").first.click()
        item("보관함으로 이동").click()
        page.locator(".popup").wait_for(state="hidden")
        expect(page.locator(".row .dots")).to_have_count(3-_)
    page.locator("article .bring").click()
    expect(page.get_by_label("대상 프로젝트")).to_have_value("")
    page.locator("dialog[open] [title=닫기]").click()
    page.locator("article .primary").click()
    expect(page.locator("dialog[open] h3")).to_have_text("새 프로젝트")
    assert not errors, errors


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        p, pid, others = seed(Path(tmp))
        for key in others[:2]:
            p.change(UUID(key), "archive")
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        env = dict(os.environ, PLANNER_PORT=str(port), PLANNER_NO_BROWSER="1")
        url = f"http://127.0.0.1:{port}"
        browser = pw.chromium.launch(channel="msedge")
        page = browser.new_page(viewport={"width": 1400, "height": 920})
        proc = subprocess.Popen([sys.executable, "planner.py"], env=env, stdin=subprocess.PIPE)
        try:
            for _ in range(80):
                try:
                    with urlopen(url + "/health", timeout=1):
                        break
                except OSError:
                    time.sleep(.1)
            exercise(page, url, pid)
            print("UI OK")
        finally:
            proc.communicate(b"\n", timeout=12)
            browser.close()
