"""Загрузка и сохранение настроек виджета без зависимости от Qt."""
import hashlib
import json
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory

INTERVALS = 1, 2, 3, 5, 10


class Store:
    def __init__(self, path):
        self.path, self.backup, self.error = path, None, None
        self.pc = self.session = None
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

    def settle(self, pc):
        """Сбрасываем настройки места только при известной смене компьютера."""
        self.pc = (pc or "").strip()
        previous = self.cfg["pc"]
        if not self.pc or (previous and previous.casefold() == self.pc.casefold()):
            return False
        if previous:
            self.cfg.update(pos=None, curtain=None, steam=None)
        self.cfg["pc"] = self.pc
        return True

    def history(self, path):
        """Выбор файла зависит от текущего ПК, а не от сбрасываемых настроек."""
        if not self.pc:
            return self.session_history(path)
        current = history_path(path, self.pc)
        owner = self.cfg["norms_pc"]
        if self.error is not None:
            # При временной ошибке чтения настроек владелец старого файла
            # может стать известен при повторном запуске.
            return current if current.is_file() else self.session_history(path)
        if owner:
            target = history_path(path, owner)
            try:
                migrate_history(path, target)
            except OSError:
                if target == current:
                    return self.session_history(path)
        return current

    def session_history(self, path):
        if self.session is None:
            self.session = TemporaryDirectory()
        return Path(self.session.name) / path.name

    def save(self):
        # Если прочитать или скопировать оригинал не удалось, не затираем его.
        if self.error is None:
            save(self.path, self.cfg)


def history_path(path, pc):
    key = hashlib.sha256(pc.casefold().encode("utf-8", "surrogatepass")).hexdigest()[:16]
    return path.with_name(f"{path.stem}.{key}{path.suffix}")


def migrate_history(path, target):
    """Копируем старые нормы один раз. Оригинал и уже существующую историю не трогаем."""
    try:
        target.stat()
        return
    except FileNotFoundError:
        pass
    try:
        raw = path.read_bytes()
        if not isinstance(json.loads(raw.decode("utf-8-sig")), dict):
            return
    except (FileNotFoundError, ValueError, RecursionError):
        return
    out = NamedTemporaryFile(dir=path.parent, delete=False)
    tmp = Path(out.name)
    try:
        with out:
            out.write(raw)
        tmp.rename(target)  # в Windows не заменяет существующий файл
    finally:
        tmp.unlink(missing_ok=True)


def normalize(data):
    cfg = {"pos": None, "interval": 2,
           "curtain": None, "curtain_solid": False,
           "theme": None, "steam": None, "pc": None, "norms_pc": None,
           "lang": None, "clock": None,
           "hidden": [], "extra": [], "compact": False,
           "top_cpu": 5, "top_memory": 5,
           "details": [], "unit": None, "graph": "line",
           "meter": "solid", "thickness": 4, "rest": False, "ip": True, "mic": False}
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

    # До раздельной истории norms.json принадлежал ПК, указанному в настройках.
    # Явное null оставляем: при сбросе настроек владелец неизвестен.
    data.setdefault("norms_pc", data.get("pc"))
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
