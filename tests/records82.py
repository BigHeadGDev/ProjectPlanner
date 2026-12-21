"""Isolated records checks. Pass an EXE path to exercise the packaged server."""
import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.request import urlopen
from uuid import uuid4
from lifecycle import seed
from playwright.sync_api import sync_playwright, expect


def check_api(p,pid,other):
    from windows_backup import transform
    from backups import pack, unpack
    import records as r
    from decisions import save, Decision, context
    from fastapi import HTTPException
    from unittest.mock import patch
    def call(doc,**kwargs):
        with p.database() as db:
            return r.exchange(db,pid,dict(source=doc,**kwargs),p.now)
    def reject(fn):
        try:
            fn()
        except HTTPException:
            return
        raise AssertionError("expected rejection")
    def snapshot():
        with p.database() as db:
            return context(db,pid),db.execute("select count(*) from decision_events").fetchone()[0]
    with p.database() as db:
        cat=db.execute("select category_id from tasks where project_id=?",(pid,)).fetchone()[0]
        for n in range(110):
            db.execute("insert into tasks(id,project_id,code,title,position,created_at,updated_at,category_id) values(?,?,?,?,?,?,?,?)",
                       (str(uuid4()),pid,f"UI{n:03}","경로 안내 화면 구성 "+str(n),100+n,p.now(),p.now(),cat))
        db.execute("insert into profiles values(?,?,?)",(pid,1,r.Profile(intro="기존 소개").model_dump_json(exclude={"revision"})))
    doc=Path("docs/records-example.md").read_text("utf8")
    prev=call(doc)
    sel={"DEC-001":["title","body","task_ids","status"]}
    call(doc,token=prev["token"],accept=sel)
    first=snapshot()
    assert first[0]["profile"]["intro"]=="기존 소개"
    reject(lambda:call(doc,token=prev["token"],accept=sel))
    assert snapshot()==first
    row=next(v for v in first[0]["rows"] if v["title"]=="경로 캐시")
    assert len(row["task_ids"])==2
    with p.database() as db:
        out=r.export(db,pid,dict(ids=[row["id"]],profile=True))
    assert all(i["status"]=="변경 없음" for i in call(out)["items"])
    assert call(doc)["items"][1]["status"]=="변경 없음"
    assert snapshot()==first
    reject(lambda:call(doc+"\n### DEC-001\n"))
    changed=doc.replace("경로 캐시","대체 제목").replace("캐시 규칙","변경 규칙")
    assert len(call(changed)["items"][1]["changes"])==2
    assert snapshot()==first
    assert "미등록" in str(call(doc.replace("UX-01","OTHER")))
    bad=doc.replace("DEC-001","DEC-003")
    preview=call(bad)
    reject(lambda:call(bad,token=preview["token"],accept={"@profile":["intro"],"DEC-003":["title"]}))
    assert snapshot()==first
    with patch("decisions.persist",side_effect=RuntimeError("simulated")):
        try:
            call(bad,token=preview["token"],accept={"@profile":["intro"],"DEC-003":["title","body"]})
        except RuntimeError:
            pass
        else:
            raise AssertionError("rollback")
    assert snapshot()==first
    with p.database() as db:
        task=db.execute("select id from tasks where project_id=?",(pid,)).fetchone()[0]
        reject(lambda:save(db,other,Decision(title="격리",body="시험",task_ids=[task]),p.now()))
    repl=r.HEADER+"\n## 의사결정\n### DEC-004\n#### 제목\n~~~\n새 경로\n~~~\n#### 결정 내용\n~~~\n변경\n~~~\n#### 상태\n~~~\n채택\n~~~\n#### 이전 결정 대체\n~~~\nDEC-001\n~~~\n"
    call(repl,token=call(repl)["token"],accept={"DEC-004":["title","body","status","replaces"]})
    assert call(repl)["items"][0]["status"]=="변경 없음"
    assert call(doc)["items"][1]["status"]=="제외"
    assert snapshot()[1]==first[1]+2
    if os.name=="nt":
        raw,_=pack(p.backups.file,"manual")
        protected=transform(raw)
        assert transform(protected,decrypt=True)==raw
        unpack(transform(protected,decrypt=True),p.upgrade)
        try:
            transform(protected[:-10],decrypt=True)
        except ValueError:
            pass
        else:
            raise AssertionError("truncated file")
    print("records OK",flush=True)


