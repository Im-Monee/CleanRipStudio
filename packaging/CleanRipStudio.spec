# The window. Build with build-windows.bat.
import sys

sys.path.insert(0, SPECPATH)
from build_info import ICON, ROOT, version_info

package = ROOT / "cleanripstudio"
a = Analysis(
    [str(ROOT / "packaging/window.py")],
    pathex=[str(ROOT)],
    datas=[(str(package / "fonts"), "cleanripstudio/fonts"),
           (str(package / "images"), "cleanripstudio/images")],
    excludes=["tkinter", "PySide6.QtNetwork", "PySide6.QtQml", "PySide6.QtQuick"],
)

# Qt brings much more than a simple window needs.
PLUGINS = {"platforms/qwindows.dll", "imageformats/qsvg.dll", "imageformats/qjpeg.dll",
           "imageformats/qico.dll", "iconengines/qsvgicon.dll"}
QT = {"qt6core.dll", "qt6gui.dll", "qt6widgets.dll", "qt6svg.dll"}


def wanted(name):
    name = name.replace("\\", "/")
    if "/plugins/" in name:
        return name.split("/plugins/")[1].lower() in PLUGINS
    if "/translations/" in name:
        return False
    file = name.rsplit("/", 1)[-1].lower()
    return file != "opengl32sw.dll" and (not file.startswith("qt6") or file in QT)


a.binaries = [entry for entry in a.binaries if wanted(entry[0])]
a.datas = [entry for entry in a.datas if wanted(entry[0])]
exe = EXE(PYZ(a.pure), a.scripts, a.binaries, a.datas, name="CleanRipStudio", console=False,
          upx=False, icon=ICON,
          version=version_info("CleanRipStudio.exe", "CleanRip Studio"))
