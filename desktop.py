"""Windows desktop host. The server and window share a single application process."""

import ctypes as ct
import json
import multiprocessing
import os
from pathlib import Path
import socket
import sys

import threading
import time
import traceback

TITLE = "Project Planner"
BASE = Path(__file__).resolve().parent
ASSETS = BASE / "assets"
kernel = ct.WinDLL("kernel32", use_last_error=True)
user = ct.windll.user32
kernel.CreateEventW.restype = ct.c_void_p


def alert(text):
    user.MessageBoxW(None, str(text), TITLE, 0x10010)


def activate_or_claim(instance):
    handle = kernel.CreateEventW(
        None, False, False, "Local\\ProjectPlanner-" + instance
    )
    if not handle:
        raise ct.WinError(ct.get_last_error())
    event = ct.c_void_p(handle)
    if ct.get_last_error() == 183:
        kernel.SetEvent(event)
        kernel.CloseHandle(event)
        return None
    return event


def internet_mark(path):
    try:
        with open(str(path) + ":Zone.Identifier", "rb") as stream:
            lines = stream.read(8192).decode("utf-8-sig", errors="replace").splitlines()
    except OSError:
        return False
    for line in lines:
        key, _, value = line.partition("=")
        if key.strip().lower() == "zoneid":
            return value.strip() in ("3", "4")
    return False


def prepare_window():
    # Check packaged files before importing planner or opening any user data.
    managed = [
        BASE / "pythonnet/runtime/Python.Runtime.dll",
        BASE / "webview/lib/Microsoft.Web.WebView2.Core.dll",
        BASE / "webview/lib/Microsoft.Web.WebView2.WinForms.dll",
    ]
    packaged = getattr(sys, "frozen", False)
    if packaged:
        for path in [BASE / "dist/index.html", *managed, BASE / "assets/Planner-Mixed.ico",
                     BASE / "assets/Planner-C4.ico", BASE / "clr_loader/ffi/dlls/amd64/ClrLoader.dll"]:
            if not path.is_file():
                raise RuntimeError(
                    f"설치 파일 누락: _internal/{path.relative_to(BASE).as_posix()}\n"
                    "공식 Windows ZIP 전체를 새 폴더에 풀어 실행하세요. 기존 데이터는 유지하세요."
                )
    try:
        import webview
        from webview.platforms import winforms
    except Exception as exc:
        marked = [p.name for p in managed if packaged and internet_mark(p)]
        if marked:
            raise RuntimeError(
                "Windows 인터넷 출처 표시가 있는 DLL을 확인했습니다.\n"
                + ", ".join(marked) + "\n\n"
                "공식 GitHub Release의 SHA-256과 원본 ZIP 해시가 일치하고 출처를 신뢰할 때만 "
                "ZIP 속성 → 일반 → 차단 해제 → 적용 후 새 폴더에 모두 압축 풀기 하세요.\n"
                "출처가 불분명하거나 조직 정책으로 차단된 경우 실행하지 마세요.\n\n"
                f"기술 정보: {exc}"
            ) from exc
        raise

    if not winforms.is_chromium:
        raise RuntimeError(
            "Microsoft Edge WebView2 Runtime을 설치한 뒤 다시 실행하세요."
        )
    return webview


