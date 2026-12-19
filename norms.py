"""Запоминает, сколько обычно ест каждая программа, и замечает необычное.

Уровни: 0 - обычно, 1 - жёлтый (много или нетипично), 2 - красный (очень много).
"""
import json
import math
import time
from tempfile import NamedTemporaryFile

import winstat
from lang import num, tr

FAST = 20             # с: короткие всплески не считаем
CPU_NORM = 3600       # с: за сколько привыкает к новой нагрузке на процессор
MEM_NORM = 6 * 3600   # с: то же для памяти
LEARN = 600           # с: пока программу видели меньше, «нетипично» не говорим
ONE_CORE = max(5.0, 95 / winstat.CPU_COUNT)  # % ЦП: занято целое ядро
CPU_HEAVY, CPU_EXTREME = 25, 50              # % всего процессора
MEM_HEAVY, MEM_EXTREME = .25, .40            # доля всей памяти
FORGET = 30 * 86400


def _pct(x):
    return num(x) + "%"


def _gb(x):
    return f"{num(x / 2**30)} {tr('ГБ')}"


class Norms:
    def __init__(self, path):
        self.path, self.fast, self.saved = path, {}, time.time()
        self.db = {}
        self.can_save = False
        try:
            raw = path.read_bytes()
        except FileNotFoundError:
            self.can_save = True
            return
        except OSError:
            return  # до следующей загрузки не затираем непрочитанную историю
        try:
            data = json.loads(raw.decode("utf-8-sig"))
        except (ValueError, RecursionError):
            data = None
        if not isinstance(data, dict):
            try:
                with NamedTemporaryFile(dir=path.parent, prefix=path.name + ".", suffix=".bak",
                                        delete=False) as backup:
                    backup.write(raw)
            except OSError:
                return
            self.can_save = True
            return
        self.can_save = True
        for name, row in data.items():
            # [обычный ЦП %, обычная память, сколько секунд видели, когда видели]
            if not isinstance(row, list) or len(row) != 4:
                continue
            if not all(type(v) in (int, float) and 0 <= v < math.inf for v in row):
                continue
            cpu, mem, seconds, last = row
            if (cpu <= 100 and mem < 2**64 and seconds <= self.saved
                    and self.saved - FORGET < last <= self.saved + 1):
                self.db[name] = row

    def update(self, dt, cpu, mem, ram):
        """cpu: {имя: % ЦП}, mem: {имя: байты}. Возвращает два словаря {имя: (уровень, почему)}."""
        now, dt = time.time(), min(max(dt, .1), 60)
        k = 1 - math.exp(-dt / FAST)
        fast, cpu_flags, mem_flags = {}, {}, {}
        for name, c in cpu.items():
            m = mem[name]
            f = self.fast.get(name, 0.0)
            f = fast[name] = f + k * (c - f)
            r = self.db.get(name)
            if r is None or now - r[3] >= FORGET:
                r = self.db[name] = [c, float(m), 0.0, now]
            learned = r[2] >= LEARN

            if f >= CPU_HEAVY:
                cpu_flags[name] = (2 if f >= CPU_EXTREME else 1,
                                   tr("Сильно грузит процессор: {}").format(_pct(f)))
            elif learned and f >= ONE_CORE and f >= 4 * r[0]:
                cpu_flags[name] = (1, tr("Нетипично: сейчас {}, обычно {}")
                                   .format(_pct(f), _pct(r[0])))
            if m >= MEM_HEAVY * ram:
                mem_flags[name] = (2 if m >= MEM_EXTREME * ram else 1,
                                   tr("Занимает {}% всей памяти").format(round(100 * m / ram)))
            elif learned and m >= 2**30 and m >= 2 * r[1]:
                mem_flags[name] = (1, tr("Нетипично: сейчас {}, обычно {}")
                                   .format(_gb(m), _gb(r[1])))

            r[2] += dt
            r[0] += max(1 - math.exp(-dt / CPU_NORM), dt / r[2]) * (c - r[0])
            r[1] += max(1 - math.exp(-dt / MEM_NORM), dt / r[2]) * (m - r[1])
            r[3] = now
        self.fast = fast
        if now - self.saved > 600:
            self.save()
        return cpu_flags, mem_flags

    def save(self):
        self.saved = time.time()
        if not self.can_save:
            return
        data = {n: [round(c, 3), round(m), round(s), round(t)]
                for n, (c, m, s, t) in self.db.items() if self.saved - t < FORGET}
        tmp = self.path.with_suffix(".tmp")
        try:
            tmp.write_text(json.dumps(data, ensure_ascii=False), "utf-8", errors="backslashreplace")
            tmp.replace(self.path)
        except OSError:
            pass
