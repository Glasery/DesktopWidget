"""Загрузка и сохранение настроек виджета без зависимости от Qt."""
import json
from pathlib import Path
from tempfile import NamedTemporaryFile

INTERVALS = 1, 2, 3, 5, 10


class Store:
    def __init__(self, path):
        self.path, self.backup, self.error = path, None, None
        self.cfg = normalize(None)
        try:
            raw = path.read_bytes()
        except FileNotFoundError:
            return
        except OSError as e:
            self.error = str(e)
            return
        try:
            data = json.loads(raw.decode("utf-8-sig"))
        except (ValueError, RecursionError):
            data = None
        if isinstance(data, dict):
            self.cfg = normalize(data)
            return
        # До первой записи сохраним исходные байты, даже если испорчена кодировка.
        try:
            with NamedTemporaryFile(dir=path.parent, prefix=path.name + ".", suffix=".bak",
                                    delete=False) as out:
                out.write(raw)
            self.backup = out.name
        except OSError as e:
            self.error = str(e)

    def save(self):
        # Если прочитать или скопировать оригинал не удалось, не затираем его.
        if self.error is None:
            save(self.path, self.cfg)


def normalize(data):
    cfg = {"pos": None, "interval": 2,
           "curtain": None, "curtain_solid": False,
           "theme": None, "steam": None, "pc": None,
           "lang": None, "clock": None,
           "hidden": [], "extra": [], "compact": False,
           "top_cpu": 5, "top_memory": 5,
           "details": [], "unit": None, "graph": "line",
           "meter": "solid", "thickness": 4, "rest": False, "ip": True}
    if data is None:
        return cfg
    # В первых версиях язык не записывался, виджет был только русским.
    data.setdefault("lang", "ru")
    for old in "locked", "calendar":
        data.pop(old, None)
    if data.pop("sections", False) is True:
        data.update(meter="medium", thickness=7)
    width = data.get("curtain")
    if isinstance(width, list) and width:  # [слева, (сверху,) справа(, снизу)]
        data["curtain"] = width[len(width) // 2]

    for key, value in data.items():
        if key == "pos":
            if not (isinstance(value, list) and len(value) == 2 and
                    all(type(x) is int and -2**31 <= x < 2**31 for x in value)):
                continue
        elif key == "curtain":
            if value != "full" and not (type(value) is int and 0 <= value < 2**31):
                continue
        elif key in cfg:
            default = cfg[key]
            # bool в Python тоже целое, но true не должно задавать интервал.
            if type(value) is not (str if default is None else type(default)):
                continue
            if isinstance(value, list) and not all(isinstance(x, str) for x in value):
                continue
            if key == "interval" and value not in INTERVALS:
                continue
            if key in ("top_cpu", "top_memory") and value < 0:
                continue
        cfg[key] = value
    return cfg


def save(path, cfg):
    """Заменяем файл лишь после успешной записи в той же папке."""
    out = NamedTemporaryFile("w", dir=path.parent, encoding="utf-8",
                             errors="backslashreplace", delete=False)
    tmp = Path(out.name)
    try:
        with out:
            json.dump(cfg, out, ensure_ascii=False)
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)
