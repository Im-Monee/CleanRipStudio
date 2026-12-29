# The window. Built by build.py.
import sys

from PyInstaller.depend.bindepend import get_imports

sys.path.insert(0, SPECPATH)
from build_info import HOOKS, ICON, ROOT, version_info

package = ROOT / "cleanripstudio"
a = Analysis(
    [str(ROOT / "packaging/window.py")],
    pathex=[str(ROOT)],
    datas=[(str(package / "fonts"), "cleanripstudio/fonts"),
           (str(package / "images"), "cleanripstudio/images")],
    runtime_hooks=HOOKS,
    excludes=["tkinter", "PySide6.QtNetwork", "PySide6.QtQml", "PySide6.QtQuick"],
)

# Qt brings much more than a simple window needs.
PLUGINS = {"platforms/qwindows.dll", "imageformats/qsvg.dll", "imageformats/qjpeg.dll",
           "imageformats/qico.dll", "iconengines/qsvgicon.dll"}
QT = {"core", "gui", "widgets", "svg"}
if sys.platform == "linux":
    PLUGINS = {"platforms/libqxcb.so", "platforms/libqwayland.so",
               "platformthemes/libqxdgdesktopportal.so", "imageformats/libqsvg.so",
               "imageformats/libqjpeg.so", "imageformats/libqico.so", "iconengines/libqsvgicon.so",
               "platforminputcontexts/libcomposeplatforminputcontextplugin.so",
               "platforminputcontexts/libibusplatforminputcontextplugin.so",
               "wayland-decoration-client/libadwaita.so",
               "wayland-decoration-client/libbradient.so",
               "wayland-graphics-integration-client/libqt-plugin-wayland-egl.so",
               "wayland-shell-integration/libxdg-shell.so",
               "xcbglintegrations/libqxcb-egl-integration.so",
               "xcbglintegrations/libqxcb-glx-integration.so"}
    QT |= {"dbus", "xcbqpa", "opengl", "waylandclient", "wlshellintegration"}


def wanted(name):
    name = name.replace("\\", "/")
    if "/plugins/" in name:
        return name.split("/plugins/")[1].lower() in PLUGINS
    if "/translations/" in name:
        return False
    file = name.rsplit("/", 1)[-1].lower()
    library = file.removeprefix("lib").split(".")[0]  # libQt6Core.so.6 or Qt6Core.dll
    return file != "opengl32sw.dll" and (
        not library.startswith("qt6") or library.removeprefix("qt6") in QT)


a.binaries = [entry for entry in a.binaries if wanted(entry[0])]
a.datas = [entry for entry in a.datas if wanted(entry[0])]
if sys.platform == "linux":
    # The parts left out above brought libraries of the system with them, such as GTK.
    # Keep only those that something still needs. They are the ones outside any folder.
    libraries = {name: path for name, path, _ in a.binaries if "/" not in name}
    needed = [path for name, path, _ in a.binaries if "/" in name or name.startswith("libpython")]
    keep = {name for name in libraries if name.startswith("libpython")}
    while needed:
        for name, _ in get_imports(needed.pop()):
            name = name.rsplit("/", 1)[-1]
            if name in libraries and name not in keep:
                keep.add(name)
                needed.append(libraries[name])
    a.binaries = [entry for entry in a.binaries if "/" in entry[0] or entry[0] in keep]
exe = EXE(PYZ(a.pure), a.scripts, a.binaries, a.datas, name="CleanRipStudio", console=False,
          upx=False, icon=ICON,
          version=version_info("CleanRipStudio.exe", "CleanRip Studio"))
