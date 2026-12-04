#!/usr/bin/env python3
"""Состояния мест: что случилось с локацией и как это меняет мир.

Состояние лежит в сессии рядом с картой (``world["states"]``)::

    "Таверна": {"tag": "сгорела", "note": "бандиты", "since": 12,
                "flags": ["руины"]}

Таблица известных состояний задаёт поведение по умолчанию, а флаг его
перебивает: мастер сам решает, останется ли от места руина или оно
исчезнет с карты.  Незнакомое слово — не ошибка: у него нейтральные
эффекты и свой глиф, так что «проклята» не ломает карту.

Модуль не зависит от WorldState: принимает объект с полем ``states``.
"""

import re

from dndai.core.i18n import t

#: Нейтральное состояние: ничего не меняет, старые сессии ведут себя как раньше.
NEUTRAL = {
    "glyph": "",
    "passable": True,
    "market": True,
    "visible": True,
    "production": 1000,
    "price": 1000,
    "ruined": False,
}

#: Известные состояния: глиф на карте и эффекты (‰ для чисел).
STATES = {
    "разрушена": {
        "glyph": "▒",
        "market": False,
        "production": 0,
        "price": 1350,
        "ruined": True,
    },
    "сгорела": {
        "glyph": "▒",
        "market": False,
        "production": 0,
        "price": 1350,
        "ruined": True,
    },
    "уничтожена": {
        "glyph": "☠",
        "passable": False,
        "market": False,
        "production": 0,
        "price": 1000,
        "ruined": True,
    },
    "заброшена": {
        "glyph": "░",
        "market": False,
        "production": 300,
        "price": 1100,
        "ruined": True,
    },
    "осаждена": {
        "glyph": "⚔",
        "passable": False,
        "production": 500,
        "price": 1250,
    },
    "затоплена": {
        "glyph": "≈",
        "passable": False,
        "market": False,
        "production": 0,
        "price": 1200,
        "ruined": True,
    },
    "чума": {
        "glyph": "☣",
        "production": 400,
        "price": 1250,
    },
    "истощена": {
        "glyph": "∅",
        "production": 0,
        "price": 1100,
    },
}

#: Флаги перебивают таблицу: ими мастер решает судьбу места.
FLAGS = {
    "скрыть": {"visible": False, "passable": False},
    "непройти": {"passable": False},
    "без рынка": {"market": False},
    "торг": {"market": True},
    "руины": {"ruined": True, "glyph": "▒"},
    "живо": {"visible": True, "passable": True},
}

#: Слова-синонимы → каноническая метка.
ALIASES = {
    "цела": "цела",
    "цел": "цела",
    "цело": "цела",
    "целый": "цела",
    "норма": "цела",
    "ok": "цела",
    "разрушена": "разрушена",
    "разрушен": "разрушена",
    "разрушено": "разрушена",
    "руины": "разрушена",
    "ruined": "разрушена",
    "сгорела": "сгорела",
    "сгорел": "сгорела",
    "сгорело": "сгорела",
    "сожжена": "сгорела",
    "сожжено": "сгорела",
    "пожар": "сгорела",
    "burned": "сгорела",
    "заброшена": "заброшена",
    "заброшен": "заброшена",
    "заброшено": "заброшена",
    "пусто": "заброшена",
    "abandoned": "заброшена",
    "осаждена": "осаждена",
    "осаждён": "осаждена",
    "осажден": "осаждена",
    "осада": "осаждена",
    "в осаде": "осаждена",
    "siege": "осаждена",
    "затоплена": "затоплена",
    "затоплен": "затоплена",
    "затоплено": "затоплена",
    "наводнение": "затоплена",
    "flood": "затоплена",
    "чума": "чума",
    "эпидемия": "чума",
    "мор": "чума",
    "plague": "чума",
    "уничтожена": "уничтожена",
    "уничтожен": "уничтожена",
    "уничтожено": "уничтожена",
    "взорвана": "уничтожена",
    "взорван": "уничтожена",
    "destroyed": "уничтожена",
    "истощена": "истощена",
    "истощён": "истощена",
    "истощен": "истощена",
    "истощено": "истощена",
    "выработана": "истощена",
    "depleted": "истощена",
    "сброс": "цела",
    "сбросить": "цела",
    "reset": "цела",
    "убрать": "цела",
}


