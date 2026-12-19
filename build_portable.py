"""Собирает и проверяет ZIP для Windows x64 в чистом временном каталоге."""
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import pynvml
import PySide6

ROOT = Path(__file__).resolve().parent
NAME = "DesktopWidget"


def notices(folder):
    dest = folder / "licenses"
    shutil.copytree(ROOT / "licenses", dest)
    shutil.copyfile(ROOT / "LICENSE", folder / "LICENSE.txt")
    shutil.copyfile(Path(sys.base_prefix) / "LICENSE.txt", dest / "Python.txt")
    header = Path(pynvml.__file__).read_text("utf-8").split("#####")[1]
    (dest / "NVIDIA.txt").write_text(header, "utf-8")
    version = PySide6.__version__
    (dest / "Qt.txt").write_text(
        f"Qt, PySide6 and Shiboken {version} — The Qt Company and contributors.\n"
        "Distributed as shared libraries under LGPL v3. Sources and build instructions:\n"
        f"https://download.qt.io/archive/qt/{version.rsplit('.', 1)[0]}/{version}/single/\n"
        f"https://code.qt.io/cgit/pyside/pyside-setup.git/?h=v{version}\n", "utf-8")


def main():
    if sys.platform != "win32" or platform.machine().lower() not in ("amd64", "x86_64") or sys.maxsize < 2**32:
        sys.exit("Нужен 64-разрядный Python для Windows x64.")
    dist = ROOT / "dist"
    dist.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=dist) as temp:
        root = Path(temp)
        subprocess.run([sys.executable, "-m", "PyInstaller", "--onedir", "--windowed",
                        "--noupx", "--name", NAME, "--specpath", temp, "--workpath", str(root / "build"),
                        "--distpath", temp, str(ROOT / "widget.pyw")], cwd=ROOT, check=True)
        notices(root / NAME)
        archive = shutil.make_archive(str(root / (NAME + "-win-x64")), "zip", root, NAME)
        unpacked = root / "Проверка ZIP"
        shutil.unpack_archive(archive, unpacked)
        exe = unpacked / NAME / (NAME + ".exe")
        env = dict(os.environ, PATH=str(Path(os.environ["SystemRoot"]) / "System32"))
        subprocess.run([str(exe), "--check-portable"], cwd=unpacked, env=env, timeout=60, check=True)
        target = dist / Path(archive).name
        Path(archive).replace(target)
        print(target)


if __name__ == "__main__":
    main()
