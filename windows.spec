from pathlib import Path
import sys

a = Analysis(['desktop.py'], excludes=['setuptools'],
             datas=[('assets', 'assets'), ('dist', 'dist')])


def allowed(entry):
    target, source, kind = entry
    path = Path(target.lower())
    if path.name.startswith(('api-ms-win-', 'vcruntime', 'msvcp', 'ucrtbase.')) or (
        path.suffix == '.jar' or path.name.startswith('webbrowserinterop.')
        or path.as_posix() == 'webview/js/lib/polyfill.js'
        or 'x86' in path.parts
    ):
        return False
    if path.suffix in ('.dll', '.pyd') or kind in ('BINARY', 'EXTENSION'):
        if not any(Path(source).resolve().is_relative_to(Path(root).resolve())
                   for root in (sys.prefix, sys.base_prefix)):
            raise SystemExit(f'Unexpected binary origin: {source}')
    return True


a.binaries = list(filter(allowed, a.binaries))
a.datas = list(filter(allowed, a.datas))
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name='ProjectPlanner',
          console=False, upx=False, icon=['assets/Planner-Mixed.ico'])
coll = COLLECT(exe, a.binaries, a.datas, upx=False, name='ProjectPlanner')
