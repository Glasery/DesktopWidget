"""Сравнение двух доверенных сборок DesktopWidget с поддержкой --check-portable --timing.

Запуск: python measure_startup.py dist/DesktopWidget.exe DesktopWidget/DesktopWidget.exe
Считаем время до отрисовки первого кадра без показа окна. Кеш Windows не сбрасываем.
"""
import argparse
import os
import subprocess
import time
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory


def measure(exe):
    env = dict(os.environ, PATH=str(Path(os.environ["SystemRoot"]) / "System32"))
    with TemporaryDirectory() as cwd:
        marker = Path(cwd) / "first-frame.ns"
        start = time.perf_counter_ns()
        subprocess.run([str(exe), "--check-portable", "--timing"], cwd=cwd, env=env,
                       check=True, timeout=90)
        end = time.perf_counter_ns()
        if not marker.is_file():
            raise ValueError(f"{exe}: нет first-frame.ns. Нужна сборка с поддержкой --timing.")
        frame = int(marker.read_text(encoding="ascii"))
        if not start <= frame <= end:
            raise ValueError(f"{exe}: неверное время первого кадра.")
        return (frame - start) / 1e9


def compare(pair, runs):
    samples = {exe: [] for exe in pair}
    for i in range(runs + 1):
        for exe in (pair[::-1] if i % 2 else pair):
            samples[exe].append(measure(exe))
    return samples


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("exe", type=Path, nargs=2, help="Два EXE, ZIP нужно распаковать заранее")
    parser.add_argument("--runs", type=int, default=4, help="Повторов после первого запуска (4)")
    args = parser.parse_args()
    pair = [path.resolve() for path in args.exe]
    if args.runs < 1:
        parser.error("--runs должно быть положительным")
    if not all(path.is_file() and path.suffix.lower() == ".exe" for path in pair):
        parser.error("Укажите пути к двум существующим EXE")
    if pair[0].samefile(pair[1]):
        parser.error("Укажите разные сборки")
    try:
        samples = compare(pair, args.runs)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(1, f"Ошибка замера: {error}\n")
    for exe, (first, *rest) in samples.items():
        print(exe)
        print(f"Первый запуск: {first:.3f} с, медиана следующих {len(rest)}: {median(rest):.3f} с")
        print("Повторы, с:", ", ".join(f"{value:.3f}" for value in rest))


if __name__ == "__main__":
    main()
