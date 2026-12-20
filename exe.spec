"""Сборка exe: pip install -r requirements.txt pyinstaller==6.22.3, затем pyinstaller exe.spec.

Результаты в dist: папка DesktopWidget, архив DesktopWidget.zip и отдельный DesktopWidget.exe.
"""
import re
import shutil
import sys
from pathlib import Path

from PyInstaller.utils.win32 import versioninfo as v

sys.path.insert(0, SPECPATH)
from updates import VERSION as RELEASE

VERSION = *RELEASE, 0
NAME = "DesktopWidget"
text = ".".join(map(str, VERSION[:3]))
info = v.VSVersionInfo(v.FixedFileInfo(VERSION, VERSION), [
    v.StringFileInfo([v.StringTable("040904B0", [
        v.StringStruct("FileDescription", NAME), v.StringStruct("ProductName", NAME),
        v.StringStruct("FileVersion", text), v.StringStruct("ProductVersion", text),
        v.StringStruct("OriginalFilename", NAME + ".exe"),
        v.StringStruct("LegalCopyright", "MIT License")])]),
    v.VarFileInfo([v.VarStruct("Translation", [0x409, 1200])])])

a = Analysis(["widget.pyw"], hiddenimports=["pynvml"],
             excludes=["tkinter", "unittest", "pydoc", "PySide6.QtNetwork", "PySide6.QtSvg",
                       "PySide6.QtOpenGL"])
# части Qt, которыми виджет не пользуется
extra = re.compile(r"translations|opengl32sw|Qt6(Network|Svg|Pdf|Qml|Quick|OpenGL|VirtualKeyboard)|"
                   r"QtNetwork|plugins.(imageformats|iconengines|tls|networkinformation|generic|"
                   r"platforminputcontexts)|platforms.q(direct2d|minimal|offscreen)", re.I)
a.binaries = [x for x in a.binaries if not extra.search(x[0])]
a.datas = [x for x in a.datas if not extra.search(x[0])]
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name=NAME, console=False, upx=False,
          version=info)
COLLECT(exe, a.binaries, a.datas, name=NAME, upx=False)

folder = Path(DISTPATH, NAME)
shutil.copy(Path(SPECPATH, "LICENSE"), folder / "LICENSE.txt")
shutil.copytree(Path(SPECPATH, "licenses"), folder / "licenses")
shutil.make_archive(str(folder), "zip", DISTPATH, NAME)

# Те же модули, библиотеки, лицензии и версия в одном файле.
licenses = [("LICENSE.txt", str(folder / "LICENSE.txt"), "DATA")]
licenses.extend((file.relative_to(folder).as_posix(), str(file), "DATA")
                for file in sorted((folder / "licenses").rglob("*")) if file.is_file())
EXE(pyz, a.scripts, a.binaries, a.datas, licenses, name=NAME, console=False, upx=False,
    version=info)