def exercise(page,url):
    page.set_default_timeout(4800)
    page.on("dialog",lambda d:d.accept())
    page.on("pageerror",lambda e:print("JS",e))
    page.goto(url)
    expect(page.locator('[title="프로그램 버전"]')).to_have_text("v1.4.2")
    def click(name):
        page.get_by_role("button",name=name,exact=True).first.click()
    def snap(label):
        page.wait_for_timeout(170)
        page.screenshot(path=f"screenshots/82-{label}.png")
    page.locator(".ctxTrigger").click()
    click("새 결정")
    ctx=page.locator(".ctxEdit")
    ctx.locator("input").first.fill("오프라인 지도 저장")
    body=page.get_by_label("결정 내용",exact=True)
    body.fill("선택한 영역을 기기에 저장합니다.")
    click("확대 편집")
    area=page.locator(".zoomText[open] textarea")
    area.fill("취소")
    page.locator(".zoomText[open]").get_by_role("button",name="취소").click()
    assert "선택한" in body.input_value()
    click("확대 편집")
    area.fill("지도 타일 저장\n경로별 캐시 갱신")
    snap("editor")
    click("적용")
    assert "\n" in body.input_value()
    page.get_by_label("작업 ID",exact=True).fill("UX-01, UX-02 UX-02\nUI109 OTHER")
    click("일괄 추가")
    expect(page.locator(".tags button")).to_have_count(3)
    expect(ctx.get_by_role("alert")).to_contain_text("OTHER")
    search=ctx.get_by_label("작업 검색",exact=True)
    search.fill("UI108")
    search.press("ArrowDown")
    page.keyboard.press("Space")
    expect(page.locator(".tags button")).to_have_count(4)
    search.fill("경로 안내")
    click("검색 결과 선택")
    assert page.locator(".tags button").count()>100
    click("검색 결과 해제")
    search.fill("UI10")
    click("검색 결과 선택")
    snap("links")
    ctx.locator(":scope > details").evaluate_all("nodes=>nodes.forEach(n=>n.open=true)")
    ctx.get_by_label("관련 파일",exact=True).fill("src/map.ts")
    for w,h in [(1366,768),(1093,614),(911,512),(1600,900)]:
        page.set_viewport_size(dict(width=w,height=h))
        for name in ("확대","축소"):
            click(name)
            ctx.focus()
            page.keyboard.press("End")
            page.wait_for_timeout(220)
            assert ctx.evaluate("e=>e.scrollTop>0 && e.scrollHeight-e.scrollTop-e.clientHeight<3"),(w,name)
            for field in [ctx.get_by_role("button",name="결정 저장"),ctx.locator("select").last,ctx.get_by_label("관련 파일",exact=True)]:
                box=field.bounding_box()
                assert box and box["y"]>=0 and box["y"]+box["height"]<=h,(w,box)
            if w==911 and name=="확대":snap("compact")
    click("결정 저장")
    page.locator(".ctxEdit summary").filter(has_text="변경 이력").click()
    page.locator(".ctxEdit details details summary").first.click()
    expect(page.locator(".ctxEdit pre").first).to_contain_text("지도 타일 저장")
    expect(page.get_by_text("저장 완료")).to_be_visible()
    click("기본 정보")
    expect(page.locator(".ctxGrid textarea:visible")).to_have_count(6)
    expect(page.locator(".ctxGrid textarea:visible").first).to_have_value("기존 소개")
    click("기록 Markdown")
    page.get_by_label("기록 Markdown").fill(Path("docs/records-example.md").read_text("utf8"))
    click("변경 미리보기")
    page.locator(".exchange details").first.wait_for()
    page.locator(".ctxBody").evaluate("e=>e.scrollTop=e.scrollHeight")
    snap("preview")
    click("가져오기 취소")
    page.get_by_label("기록 Markdown").fill(Path("docs/records-example.md").read_text("utf8"))
    click("변경 미리보기")
    page.locator(".exchange details").last.get_by_text("일반 필드 선택").click()
    click("선택 적용 · 1건")
    expect(page.get_by_text("가져오기 완료")).to_be_visible()
    page.locator("[title='기록 닫기']").click()
    page.locator(".theme:visible").click()
    page.get_by_label("완료 작업 표시").select_option("plain")
    page.reload()
    expect(page.get_by_label("완료 작업 표시")).to_have_value("plain")
    click("결정·인계")
    expect(page.locator(".ctxRows")).to_contain_text("야간 경로 표시")
    click("기본 정보")
    expect(page.locator(".ctxGrid textarea:visible").first).to_have_value("기존 소개")
    snap("light")
    click("AI 인계")
    page.get_by_text("인계 문서 미리보기",exact=True).scroll_into_view_if_needed()
    page.get_by_text("인계 문서 미리보기",exact=True).click()
    expect(page.locator(".ctxPreview")).to_be_visible()
    page.locator("[title='기록 닫기']").click()
    page.set_viewport_size(dict(width=911,height=512))
    click("백업·이전")
    expect(page.locator(".dataPanel[open]")).to_contain_text("MiB")
    page.get_by_text("지금 전체 백업",exact=True).click()
    expect(page.locator(".fileList button").first).to_be_visible()
    page.get_by_text("Windows 계정으로 암호화한 별도 사본").click()
    snap("backup")
    page.locator(".dataPanel[open] [title=닫기]").click()
    page.locator(".syncTrigger").click()
    expect(page.locator(".syncPanel[open]")).to_be_visible()
    page.locator(".syncPanel[open] [title=닫기]").click()
    page.locator(".tools .bring").first.click()
    expect(page.locator(".importer[open]")).to_be_visible()
    page.locator(".importer[open] [title=닫기]").click()
    page.set_viewport_size(dict(width=1366,height=768))
    click("프로젝트 관리")
    expect(page.locator(".manageTabs")).to_contain_text("휴지통 · 0")
    expect(page.locator(".manageTabs")).to_contain_text("보관함 · 0")
    print("UI OK",flush=True)


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as tmp,sync_playwright() as pw:
        p,pid,others=seed(Path(tmp))
        check_api(p,pid,others[0])
        with socket.socket() as sock:
            sock.bind(("127.0.0.1",0))
            port=sock.getsockname()[1]
        env=dict(os.environ,PLANNER_PORT=str(port),PLANNER_NO_BROWSER="1",PLANNER_EXIT_ON_CLOSE="1")
        url=f"http://127.0.0.1:{port}"
        browser=pw.chromium.launch(channel="msedge")
        page=browser.new_page(viewport={"width":1366,"height":768})
        proc=subprocess.Popen(sys.argv[1:] or [sys.executable,"planner.py"],env=env,stdin=subprocess.PIPE)
        try:
            for _ in range(150):
                try:
                    with urlopen(url+"/health",timeout=1):
                        break
                except OSError:
                    time.sleep(.1)
            exercise(page,url)
        finally:
            if sys.argv[1:]:
                import ctypes
                import ctypes.wintypes as wt
                user=ctypes.windll.user32
                @ctypes.WINFUNCTYPE(wt.BOOL,wt.HWND,wt.LPARAM)
                def close(hwnd,_):
                    pid=wt.DWORD()
                    user.GetWindowThreadProcessId(hwnd,ctypes.byref(pid))
                    if pid.value==proc.pid and user.IsWindowVisible(hwnd):
                        user.PostMessageW(hwnd,16,0,0)
                    return True
                user.EnumWindows(close,0)
                proc.wait(timeout=20)
            else:
                proc.communicate(b"\n",timeout=12)
            browser.close()
