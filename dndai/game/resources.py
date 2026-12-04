#!/usr/bin/env python3
"""Ресурсы мира: месторождения, добыча, склады и торговля.

Мир не бесконечен.  У каждого сырьевого места есть **месторождение** —
запас в земле, который тратится добычей::

    "Рудник": {"руда": {"left": 420, "cap": 500, "regen": 0}}

Невозобновляемое (руда, уголь, соль, камень) кончается навсегда.
Возобновляемое (лес, рыба, скот, зерно) растёт обратно по сезонам; если
его выесть в ноль и продолжать добывать, оно гибнет окончательно —
``regen`` обнуляется и ресурс в этом месте больше не появится.

Раз в сутки идёт тик мира: добыча → переработка → переток по связям →
рост.  Склады хранятся лениво (``world["stocks"]``), производство —
``world["production"]``, месторождения — ``world["deposits"]``.

Модуль не знает про WorldState: работает с объектом, у которого есть
``deposits``/``stocks``/``production``/``connections``/``nodes``.
"""

import re
import zlib

from dndai.core.i18n import t
from dndai.game import places

# ── Календарь ─────────────────────────────────────────────────────────────
SEASONS = ("весна", "лето", "осень", "зима")
SEASON_DAYS = 90  # длительность сезона в игровых днях

#: Сезонный множитель по виду угодья (‰): весна, лето, осень, зима.
SEASON_FACTORS = {
    "field": (800, 1000, 1400, 200),
    "forest": (1200, 1000, 800, 300),
    "fish": (1300, 1000, 900, 600),
    "herd": (1100, 1000, 900, 500),
    "mine": (1000, 1000, 1000, 1000),
    "workshop": (1000, 1000, 1000, 1000),
    "service": (1000, 1000, 1000, 1000),
    "trade": (1000, 1000, 1000, 1000),
}


