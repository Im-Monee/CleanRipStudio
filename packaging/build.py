"""Build both programs and the zip. Started by build-windows.bat."""

import os
import subprocess
import sys
import tempfile
import zipfile

from build_info import HERE, ROOT, VERSION

DIST = ROOT / "dist"
NAMES = ("CleanRipStudio", "CleanRipStudio-cli")


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="cleanripstudio-build-") as temp:
        jobs = {}
        for name in NAMES:
            print(f"Building {name}.exe...", flush=True)
            env = {**os.environ, "PYINSTALLER_CONFIG_DIR": os.path.join(temp, name, "cache")}
            jobs[name] = subprocess.Popen(
                [sys.executable, "-m", "PyInstaller", "--noconfirm", "--log-level", "WARN",
                 "--distpath", str(DIST), "--workpath", os.path.join(temp, name),
                 str(HERE / f"{name}.spec")], cwd=ROOT, env=env)
        failed = [name for name, job in jobs.items() if job.wait()]
    if failed:
        print(f"Could not build: {', '.join(failed)}")
        return 1
    target = DIST / f"CleanRipStudio-{VERSION}-windows.zip"
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for name in NAMES:
            archive.write(DIST / f"{name}.exe", f"{name}.exe")
        archive.write(ROOT / "README.md", "README.md")
        for path in sorted((ROOT / "licenses").iterdir()):
            archive.write(path, f"licenses/{path.name}")
    print(f"Done: {target}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
