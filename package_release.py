"""Check the reviewed distribution inputs and assemble a Windows candidate."""
import hashlib
import json
import re
import shutil
import sys
from importlib.metadata import version
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED


def digest(path):
    data = path.read_bytes()
    if path.name in ("package-lock.json", "requirements-desktop.txt", "THIRD_PARTY_NOTICES.md"):
        data = data.replace(b"\r\n", b"\n")
    return hashlib.sha256(data).hexdigest()


def inventory(app):
    inputs = [Path("package-lock.json"), Path("requirements-desktop.txt")]
    notices = [Path("LICENSE"), Path("THIRD_PARTY_NOTICES.md")]
    notices.extend(p for p in Path("licenses").rglob("*") if p.is_file())
    reviewed = {p.as_posix(): digest(p) for p in inputs + notices}
    for p in (app / "_internal").rglob("*"):
        if p.suffix.lower() in {".dll", ".pyd", ".jar", ".exe"} or (
            p.suffix == ".js" and p.parent.name != "assets"
        ):
            reviewed[p.relative_to(app).as_posix()] = digest(p)
    return reviewed, notices


def verify_frontend(app, archive=None):
    """Require the complete Vite output in both the onedir tree and ZIP."""
    dist = Path("dist")
    index = dist / "index.html"
    if not index.is_file():
        raise SystemExit("Missing dist/index.html")
    refs = re.findall(r'(?:src|href)=["\']/([^"\']+)["\']', index.read_text(encoding="utf8"))
    assets = {ref.split("?")[0] for ref in refs}
    if not all(any(ref.endswith(ext) for ref in assets) for ext in (".js", ".css")):
        raise SystemExit("Missing JS or CSS references in dist/index.html")
    files = {p.relative_to(dist).as_posix() for p in dist.rglob("*") if p.is_file()}
    if assets - files:
        raise SystemExit(f"Missing frontend assets: {sorted(assets - files)}")
    for name in sorted(files):
        expected = (dist / name).read_bytes()
        path = app / "_internal" / "dist" / name
        if not expected or not path.is_file() or path.read_bytes() != expected:
            raise SystemExit(f"Missing or invalid frontend file: {path}")
        if archive is not None:
            entry = f"ProjectPlanner/_internal/dist/{name}"
            if entry not in archive.namelist() or archive.read(entry) != expected:
                raise SystemExit(f"Missing or invalid ZIP entry: {entry}")


def assemble(folder, release):
    app = folder / "ProjectPlanner"
    verify_frontend(app)
    reviewed, notices = inventory(app)
    if reviewed != json.loads(Path("distribution.json").read_text()):
        raise SystemExit("Distribution changed: review dependencies, binaries and notices first")
    for line in Path("requirements-desktop.txt").read_text().splitlines():
        name, expected = line.split("==")
        if version(name) != expected:
            raise SystemExit(f"Unexpected version of {name}")
    packages = json.loads(Path("package-lock.json").read_bytes())["packages"]
    for name in ("react", "react-dom", "scheduler", "lucide-react", "vite"):
        path = "node_modules/" + name
        if json.loads(Path(path, "package.json").read_bytes())["version"] != packages[path]["version"]:
            raise SystemExit(f"Unexpected version of {name}")
    for p in notices:
        dest = app / p
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(p, dest)
    archive = folder / f"ProjectPlanner-Portable-v{release}.zip"
    with ZipFile(archive, "x", ZIP_DEFLATED) as z:
        for p in sorted(app.rglob("*")):
            if p.is_file():
                if p.suffix.lower() in {".log", ".db", ".sqlite", ".sqlite3", ".bak", ".pyc"}:
                    raise SystemExit(f"Unexpected file: {p}")
                z.write(p, p.relative_to(folder))
    with ZipFile(archive) as z:
        verify_frontend(app, z)
        if z.testzip() or any(z.read("ProjectPlanner/" + p.as_posix()) != p.read_bytes() for p in notices):
            raise SystemExit("ZIP verification failed")
    # Stored outside the portable ZIP. Only exact old payloads may be retired.
    manifest = folder / "owned.sha256"
    with manifest.open("w", encoding="utf-8") as out:
        for item in sorted(app.rglob("*")):
            if item.is_file() and item.relative_to(app).parts[0] in ("_internal", "licenses"):
                print(hashlib.sha256(item.read_bytes()).hexdigest(), item.relative_to(app), sep="  ", file=out)
    print(archive, archive.stat().st_size, digest(archive))


if __name__ == "__main__":
    assemble(Path(sys.argv[1]), sys.argv[2])