def season_index(day):
    """Номер сезона (0..3) для игрового дня."""

    return ((max(1, int(day)) - 1) // SEASON_DAYS) % len(SEASONS)


def season_of(day):
    """Название сезона для игрового дня."""

    return SEASONS[season_index(day)]


def season_factor(kind, day):
    """Множитель угодья в этот день (‰)."""

    return SEASON_FACTORS.get(kind, (1000, 1000, 1000, 1000))[season_index(day)]


# ── Реестр ресурсов: категория, базовая цена, скорость роста ───────────────
RESOURCES = {
    "зерно": {"cat": "food", "base": 2, "grow": "field", "regen": 8},
    "мука": {"cat": "food", "base": 4},
    "мясо": {"cat": "food", "base": 4},
    "рыба": {"cat": "food", "base": 3, "grow": "fish", "regen": 6},
    "соль": {"cat": "food", "base": 10},
    "скот": {"cat": "food", "base": 15, "grow": "herd", "regen": 2},
    "вино": {"cat": "drink", "base": 12},
    "древесина": {"cat": "wood", "base": 3, "grow": "forest", "regen": 5},
    "камень": {"cat": "stone", "base": 4},
    "руда": {"cat": "ore", "base": 6},
    "уголь": {"cat": "ore", "base": 5},
    "кожа": {"cat": "cloth", "base": 6},
    "ткань": {"cat": "cloth", "base": 8},
    "железо": {"cat": "metal", "base": 18},
    "сталь": {"cat": "metal", "base": 40},
    "зелье": {"cat": "potion", "base": 25},
    "оружие": {"cat": "weapon", "base": 50},
    "инструмент": {"cat": "gear", "base": 20},
}

#: Категории экономики → категории ресурсов, из которых они выходят.
CATEGORY_RESOURCES = {
    "weapon": ("metal", "wood"),
    "armor": ("metal", "cloth"),
    "gear": ("wood", "cloth", "metal"),
    "potion": ("food",),
    "misc": ("food", "cloth", "drink"),
}

# ── Виды производств: сырьё, переработка, услуги, торговля ────────────────
PRODUCTION_TYPES = {
    "поле": {"kind": "field", "raw": True, "out": {"зерно": 6}},
    "пастбище": {"kind": "herd", "raw": True, "out": {"скот": 2, "кожа": 3}},
    "лес": {"kind": "forest", "raw": True, "out": {"древесина": 5}},
    "шахта": {"kind": "mine", "raw": True, "out": {"руда": 5, "уголь": 4}},
    "каменоломня": {"kind": "mine", "raw": True, "out": {"камень": 4}},
    "порт": {"kind": "fish", "raw": True, "out": {"рыба": 5}},
    "мельница": {"kind": "workshop", "out": {"мука": 4}, "in": {"зерно": 5}},
    "кузница": {
        "kind": "workshop",
        "out": {"железо": 2, "оружие": 1},
        "in": {"руда": 4, "уголь": 2},
    },
    "ткацкая": {"kind": "workshop", "out": {"ткань": 3}, "in": {"кожа": 4}},
    "винодельня": {"kind": "workshop", "out": {"вино": 3}, "in": {"зерно": 2}},
    "таверна": {"kind": "service", "out": {}, "in": {"зерно": 1, "мясо": 1}},
    "храм": {"kind": "service", "out": {}, "in": {"соль": 1}},
    "рынок": {"kind": "trade", "out": {}, "in": {}},
}

#: Вид производства → ключ локализации названия.
PRODUCTION_LABELS = {
    "поле": "world.res_prod_field",
    "пастбище": "world.res_prod_herd",
    "лес": "world.res_prod_forest",
    "шахта": "world.res_prod_mine",
    "каменоломня": "world.res_prod_quarry",
    "порт": "world.res_prod_port",
    "мельница": "world.res_prod_mill",
    "кузница": "world.res_prod_forge",
    "ткацкая": "world.res_prod_weaver",
    "винодельня": "world.res_prod_winery",
    "таверна": "world.res_prod_tavern",
    "храм": "world.res_prod_temple",
    "рынок": "world.res_prod_market",
}

#: Вид производства → ключ локализации типа (сырьё/переработка/услуги).
KIND_LABELS = {
    "field": "world.res_kind_raw",
    "herd": "world.res_kind_raw",
    "forest": "world.res_kind_raw",
    "mine": "world.res_kind_raw",
    "fish": "world.res_kind_raw",
    "workshop": "world.res_kind_workshop",
    "service": "world.res_kind_service",
    "trade": "world.res_kind_trade",
}

#: Подсказки по имени: частное раньше общего, длинные раньше коротких.
_NAME_HINTS = (
    ("каменолом", "каменоломня"),
    ("лесопил", "лес"),
    ("винодел", "винодельня"),
    ("виноград", "винодельня"),
    ("кузн", "кузница"),
    ("forge", "кузница"),
    ("smith", "кузница"),
    ("мельниц", "мельница"),
    ("mill", "мельница"),
    ("рудник", "шахта"),
    ("шахт", "шахта"),
    ("прииск", "шахта"),
    ("mine", "шахта"),
    ("делянк", "лес"),
    ("лес", "лес"),
    ("forest", "лес"),
    ("пастбищ", "пастбище"),
    ("луг", "пастбище"),
    ("скот", "пастбище"),
    ("ферм", "поле"),
    ("пашн", "поле"),
    ("нив", "поле"),
    ("пол", "поле"),
    ("field", "поле"),
    ("farm", "поле"),
    ("порт", "порт"),
    ("гаван", "порт"),
    ("пристан", "порт"),
    ("port", "порт"),
    ("ткацк", "ткацкая"),
    ("weaver", "ткацкая"),
    ("таверн", "таверна"),
    ("трактир", "таверна"),
    ("кабак", "таверна"),
    ("tavern", "таверна"),
    ("собор", "храм"),
    ("церков", "храм"),
    ("храм", "храм"),
    ("temple", "храм"),
    ("базар", "рынок"),
    ("рынок", "рынок"),
    ("торгов", "рынок"),
    ("market", "рынок"),
)

DEPOSIT_MIN = 120  # запас месторождения: 120…499 единиц
DEPOSIT_SPAN = 380
TRADE_GAP = 2  # переток начинается с разницы в 2 единицы
TRADE_FLOW = 3  # максимум единиц за один шаг по одной связи
COLLAPSE_DAYS = 3  # сколько дней выеденное в ноль возобновляемое гибнет

SCARCITY_BUCKETS = ((3000, 800), (1500, 900), (800, 1000), (300, 1150))
SCARCITY_LOW = 1300
SCARCITY_GONE = 1600


# ── Доступ к хранилищам ───────────────────────────────────────────────────
def _bag(world, attr):
    value = getattr(world, attr, None)
    if value is None:
        value = {}
        setattr(world, attr, value)
    return value


def _deposits(world):
    return _bag(world, "deposits")


def _stocks(world):
    return _bag(world, "stocks")


def _production(world):
    return _bag(world, "production")


# ── Производство ──────────────────────────────────────────────────────────
def production_type(world, loc):
    """Вид производства места: явный, иначе угаданный по имени (или None)."""

    explicit = _production(world).get(loc)
    if explicit is not None:
        return explicit or None
    low = (loc or "").lower()
    for word, kind in _NAME_HINTS:
        if word in low:
            return kind
    return None


def set_production(world, loc, kind):
    """Задаёт вид производства. ``нет`` — убрать."""

    loc = (loc or "").strip()
    kind = (kind or "").strip().lower()
    if not loc or not kind:
        return False
    if kind in ("нет", "нету", "убрать", "none", "off"):
        _production(world).pop(loc, None)
        return True
    if kind not in PRODUCTION_TYPES:
        return False
    _production(world)[loc] = kind
    return True


def production_label(kind):
    key = PRODUCTION_LABELS.get(kind or "")
    return t(key) if key else (kind or t("world.res_prod_none"))


def kind_label(kind):
    spec = PRODUCTION_TYPES.get(kind or "", {})
    key = KIND_LABELS.get(spec.get("kind", ""))
    return t(key) if key else ""


def producing(world):
    """Места, у которых есть производство (своё или угаданное по имени)."""

    names = set(_production(world))
    for name in world.nodes or {}:
        if production_type(world, name):
            names.add(name)
    for name in getattr(world, "visited", None) or []:
        if production_type(world, name):
            names.add(name)
    return sorted(name for name in names if production_type(world, name))


def outputs(world, loc):
    spec = PRODUCTION_TYPES.get(production_type(world, loc) or "", {})
    return dict(spec.get("out") or {})


def inputs(world, loc):
    spec = PRODUCTION_TYPES.get(production_type(world, loc) or "", {})
    return dict(spec.get("in") or {})


# ── Склады ────────────────────────────────────────────────────────────────
def stock(world, loc, resource):
    return int((_stocks(world).get(loc) or {}).get(resource, 0))


def add_stock(world, loc, resource, delta):
    """Меняет склад; отрицательный остаток срезается нулём."""

    store = _stocks(world).setdefault(loc, {})
    value = max(0, int(store.get(resource, 0)) + int(delta))
    if value:
        store[resource] = value
    else:
        store.pop(resource, None)
    if not store:
        _stocks(world).pop(loc, None)
    return value


def _demand(world, loc, resource):
    return int(inputs(world, loc).get(resource, 0))


# ── Месторождения ─────────────────────────────────────────────────────────
def deposit(world, loc, resource):
    """Запись месторождения; создаётся при первом обращении."""

    by_place = _deposits(world).setdefault(loc, {})
    record = by_place.get(resource)
    if record is None:
        seed = zlib.crc32(f"{loc}:{resource}".encode()) & 0xFFFFFFFF
        cap = DEPOSIT_MIN + seed % DEPOSIT_SPAN
        record = {
            "left": cap,
            "cap": cap,
            "regen": int(RESOURCES.get(resource, {}).get("regen", 0)),
        }
        by_place[resource] = record
    return record


def deposit_of(world, loc, resource):
    """Месторождение без создания записи (или None)."""

    return ((_deposits(world).get(loc) or {}).get(resource)) or None


def alive(world, resource):
    """Есть ли ресурс в мире: в земле или на складах."""

    seen = False
    for record in _deposits(world).values():
        dep = record.get(resource)
        if dep is None:
            continue
        seen = True
        if not dep.get("dead") and int(dep.get("left", 0)) > 0:
            return True
    if not seen:
        return True  # ещё не добывали — считаем, что ресурс есть
    return any(int((store or {}).get(resource, 0)) > 0 for store in _stocks(world).values())


def gone(world, category):
    """Все ресурсы категории кончились в мире."""

    names = [name for name, spec in RESOURCES.items() if spec["cat"] == category]
    return bool(names) and not any(alive(world, name) for name in names)


# ── Тик мира ──────────────────────────────────────────────────────────────
def tick(world, days=1, day=1):
    """Прогоняет мир на ``days`` суток. Возвращает заметки для игрока."""

    events = []
    days = max(0, int(days))
    for offset in range(days):
        current = int(day) - days + 1 + offset
        _tick_day(world, current, events)
    return apply_events(world, events, int(day))


def advance_time(world, timew, hours):
    """Двигает календарь и, если сменились сутки, живёт мир."""

    before = int(getattr(timew, "day", 1))
    timew.advance(int(hours))
    passed = int(getattr(timew, "day", before)) - before
    if passed <= 0:
        return []
    return tick(world, passed, int(timew.day))


def _tick_day(world, day, events):
    for loc in producing(world):
        _produce(world, loc, day, events)
    _trade(world)
    _regrow(world, day)


def _produce(world, loc, day, events):
    kind = production_type(world, loc)
    spec = PRODUCTION_TYPES.get(kind or "")
    if not spec:
        return
    factor = places.production_factor(world, loc) * season_factor(spec["kind"], day) // 1000
    if factor <= 0:
        return
    ratio = 1000
    needs = spec.get("in") or {}
    for resource, amount in needs.items():
        if amount <= 0:
            continue
        have = stock(world, loc, resource)
        ratio = min(ratio, min(1000, have * 1000 // amount))
    if ratio <= 0:
        return  # нечем работать — место просто простаивает
    scale = ratio * factor // 1000
    if scale <= 0:
        return
    for resource, amount in needs.items():
        add_stock(world, loc, resource, -(amount * scale // 1000))
    for resource, amount in (spec.get("out") or {}).items():
        want = amount * scale // 1000
        if want <= 0:
            continue
        if spec.get("raw"):
            _extract(world, loc, resource, want, day, events)
        else:
            add_stock(world, loc, resource, want)


def _extract(world, loc, resource, want, day, events):
    dep = deposit(world, loc, resource)
    if dep.get("dead"):
        return 0
    dep["last"] = int(day)
    take = min(int(want), int(dep.get("left", 0)))
    if take > 0:
        dep["left"] = int(dep.get("left", 0)) - take
        dep["starved"] = 0
        add_stock(world, loc, resource, take)
    if int(dep.get("left", 0)) <= 0:
        _deplete(world, loc, resource, dep, events)
    return take


def _deplete(world, loc, resource, dep, events):
    if dep.get("dead"):
        return
    if int(dep.get("regen", 0)) > 0:
        dep["starved"] = int(dep.get("starved", 0)) + 1
        if dep["starved"] >= COLLAPSE_DAYS:
            dep["dead"] = True
            dep["regen"] = 0
            events.append(("collapse", loc, resource))
            _mark_exhausted(world, loc, events)
    else:
        dep["dead"] = True
        events.append(("exhausted", loc, resource))
        _mark_exhausted(world, loc, events)


def _mark_exhausted(world, loc, events):
    """Ставит месту «истощена», когда все его выходы кончились."""

    kind = production_type(world, loc)
    spec = PRODUCTION_TYPES.get(kind or "")
    names = list(spec.get("out") or {}) if spec.get("raw") else []
    if not names:
        return
    for resource in names:
        dep = deposit(world, loc, resource)
        if not dep.get("dead") and int(dep.get("left", 0)) > 0:
            return
    if any(event[0] == "state" and event[1] == loc for event in events):
        return
    places.set_state(world, loc, "истощена", note=names[0])
    events.append(("state", loc, names[0]))


def _regrow(world, day):
    for _loc, records in _deposits(world).items():
        for resource, dep in records.items():
            if dep.get("dead") or int(dep.get("regen", 0)) <= 0:
                continue
            if int(dep.get("left", 0)) <= 0 and int(dep.get("starved", 0)) > 0:
                # Выедают в ноль: пока добыча идёт, роста нет. Остановили
                # добычу — угодье оживает и снова может восстанавливаться.
                if int(day) > int(dep.get("last", 0)):
                    dep["starved"] = 0
                else:
                    continue
            grow = str(RESOURCES.get(resource, {}).get("grow", ""))
            gain = int(dep["regen"]) * season_factor(grow, day) // 1000
            if gain <= 0:
                continue
            dep["left"] = min(int(dep.get("cap", 0)), int(dep.get("left", 0)) + gain)
            dep["starved"] = 0


def _trade_edges(world):
    """Связи для перетока: дороги карты плюс родство (ребёнок ↔ родитель)."""

    pairs = set()
    for a, neighbors in (world.connections or {}).items():
        for b in neighbors or []:
            if a and b and a != b:
                pairs.add(tuple(sorted((a, b))))
    for name, node in (world.nodes or {}).items():
        parent = (node or {}).get("parent")
        if parent and name != parent:
            pairs.add(tuple(sorted((name, parent))))
    return sorted(pairs)


def _trade(world):
    stores = _stocks(world)
    for first, second in _trade_edges(world):
        if not places.is_passable(world, first) or not places.is_passable(world, second):
            continue  # осада и руины рвут торговый путь
        names = set(stores.get(first, {})) | set(stores.get(second, {}))
        for resource in sorted(names):
            left, right = stock(world, first, resource), stock(world, second, resource)
            if left - right >= TRADE_GAP:
                move = min(TRADE_FLOW, (left - right) // 2)
                add_stock(world, first, resource, -move)
                add_stock(world, second, resource, move)
            elif right - left >= TRADE_GAP:
                move = min(TRADE_FLOW, (right - left) // 2)
                add_stock(world, second, resource, -move)
                add_stock(world, first, resource, move)


def apply_events(world, events, day):
    """Превращает события тика в факты мира и заметки игроку."""

    notes = []
    for kind, loc, resource in events:
        if kind == "exhausted":
            _fact(world, t("world.res_fact_exhausted", loc=loc, res=resource))
            notes.append(t("world.res_note_exhausted", loc=loc, res=resource))
        elif kind == "collapse":
            _fact(world, t("world.res_fact_collapse", loc=loc, res=resource))
            notes.append(t("world.res_note_collapse", loc=loc, res=resource))
        elif kind == "state":
            _fact(world, t("world.res_fact_state", loc=loc))
    return notes


def _fact(world, text):
    add = getattr(world, "add_fact", None)
    if callable(add):
        add(text)


# ── Цены ──────────────────────────────────────────────────────────────────
def scarcity_factor(world, loc, category):
    """Локальный множитель дефицита для категории товара (‰)."""

    categories = CATEGORY_RESOURCES.get(category or "")
    if not categories:
        return 1000
    names = [name for name, spec in RESOURCES.items() if spec["cat"] in categories]
    if not names:
        return 1000
    if not _deposits(world) and not _stocks(world):
        # Слой ресурсов ещё не жил: старые сессии и новая игра дают
        # нейтральные цены, как до появления месторождений.
        return 1000
    if not any(alive(world, name) for name in names):
        return SCARCITY_GONE
    demand = sum(_demand(world, loc, name) for name in names)
    if demand <= 0:
        return 1000  # место не работает с этой категорией — сигнала нет
    have = sum(stock(world, loc, name) for name in names)
    ratio = have * 1000 // demand
    for edge, factor in SCARCITY_BUCKETS:
        if ratio >= edge:
            return factor
    return SCARCITY_LOW


# ── Показ ─────────────────────────────────────────────────────────────────
def stock_rows(world, loc):
    """Склад места: [(ресурс, количество)] по алфавиту."""

    store = _stocks(world).get(loc) or {}
    return [(name, int(store[name])) for name in sorted(store) if int(store[name]) > 0]


def deposit_rows(world, loc):
    """Месторождения места: [(ресурс, left, cap, regen, dead)]."""

    record = _deposits(world).get(loc) or {}
    rows = []
    for name in sorted(record):
        dep = record[name]
        rows.append(
            (
                name,
                int(dep.get("left", 0)),
                int(dep.get("cap", 0)),
                int(dep.get("regen", 0)),
                bool(dep.get("dead")),
            )
        )
    return rows


def rates(world, loc):
    """Дневная добыча места по реестру: [(ресурс, сколько)]."""

    kind = production_type(world, loc)
    spec = PRODUCTION_TYPES.get(kind or "")
    if not spec:
        return []
    return [(name, amount) for name, amount in (spec.get("out") or {}).items()]


# ── Маркеры мастера ───────────────────────────────────────────────────────
_PRODUCTION_RE = re.compile(r"\[\[\s*(?:ПРОИЗВОДСТВО|PRODUCTION)\s*:\s*([^\]]+)\]\]", re.IGNORECASE)
_STOCK_RE = re.compile(r"\[\[\s*(?:ЗАПАС|STOCK)\s*:\s*([^\]]+)\]\]", re.IGNORECASE)
_STOCK_PAIR_RE = re.compile(r"([^\s,|]+)\s*([+-]?\d+)")

_OFF_WORDS = ("нет", "нету", "убрать", "none", "off")


def apply_production_markers(text, world):
    """Применяет ``[[ПРОИЗВОДСТВО: место | вид]]`` из ответа мастера."""

    notes = []
    for match in _PRODUCTION_RE.finditer(text or ""):
        loc, _, kind = match.group(1).partition("|")
        loc = loc.strip().strip("<>«»\"'").strip()
        kind = kind.strip().lower()
        if not loc or not kind or not set_production(world, loc, kind):
            continue
        if kind in _OFF_WORDS:
            notes.append(t("world.marker_production_none", loc=loc))
        else:
            notes.append(t("world.res_type_set", loc=loc, kind=production_label(kind)))
    return notes


def apply_stock_markers(text, world):
    """Применяет ``[[ЗАПАС: место | ресурс ±N]]`` из ответа мастера."""

    notes = []
    for match in _STOCK_RE.finditer(text or ""):
        loc, _, body = match.group(1).partition("|")
        loc = loc.strip().strip("<>«»\"'").strip()
        if not loc:
            continue
        for resource, raw_delta in _STOCK_PAIR_RE.findall(body):
            try:
                delta = int(raw_delta)
            except ValueError:
                continue
            if delta == 0:
                continue
            value = add_stock(world, loc, resource.strip().lower(), delta)
            sign = f"+{delta}" if delta > 0 else str(delta)
            notes.append(
                t("world.res_stock_changed", loc=loc, res=resource.strip().lower(), delta=sign)
            )
            if value == 0 and delta < 0:
                notes.append(t("world.res_stock_empty", loc=loc, res=resource.strip().lower()))
    return notes
