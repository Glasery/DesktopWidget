"""Собирает и проверяет EXE и ZIP для Windows x64 в чистом временном каталоге."""
import argparse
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


def build(root, kind):
    single = kind == "exe"
    stage = root / kind
    stage.mkdir()
    args = [sys.executable, "-m", "PyInstaller", "--onefile" if single else "--onedir",
            "--windowed", "--noupx", "--name", NAME, "--specpath", str(stage),
            "--workpath", str(stage / "build"), "--distpath", str(stage)]
    if single:
        notices(stage)
        for file, dest in (("licenses", "licenses"), ("LICENSE.txt", ".")):
            args.extend(["--add-data", f"{stage / file}:{dest}"])
    subprocess.run([*args, str(ROOT / "widget.pyw")], cwd=ROOT, check=True)

    check = stage / "Проверка сборки"
    check.mkdir()
    if single:
        artifact = stage / (NAME + ".exe")
        exe = check / artifact.name
        shutil.copyfile(artifact, exe)
    else:
        notices(stage / NAME)
        artifact = Path(shutil.make_archive(str(stage / (NAME + "-win-x64")), "zip", stage, NAME))
        shutil.unpack_archive(artifact, check)
        exe = check / NAME / (NAME + ".exe")
    env = dict(os.environ, PATH=str(Path(os.environ["SystemRoot"]) / "System32"))
    subprocess.run([str(exe), "--check-portable"], cwd=check, env=env, timeout=90, check=True)
    return artifact


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--format", choices=("exe", "zip", "both"), default="both")
    kind = parser.parse_args().format
    if sys.platform != "win32" or platform.machine().lower() not in ("amd64", "x86_64") or sys.maxsize < 2**32:
        sys.exit("Нужен 64-разрядный Python для Windows x64.")
    dist = ROOT / "dist"
    dist.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=dist) as temp:
        formats = ("exe", "zip") if kind == "both" else (kind,)
        artifacts = [build(Path(temp), fmt) for fmt in formats]
        for artifact in artifacts:
            target = dist / artifact.name
            artifact.replace(target)
            print(target)


if __name__ == "__main__":
    main()
