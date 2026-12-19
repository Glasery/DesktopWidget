"""Сколько ресурсов едят старые гаджеты и новый виджет.

Запуск:  .venv\\Scripts\\python measure.py [секунд]
Процент ЦП - доля всего процессора, как в диспетчере задач.
"""
import sys
import time
from pathlib import Path

import winstat

sys.stdout.reconfigure(encoding="utf-8")
secs = float(sys.argv[1]) if len(sys.argv) > 1 else 60
pid_file = Path(__file__).with_name("widget.pid")
widget_pids = set(map(int, pid_file.read_text().split())) if pid_file.exists() else set()


def snap():
    return {p.pid: p for p in winstat.processes()}


def label(p):
    if p.pid in widget_pids and (p.name.lower().startswith("python") or p.name.lower() == "desktopwidget.exe"):
        return "новый виджет"
    return {"sidebar.exe": "старые гаджеты (sidebar)",
            "wmiprvse.exe": "служба WMI (WmiPrvSE)"}.get(p.name.lower())


i0, t0 = winstat.cpu_times()
a, start = snap(), time.perf_counter()
time.sleep(secs)
b, dt = snap(), time.perf_counter() - start
i1, t1 = winstat.cpu_times()

print(f"Замер {dt:.0f} с. Весь процессор занят на {100 * (1 - (i1 - i0) / (t1 - t0)):.1f}%")
for pid, p in sorted(b.items(), key=lambda x: label(x[1]) or ""):
    if label(p):
        old = a.get(pid)
        cpu = (p.cpu - (old.cpu if old else 0)) / 1e7 / dt / winstat.CPU_COUNT * 100
        print(f"{label(p):26} pid {pid:<6} ЦП {cpu:6.3f}%   память {p.private / 2**20:6.1f} МБ")
