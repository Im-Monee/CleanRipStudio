"""Build the programs and the file to download, for the computer this runs on."""

import os
import subprocess
import sys
import tarfile
import tempfile
import zipfile

from build_info import HAS_WINDOW, HERE, ROOT, SUFFIX, WINDOWS, package_name

DIST = ROOT / "dist"
NAMES = ("CleanRipStudio", "CleanRipStudio-cli") if HAS_WINDOW else ("CleanRipStudio-cli",)


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="cleanripstudio-build-") as temp:
        jobs = {}
        for name in NAMES:
            print(f"Building {name}{SUFFIX}...", flush=True)
            env = {**os.environ, "PYINSTALLER_CONFIG_DIR": os.path.join(temp, name, "cache")}
            jobs[name] = subprocess.Popen(
                [sys.executable, "-m", "PyInstaller", "--noconfirm", "--log-level", "WARN",
                 "--distpath", str(DIST), "--workpath", os.path.join(temp, name),
                 str(HERE / f"{name}.spec")], cwd=ROOT, env=env)
        failed = [name for name, job in jobs.items() if job.wait()]
    if failed:
        print(f"Could not build: {', '.join(failed)}")
        return 1
    files = {f"{name}{SUFFIX}": DIST / f"{name}{SUFFIX}" for name in NAMES}
    files["README.md"] = ROOT / "README.md"
    files |= {f"licenses/{path.name}": path for path in sorted((ROOT / "licenses").iterdir())}
    if WINDOWS:
        target = DIST / f"{package_name()}.zip"
        with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
            for name, path in files.items():
                archive.write(path, name)
    else:
        # Unlike a zip, this keeps the programs executable. Everything is in one folder.
        target = DIST / f"{package_name()}.tar.gz"
        with tarfile.open(target, "w:gz") as archive:
            for name, path in files.items():
                entry = archive.gettarinfo(path, f"{package_name()}/{name}")
                entry.uid = entry.gid = 0
                entry.uname = entry.gname = ""
                entry.mode = 0o755 if name in NAMES else 0o644
                with path.open("rb") as file:
                    archive.addfile(entry, file)
    print(f"Done: {target}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
