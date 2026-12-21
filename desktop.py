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
        MessageBoxButtons,
        DialogResult,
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
                pass

        def resized(*_):
            nonlocal was_max
            if form.WindowState != State.Minimized:
                was_max = form.WindowState == State.Maximized

        def show(*_):
            form.Show()
            if form.WindowState == State.Minimized:
                form.WindowState = State.Maximized if was_max else State.Normal
            if form.WindowState == State.Normal:
                form.Bounds = fit(form.Bounds)
            form.Activate()
            user.SetForegroundWindow(ct.c_void_p(form.Handle.ToInt64()))

        def closing(sender, args):
            nonlocal notified
            if quitting:
                return
            args.Cancel = True
            save()
            if pending is not None or p.EXIT_FLAG.exists() or os.getenv("PLANNER_EXIT_ON_CLOSE") == "1":
                exit_app()
                return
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

        def exit_app(*_):
            nonlocal pending, deadline
            if pending is not None:
                return
            show()
            view.Enabled = False
            deadline = time.monotonic() + 18
            pending = view.ExecuteScriptAsync("""
              window.plannerSaved = null;
              Promise.resolve().then(()=>window.plannerFlush())
                .then(ok=>window.plannerSaved=ok===true)
                .catch(()=>window.plannerSaved=false);
              null
            """)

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
                    pending = view.ExecuteScriptAsync("window.plannerSaved")
                    return
                if result == "true":
                    quitting = True
                    save()
                    timer.Stop()
                    tray.Visible = False
                    tray.Dispose()
                    form.Close()
                    return
            pending = None
            view.Enabled = True
            if (
                MessageBox.Show(
                    form,
                    "저장을 완료하지 못했습니다. 다시 시도하거나 종료를 취소하세요.",
                    TITLE,
                    MessageBoxButtons.RetryCancel,
                )
                == DialogResult.Retry
            ):
                exit_app()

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
        form.FormClosing += closing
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
        win.controls_ref = (tray, timer, menu)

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
            server.should_exit = True
            thread.join()
            kernel.CloseHandle(event)


if __name__ == "__main__":
    multiprocessing.freeze_support()
    try:
        main()
    except Exception as exc:
        alert(f"실행 실패\n{exc}")
