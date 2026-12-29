# The command line. Build with build-windows.bat.
import sys

sys.path.insert(0, SPECPATH)
from build_info import ICON, ROOT, version_info

a = Analysis([str(ROOT / "packaging/console.py")], pathex=[str(ROOT)],
             excludes=["tkinter", "PySide6", "shiboken6"])
exe = EXE(PYZ(a.pure), a.scripts, a.binaries, a.datas, name="CleanRipStudio-cli", console=True,
          upx=False, icon=ICON,
          version=version_info("CleanRipStudio-cli.exe", "CleanRip Studio command line"))