def run_window(p, event, webview):
    from System.Drawing import Icon, Rectangle
    from System.Windows.Forms import (
        Screen,
        NotifyIcon,
        ContextMenuStrip,
        Timer,
        FormWindowState as State,
        FormStartPosition,
        MessageBox,
    )

    state = p.ROOT / "window.json"
    try:
        if p.FORGET_WINDOW.exists():
            raise ValueError
        saved = json.loads(state.read_text())
        bounds = Rectangle(*saved["bounds"])
        maximized = bool(saved["maximized"])
        if bounds.Width < 720 or bounds.Height < 500:
            raise ValueError
    except (OSError, ValueError, KeyError, TypeError):
        bounds = Rectangle(0, 0, 1360, 880)
        bounds.X = Screen.PrimaryScreen.WorkingArea.X + 60
        bounds.Y = Screen.PrimaryScreen.WorkingArea.Y + 50
        maximized = False
    win = webview.create_window(
        TITLE, p.URL, background_color="#101115", min_size=(720, 500)
    )
    p.backups.window=win
    webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = False
    webview.settings["ALLOW_FILE_URLS"] = False

    def setup():
        try:
            attach()
        except Exception:
            alert(traceback.format_exc())
            os._exit(1)

    def attach():
        form = win.native
        view = form.browser.webview
        form.StartPosition = FormStartPosition.Manual
        form.ShowInTaskbar = True

        def fit(rect):
            area = Screen.FromRectangle(rect).WorkingArea
            w, h = min(rect.Width, area.Width), min(rect.Height, area.Height)
            return Rectangle(
                max(area.Left, min(rect.X, area.Right - w)),
                max(area.Top, min(rect.Y, area.Bottom - h)),
                w,
                h,
            )

        form.Bounds = fit(bounds)
        if maximized:
            form.WindowState = State.Maximized
        tray = NotifyIcon()
        tray.Icon = Icon(str(ASSETS / "Planner-C4.ico"), 16, 16)
        tray.Text = TITLE
        menu = ContextMenuStrip()
        timer = Timer()
        timer.Interval = 150
        quitting = False
        pending = None
        deadline = 0
        was_max = maximized
        hint = p.ROOT / "tray-hint-shown"
        notified = hint.exists()

        def save():
            if p.FORGET_WINDOW.exists():
                return
            rect = (
                form.Bounds if form.WindowState == State.Normal else form.RestoreBounds
            )
            info = dict(
                bounds=[rect.X, rect.Y, rect.Width, rect.Height], maximized=was_max
            )
            try:
                temp = state.with_suffix(".tmp")
                temp.write_text(json.dumps(info))
                temp.replace(state)
            except OSError:
                log_failure("window state write failed")

        def resized(*_):
            nonlocal was_max
            if form.WindowState != State.Minimized:
                maximized_now = form.WindowState == State.Maximized
                if was_max != maximized_now:
                    was_max = maximized_now
                    save()

        def show(*_):
            form.Show()
            if form.WindowState == State.Minimized:
                form.WindowState = State.Maximized if was_max else State.Normal
            if form.WindowState == State.Normal:
                form.Bounds = fit(form.Bounds)
            form.Activate()
            user.SetForegroundWindow(ct.c_void_p(form.Handle.ToInt64()))

        def log_failure(reason):
            import logging
            logging.getLogger("planner").warning("%s", reason, exc_info=sys.exc_info()[0] is not None)

        def closed(sender, args):
            p.sync.stop.set()
            p.backups.stop.set()
            timer.Stop()
            tray.Visible = False
            tray.Dispose()

        # WinForms may retain WindowsShutDown as the close reason even after
        # WM_ENDSESSION(FALSE). Scope the vote to the actual window message.
        controls = ct.WinDLL("comctl32", use_last_error=True)
        ptr = ct.c_void_p
        word = ct.c_size_t
        signed = ct.c_ssize_t
        proc_type = ct.WINFUNCTYPE(signed, ptr, ct.c_uint, word, signed, word, word)
        controls.DefSubclassProc.argtypes = [ptr, ct.c_uint, word, signed]
        controls.DefSubclassProc.restype = signed
        controls.SetWindowSubclass.argtypes = [ptr, proc_type, word, word]
        controls.RemoveWindowSubclass.argtypes = [ptr, proc_type, word]
        session_message = False

        @proc_type
        def session_proc(hwnd, msg, wp, lp, ident, ref):
            nonlocal session_message
            if msg == 0x0082:  # WM_NCDESTROY
                controls.RemoveWindowSubclass(hwnd, session_proc, ident)
            if msg == 0x0011 or (msg == 0x0016 and wp):  # QUERY / confirmed END
                previous = session_message
                session_message = True
                try:
                    return controls.DefSubclassProc(hwnd, msg, wp, lp)
                finally:
                    session_message = previous
            return controls.DefSubclassProc(hwnd, msg, wp, lp)

        def closing(sender, args):
            nonlocal notified, pending
            if quitting:
                return
            # WM_QUERYENDSESSION is a vote, not a commitment. Do not hide,
            # disable controls or stop workers until FormClosed.
            if session_message:
                if pending is not None:
                    pending = None
                    view.Enabled = True
                try:
                    view.ExecuteScriptAsync("window.plannerCheckpoint?.()")
                except Exception:
                    log_failure("session checkpoint")
                return
            args.Cancel = True
            if pending is not None or p.EXIT_FLAG.exists() or os.getenv("PLANNER_EXIT_ON_CLOSE") == "1":
                exit_app()
                return
            save()
            form.Hide()
            if not notified:
                notified = True
                tray.BalloonTipTitle = TITLE
                tray.BalloonTipText = "트레이에서 계속 실행 중입니다. 아이콘을 우클릭하고 종료를 선택하세요."
                tray.ShowBalloonTip(5000)
                try:
                    hint.touch()
                except OSError:
                    pass

        def failed():
            nonlocal pending
            pending = None
            view.Enabled = True
            show()
            log_failure("close deferred: unsaved input or operation in progress")
            tray.BalloonTipTitle = TITLE
            tray.BalloonTipText = "종료를 보류했습니다. 진행 중인 작업과 저장하지 않은 입력을 확인하세요."
            tray.ShowBalloonTip(4000)

        def exit_app(*_):
            nonlocal pending, deadline
            if pending is not None:
                return
            view.Enabled = False
            deadline = time.monotonic() + 15
            try:
                pending = view.ExecuteScriptAsync("""
                  (() => {
                    const token = window.plannerExitToken = {};
                    window.plannerSaved = null;
                    if (!window.plannerFlush) return false;
                    const result = window.plannerFlush();
                    if (typeof result === "boolean") return result;
                    const finish = ok => {
                      if (token === window.plannerExitToken) window.plannerSaved = ok === true;
                    };
                    result.then(finish, () => finish(false));
                    return null;
                  })()
                """)
            except Exception:
                failed()

        def tick(*_):
            nonlocal pending, quitting
            if kernel.WaitForSingleObject(event, 0) == 0:
                show()
            if pending is None:
                return
            if time.monotonic() < deadline:
                if not pending.IsCompleted:
                    return
                result = (
                    "false"
                    if pending.IsFaulted or pending.IsCanceled
                    else pending.Result
                )
                if result == "null":
                    try:
                        pending = view.ExecuteScriptAsync("window.plannerSaved")
                    except Exception:
                        failed()
                    return
                if result == "true":
                    quitting = True
                    save()
                    form.Close()
                    return
            failed()

        def about(*_):
            MessageBox.Show(
                form,
                f"Project Planner {p.VERSION} · Windows\n로컬 프로젝트 관리 · WebView2\n창을 닫으면 트레이로 이동합니다.\n종료는 트레이 메뉴에서 선택하세요.",
                TITLE,
            )

        def restrict(sender, args):
            if args.Uri.rstrip("/") != p.URL:
                args.Cancel = True

        view.NavigationStarting += restrict
        view.AllowExternalDrop = True
        form.Resize += resized
        form.ResizeEnd += lambda *_: save()
        if not controls.SetWindowSubclass(form.Handle.ToInt64(), session_proc, 1, 0):
            raise ct.WinError(ct.get_last_error())
        form.FormClosing += closing
        form.FormClosed += closed
        for label, action in [
            (TITLE + " 열기", show),
            ("데이터 폴더 열기", lambda *_: os.startfile(p.ROOT)),
            ("프로그램 정보", about),
            ("종료", exit_app),
        ]:
            item = menu.Items.Add(label)
            item.Click += action
        tray.ContextMenuStrip = menu
        tray.DoubleClick += show
        tray.Visible = True
        timer.Tick += tick
        timer.Start()
        win.controls_ref = (tray, timer, menu, session_proc)

    win.events.before_show += setup
    webview.start(
        gui="edgechromium",
        private_mode=False,
        storage_path=str(p.ROOT / "WebView2"),
        icon=str(ASSETS / "Planner-Mixed.ico"),
    )


