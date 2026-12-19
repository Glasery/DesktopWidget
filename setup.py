"""Готовит виджет к работе в этой папке и на этом компьютере. Запускается через setup.bat.

Папку .venv можно копировать вместе с виджетом: библиотеки в ней годятся, чинится только
путь к Python. Без неё библиотеки скачаются из интернета.
"""
import os
import struct
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
VENV, LINK = HERE / ".venv", HERE / "Start widget.lnk"
PYTHON = VENV / "Scripts" / "python.exe"


def works():
    if not PYTHON.exists():
        return False
    check = """import sys, PySide6.QtWidgets, pynvml
from importlib.metadata import version
print("Python", sys.version.split()[0])
for name in ("PySide6_Essentials", "nvidia-ml-py"):
    print(name, version(name))
"""
    result = subprocess.run([str(PYTHON), "-c", check], capture_output=True, text=True)
    if result.returncode:
        return False
    print(result.stdout, end="")
    return True


def make_link():
    script = ("$s = (New-Object -ComObject WScript.Shell).CreateShortcut($env:W_LINK);"
              "$s.TargetPath = $env:W_EXE; $s.Arguments = '\"' + $env:W_FILE + '\"';"
              "$s.WorkingDirectory = $env:W_DIR; $s.Save()")
    subprocess.run(["powershell", "-NoProfile", "-Command", script], check=True, env={
        **os.environ, "W_LINK": str(LINK), "W_EXE": str(PYTHON.with_name("pythonw.exe")),
        "W_FILE": str(HERE / "widget.pyw"), "W_DIR": str(HERE)})


def main():
    if sys.version_info < (3, 10) or struct.calcsize("P") != 8:
        sys.exit("Нужен 64-разрядный Python 3.10 или новее: https://www.python.org/downloads/")
    if not works():
        print("Настраиваю Python для виджета...")
        subprocess.run([sys.executable, "-m", "venv", str(VENV)], check=True)
        if not works():
            print("Скачиваю библиотеки, это может занять несколько минут...")
            subprocess.run([str(PYTHON), "-m", "pip", "install", "--disable-pip-version-check",
                            "-r", str(HERE / "requirements.txt")], check=True)
            if not works():
                sys.exit("Библиотеки установлены, но не загружаются.")
    make_link()
    print("Готово. Виджет запускается ярлыком «Start widget» в этой папке.")
    if "--no-start" not in sys.argv:
        os.startfile(LINK)


if __name__ == "__main__":
    try:
        main()
    except (OSError, subprocess.CalledProcessError) as e:
        sys.exit(f"Не получилось: {e}")