def normalize(word):
    """Слово состояния → каноническая метка (незнакомое — как есть)."""

    value = (word or "").strip().strip(".,;:!?").lower()
    if not value:
        return ""
    return ALIASES.get(value, value)


def _states(world):
    states = getattr(world, "states", None)
    if states is None:
        states = {}
        world.states = states
    return states


def state_of(world, name):
    """Запись состояния места (или None)."""

    return _states(world).get((name or "").strip()) or None


def record_effects(record):
    """Эффекты записи состояния: таблица + флаги поверх неё."""

    out = dict(NEUTRAL)
    if not record:
        return out
    out.update(STATES.get(normalize(record.get("tag")), {}))
    for flag in record.get("flags") or ():
        out.update(FLAGS.get(normalize(flag), {}))
    if record and not out.get("glyph"):
        out["glyph"] = "◈"  # незнакомое состояние всё равно видно на карте
    return out


def effects(world, name):
    """Эффекты состояния места."""

    return record_effects(state_of(world, name))


def is_passable(world, name):
    return bool(effects(world, name).get("passable", True))


def is_visible(world, name):
    return bool(effects(world, name).get("visible", True))


def has_market(world, name):
    return bool(effects(world, name).get("market", True))


def production_factor(world, name):
    """Сколько от обычной добычи осталось (‰)."""

    return int(effects(world, name).get("production", 1000))


def price_factor(world, name):
    """Множитель цен из-за состояния места (‰)."""

    return int(effects(world, name).get("price", 1000))


def glyph(world, name):
    return str(effects(world, name).get("glyph") or "")


def is_ruined(world, name):
    return bool(effects(world, name).get("ruined", False))


def set_state(world, name, tag, note="", flags=(), day=None):
    """Ставит состояние месту. ``цела`` — сброс. False, если имя пустое."""

    name = (name or "").strip()
    tag = normalize(tag)
    if not name or not tag:
        return False
    if tag == "цела":
        return clear_state(world, name)
    record = {"tag": tag}
    note = (note or "").strip()
    if note:
        record["note"] = note
    clean = [normalize(flag) for flag in flags or () if normalize(flag)]
    if clean:
        record["flags"] = clean
    if day is not None:
        record["since"] = int(day)
    _states(world)[name] = record
    return True


def clear_state(world, name):
    """Возвращает место в норму. True, если состояние было."""

    return _states(world).pop((name or "").strip(), None) is not None


def describe(world, name):
    """Строка для человека: «сгорела · бандиты · день 12»."""

    record = state_of(world, name)
    if not record:
        return ""
    parts = [str(record.get("tag") or "")]
    if record.get("note"):
        parts.append(str(record["note"]))
    if record.get("flags"):
        parts.append(", ".join(str(f) for f in record["flags"]))
    if record.get("since") is not None:
        parts.append(t("world.state_since", day=record["since"]))
    return " · ".join(part for part in parts if part)


def changed(world):
    """Все изменённые места: [(имя, запись)] по алфавиту."""

    items = list(_states(world).items())
    items.sort(key=lambda item: item[0].casefold())
    return items


# ── Маркер мастера ────────────────────────────────────────────────────────
_STATE_RE = re.compile(r"\[\[\s*(?:СОСТОЯНИЕ|STATE)\s*:\s*([^\]]+)\]\]", re.IGNORECASE)


def apply_state_markers(text, world, day=None):
    """Применяет ``[[СОСТОЯНИЕ: место | тег | причина | флаги]]``."""

    notes = []
    for match in _STATE_RE.finditer(text or ""):
        chunks = [chunk.strip() for chunk in match.group(1).split("|")]
        if not chunks or not chunks[0]:
            continue
        name = chunks[0].strip().strip("<>«»\"'").strip()
        tag = chunks[1] if len(chunks) > 1 else ""
        note = chunks[2] if len(chunks) > 2 else ""
        flags = (
            [flag.strip() for flag in chunks[3].split(",") if flag.strip()]
            if len(chunks) > 3
            else []
        )
        if not name or not tag:
            continue
        if not set_state(world, name, tag, note=note, flags=flags, day=day):
            continue
        if normalize(tag) == "цела":
            notes.append(t("world.state_reset", name=name))
        else:
            notes.append(t("world.state_set", name=name, state=describe(world, name)))
    return notes