def main():
    # Keep this handle alive for the process lifetime, including tray mode.
    kernel.CreateMutexW.restype = ct.c_void_p
    if not kernel.CreateMutexW(None, False, "ProjectPlanner.Desktop.Running"):
        raise ct.WinError(ct.get_last_error())
    webview = prepare_window()
    import planner as p

    event = activate_or_claim(p.INSTANCE)
    if not event:
        return
    ct.windll.shell32.SetCurrentProcessExplicitAppUserModelID("ProjectPlanner.Desktop")
    p.desktop = True
    p.app.mount("/", p.StaticFiles(directory=p.DIST, html=True))
    with socket.socket() as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        try:
            sock.bind((p.HOST, p.PORT))
        except OSError:
            if p.ready():
                raise RuntimeError("Start.cmd 개발 서버를 먼저 종료하세요.")
            raise RuntimeError(
                f"포트 {p.PORT}를 사용할 수 없습니다. PLANNER_PORT 설정을 확인하세요."
            )
        p.migrate()
        server = p.uvicorn.Server(
            p.uvicorn.Config(
                p.app, host=p.HOST, port=p.PORT, access_log=False, log_config=None
            )
        )
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]})
        thread.start()
        try:
            if not p.ready(own=True):
                raise RuntimeError("로컬 서버를 시작하지 못했습니다.")
            run_window(p, event, webview)
        finally:
            p.sync.stop.set()
            p.backups.stop.set()
            server.should_exit = True
            thread.join()
            kernel.CloseHandle(event)


if __name__ == "__main__":
    multiprocessing.freeze_support()
    try:
        main()
    except Exception as exc:
        alert(f"실행 실패\n{exc}")
