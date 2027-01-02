"""Настройки виджета: чтение с проверкой и запись, при которой прежний файл не теряется."""
import json
import os

INTERVALS = 1, 2, 3, 5, 10  # с: на выбор в меню


def _whole(x):
    return type(x) is int and abs(x) < 2**31  # True для Python тоже целое, но не для нас


def _fits(key, value, default):
    if value is None:
        return default is None
    if key in ("pos", "corner"):
        return isinstance(value, list) and len(value) == 2 and all(map(_whole, value))
    if key == "curtain":  # список - из прежних версий
        return value == "full" or _whole(value) or \
            isinstance(value, list) and bool(value) and all(map(_whole, value))
    if key == "plans":  # сами напоминания проверит reminders.clean: из-за одного не теряем все
        return isinstance(value, list)
    if key == "interval":
        return _whole(value) and value in INTERVALS
    if key in ("top_cpu", "top_memory"):
        return _whole(value) and value >= 0
    if isinstance(default, list):
        return isinstance(value, list) and all(isinstance(x, str) for x in value)
    return type(value) is (str if default is None else type(default))


def load(path, defaults):
    """(настройки, можно ли потом записывать этот файл). Негодные значения - как по умолчанию."""
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        return dict(defaults), True
    except OSError:  # файл занят или закрыт: не затираем то, что не смогли прочитать
        return dict(defaults), False
    try:
        data = json.loads(raw.decode("utf-8-sig"))
    except (ValueError, RecursionError):
        data = None
    if not isinstance(data, dict):  # например, свет выключили во время записи
        try:
            path.with_suffix(".bak").write_bytes(raw)
        except OSError:
            return dict(defaults), False
        return dict(defaults), True
    good = {k: v for k, v in data.items() if k not in defaults or _fits(k, v, defaults[k])}
    # настройки, в которых языка ещё нет: тогда виджет был только русским
    return {**defaults, "lang": "ru", **good}, True


def save(path, cfg):
    """Сначала пишет рядом и только потом заменяет: сбой посередине прежний файл не испортит."""
    tmp = path.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8", errors="backslashreplace") as f:
        json.dump(cfg, f, ensure_ascii=False)
        f.flush()
        os.fsync(f.fileno())
    tmp.replace(path)
