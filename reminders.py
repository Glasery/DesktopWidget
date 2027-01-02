"""Напоминания в календаре: что на какой день назначено. Лежат в общих настройках, ключ plans."""
from datetime import date

LIMIT = 200  # знаков в тексте


def make(day, text, yearly):
    return {"date": day.isoformat(), "text": " ".join(text.split())[:LIMIT], "yearly": yearly}


def clean(plans):
    """Файл настроек могли поправить руками: берём только то, что понимаем."""
    good = []
    for x in plans:
        try:
            plan = make(date.fromisoformat(x["date"]), x["text"], x.get("yearly") is True)
        except (TypeError, KeyError, ValueError, AttributeError):
            continue
        if plan["text"]:
            good.append(plan)
    return good


def occurs(plan, year):
    """На какой день этого года приходится; None - ни на какой."""
    day = date.fromisoformat(plan["date"])
    if year != day.year and not (plan["yearly"] and year > day.year):
        return None
    try:
        return day.replace(year=year)
    except ValueError:  # 29 февраля в обычный год
        return date(year, 2, 28)


def on_days(plans, first, last):
    """{день: [тексты]} за промежуток не длиннее года."""
    found = {}
    for plan in plans:
        for year in {first.year, last.year}:
            day = occurs(plan, year)
            if day and first <= day <= last:
                found.setdefault(day, []).append(plan["text"])
    return found


def ahead(plans, today):
    """[(ближайший день, напоминание)]: сначала предстоящие, потом прошедшие."""
    days = []
    for plan in plans:
        day = occurs(plan, today.year)
        if plan["yearly"] and day and day < today:
            day = occurs(plan, today.year + 1)
        days.append((day or date.fromisoformat(plan["date"]), plan))
    return sorted(days, key=lambda x: (x[0] < today, x[0], x[1]["text"]))
