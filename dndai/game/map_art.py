#!/usr/bin/env python3
"""Образы уровней карты: у каждой ступени своя картинка.

Мир игры — дерево точек от комнаты до галактики.  Одна и та же рамка
с подписями на всех уровнях читается как таблица, а не как карта, и
ступень приходится угадывать по заголовку.  Здесь у каждой ступени
свой образ:

* ``строение`` — план этажа: комнаты в стенах, двери в общих стенах;
* ``квартал`` — улицы: кварталы-блоки между дорогами;
* ``город`` — силуэт: дома разной высоты на одной земле;
* ``страна`` — контур: граница и области внутри неё;
* ``планета`` — полушарие: выпуклый диск с сеткой координат;
* ``система`` — орбиты: светило в центре, точки на эллипсах;
* ``галактика`` — спираль: рукава из звёздной пыли.

Раскладка выводится из графа: точки обходятся от текущей по связям,
поэтому соседи стоят рядом, а не в порядке словаря.  Случайности нет:
высота дома и угол на орбите считаются из имени точки, так что одна
и та же карта печатается одинаково в любой сессии.

Рисует модуль только полотно уровня.  Заголовок, путь, счётчики и
подсказки печатает :func:`dndai.game.world.show_map`.
"""

import math
import zlib

from dndai.core.colors import CYAN, GREEN, RED, YELLOW
from dndai.game import places
from dndai.game.map_render import MAP_WIDTH, Canvas, clip

#: Ширина полотна уровня: с отступом в два пробела — не больше 80 колонок.
ART_WIDTH = MAP_WIDTH

#: Предел длины имени внутри фигуры.
NAME_LIMIT = 26

#: Образ ступени: ключ — каноническая метка уровня.
LEVEL_ART = {
    "строение": "plan",
    "квартал": "streets",
    "город": "skyline",
    "страна": "contour",
    "планета": "hemisphere",
    "система": "orbits",
    "галактика": "spiral",
}


def art_lines(
    scale,
    points,
    edges,
    current=None,
    focus=None,
    visited=None,
    children=None,
    width=ART_WIDTH,
    states=None,
):
    """Рисует уровень карты в его образе.

    Args:
        scale: Каноническая метка уровня (``строение`` … ``галактика``).
        points: Имена точек уровня.
        edges: Пары имён, между которыми есть проход.
        current: Где стоит игрок (маркер ``►``).
        focus: Ветка игрока на этом уровне (маркер ``◈``).
        visited: Посещённые точки (маркер ``●``).
        children: Сколько локаций внутри точки, для подписи ``↓N``.
        width: Ширина полотна в символах.
        states: Записи состояний точек (``world.states``).

    Returns:
        Пары ``(строки, несвязанные)``: строки картинки с ANSI-цветами
        и связи, которые не поместились в фигуру и печатаются списком.
    """
    kind = LEVEL_ART.get(scale)
    if not kind or not points:
        return [], []
    data = _Data(points, edges, current, focus, visited, children, max(24, width), states)
    painter = {
        "plan": _plan,
        "streets": _streets,
        "skyline": _skyline,
        "contour": _contour,
        "hemisphere": _hemisphere,
        "orbits": _orbits,
        "spiral": _spiral,
    }[kind]
    canvas, undrawn = painter(data)
    lines = canvas.render()
    while lines and not lines[0].strip():
        lines.pop(0)
    while lines and not lines[-1].strip():
        lines.pop()
    return lines, undrawn


class _Data:
    """Точки уровня и всё, что нужно для маркеров и подписей."""

    def __init__(self, points, edges, current, focus, visited, children, width, states=None):
        # Порядок точек: от игрока по связям, дальше по алфавиту.
        self.points = _graph_order(points, edges, current or focus)
        self.edges = _clean_edges(edges, self.points)
        self.current = current
        self.focus = focus
        self.visited = set(visited or ())
        self.children = children or {}
        self.width = width
        self.states = states or {}

    def _state(self, name):
        return places.record_effects(self.states.get(name))

    def marker(self, name):
        """Маркер и цвет точки: ► вы здесь, ◈ ветка, ●/○ остальные.

        Место с состоянием краснеет: беда видна даже на мелком уровне.
        """
        mark, color = _marker(name, self.current, self.focus, self.visited)
        if self.states.get(name):
            return mark, RED
        return mark, color

    def label(self, name, limit=NAME_LIMIT):
        """Подпись точки: маркер, имя, знак состояния и число локаций внутри."""
        mark, _color = self.marker(name)
        suffix = f" ↓{self.children[name]}" if self.children.get(name) else ""
        badge = ""
        if self.states.get(name):
            glyph = str(self._state(name).get("glyph") or "")
            badge = f" {glyph}" if glyph else ""
        room = max(2, limit - len(suffix) - len(badge))
        text = f"{mark} {name}"
        return clip(text, room) + badge + suffix


def _marker(name, current, focus, visited):
    if name == current:
        return "►", GREEN
    if name == focus:
        return "◈", GREEN
    if name in visited:
        return "●", CYAN
    return "○", YELLOW


def _graph_order(points, edges, anchor):
    """Порядок точек: обход графа в глубину от anchor, остальные — по алфавиту.

    Глубина, а не ширина: путь из связанных точек ложится подряд, и двери
    или мосты достаются соседним фигурам, а не через весь чертёж.
    """
    unique = []
    for name in points:
        if name and name not in unique:
            unique.append(name)
    if not unique:
        return []
    graph = {name: [] for name in unique}
    for a, b in edges or ():
        if a in graph and b in graph and a != b:
            graph[a].append(b)
            graph[b].append(a)
    for name in graph:
        graph[name].sort(key=str.casefold)
    start = anchor if anchor in graph else unique[0]
    order, seen = [], set()
    stack = [start]
    while stack:
        name = stack.pop()
        if name in seen:
            continue
        seen.add(name)
        order.append(name)
        # Обратный порядок: ближайший по алфавиту сосед всплывёт первым.
        for other in reversed(graph[name]):
            if other not in seen:
                stack.append(other)
    for name in sorted(unique, key=str.casefold):
        if name not in seen:
            stack = [name]
            while stack:
                node = stack.pop()
                if node in seen:
                    continue
                seen.add(node)
                order.append(node)
                for other in reversed(graph[node]):
                    if other not in seen:
                        stack.append(other)
    return order


def _clean_edges(edges, points):
    """Только связи между точками уровня, без повторов и петель."""
    known = set(points)
    out, seen = [], set()
    for a, b in edges or ():
        if a == b or a not in known or b not in known:
            continue
        key = tuple(sorted((a, b)))
        if key in seen:
            continue
        seen.add(key)
        out.append((a, b))
    return out


def _seed(text):
    """Устойчивое число из имени: высота дома, угол на орбите."""
    return zlib.crc32(str(text).encode("utf-8")) & 0xFFFFFFFF


def _linked(data):
    """Множество связей для быстрой проверки."""
    return {tuple(sorted((a, b))) for a, b in data.edges}


def _empty(width, height):
    return Canvas(max(8, width), max(3, height))


def _pack_rooms(data, minimum=14, maximum=30):
    """Раскладывает комнаты по рядам: соседние комнаты делят стену."""
    avail = data.width - 4
    entries = []
    for name in data.points:
        label = data.label(name)
        room = max(minimum, min(maximum, len(label) + 4))
        entries.append([name, label, room])
    rows = []
    if entries:
        # Первая комната — общий зал: своя строка во всю ширину здания.
        # Тогда двери из неё ведут вниз, к соседним комнатам, а не теряются.
        rows.append([entries[0]])
        entries = entries[1:]
    row, used = [], 0
    for entry in entries:
        need = entry[2] if not row else entry[2] - 1
        if row and used + need > avail:
            rows.append(row)
            row, used = [entry], entry[2]
            continue
        row.append(entry)
        used += need
    if row:
        rows.append(row)
    # Ряд занимает всю доступную ширину: комнаты делят её поровну.
    for row in rows:
        span = sum(entry[2] for entry in row) - (len(row) - 1)
        extra = avail - span
        if extra <= 0:
            continue
        share, rest = divmod(extra, len(row))
        for index, entry in enumerate(row):
            entry[2] += share + (rest if index == len(row) - 1 else 0)
    return rows


def _plan(data):
    """План этажа: комнаты в общих стенах, двери — разрывы в стенах."""
    rows = _pack_rooms(data)
    height = 4 * len(rows) + 2
    canvas = _empty(data.width, height)
    _outer_wall(canvas, data.width, height)

    positions = {}
    row_index = {}
    for index, row in enumerate(rows):
        span = sum(entry[2] for entry in row) - (len(row) - 1)
        x = 2 + max(0, (data.width - 4 - span) // 2)
        y = 1 + 4 * index
        edges_x = [x]
        for entry in row:
            edges_x.append(edges_x[-1] + entry[2] - 1)
        for entry_index, entry in enumerate(row):
            positions[entry[0]] = (
                edges_x[entry_index],
                y,
                entry[2],
            )
            row_index[entry[0]] = index
        _plan_row(canvas, row, edges_x, y, data)

    undrawn = []
    links = _linked(data)
    for a, b in sorted(links):
        if a not in positions or b not in positions:
            continue
        ax, ay, aw = positions[a]
        bx, by, bw = positions[b]
        if row_index[a] == row_index[b]:
            left, right = (a, b) if ax < bx else (b, a)
            lx, _ly, lw = positions[left]
            if lx + lw - 1 == positions[right][0]:
                x = lx + lw - 1
                canvas.put(x, ay + 1, " ", CYAN)
            else:
                undrawn.append((a, b))
        elif abs(row_index[a] - row_index[b]) == 1:
            top, bottom = (a, b) if ay < by else (b, a)
            tx, ty, tw = positions[top]
            bx2, by2, bw2 = positions[bottom]
            lo, hi = max(tx, bx2), min(tx + tw - 1, bx2 + bw2 - 1)
            door_x = _door_column(canvas, lo, hi, ty + 2, by2)
            if door_x is None:
                undrawn.append((a, b))
            else:
                canvas.put(door_x, ty + 2, " ", CYAN)
                canvas.put(door_x, ty + 3, "│", CYAN)
                canvas.put(door_x, by2, " ", CYAN)
        else:
            undrawn.append((a, b))
    _hatch_ruins(canvas, data, positions)
    return canvas, undrawn


def _hatch_ruins(canvas, data, positions):
    """У разрушенных комнат проваливается крыша: верхняя стена — щебень."""

    for name, (x, top, room_w) in positions.items():
        if not data.states.get(name):
            continue
        if not places.record_effects(data.states[name]).get("ruined"):
            continue
        for col in range(x + 1, x + room_w - 1):
            cell = canvas.cells[top][col]
            if cell is not None and cell[0] in "─┬┌┐":
                canvas.put(col, top, "░", CYAN)


def _door_column(canvas, lo, hi, lower_wall, upper_wall):
    """Свободная от перегородок колонка двери между двумя рядами."""
    middle = (lo + hi) // 2
    for offset in range(hi - lo + 1):
        for x in (middle - offset, middle + offset):
            if lo <= x <= hi:
                below = _char(canvas, x, lower_wall)
                above = _char(canvas, x, upper_wall)
                if below == "─" and above == "─":
                    return x
    for x in range(lo, hi + 1):
        if _char(canvas, x, lower_wall) == "─":
            return x
    return None


def _char(canvas, x, y):
    cell = canvas.cells[y][x] if 0 <= y < canvas.height and 0 <= x < canvas.width else None
    return cell[0] if cell else " "


def _plan_row(canvas, row, edges_x, y, data):
    """Стены и подписи одного ряда комнат."""
    last = len(row) - 1
    for index, entry in enumerate(row):
        start, end = edges_x[index], edges_x[index + 1]
        canvas.put(start, y, "┌" if index == 0 else "┬", CYAN)
        for x in range(start + 1, end):
            canvas.put(x, y, "─", CYAN)
        canvas.put(end, y, "┐" if index == last else "┬", CYAN)
        canvas.put(start, y + 1, "│", CYAN)
        canvas.put(end, y + 1, "│", CYAN)
        canvas.put(start, y + 2, "└" if index == 0 else "┴", CYAN)
        for x in range(start + 1, end):
            canvas.put(x, y + 2, "─", CYAN)
        canvas.put(end, y + 2, "┘" if index == last else "┴", CYAN)

        name = entry[0]
        text = clip(entry[1], entry[2] - 2)
        interior = entry[2] - 2
        pad = max(0, (interior - len(text)) // 2)
        _color = data.marker(name)[1]
        canvas.text(start + 1 + pad, y + 1, text, _color)


def _outer_wall(canvas, width, height):
    """Двойная внешняя стена здания."""
    canvas.text(0, 0, "╔" + "═" * (width - 2) + "╗", CYAN)
    for y in range(1, height - 1):
        canvas.put(0, y, "║", CYAN)
        canvas.put(width - 1, y, "║", CYAN)
    canvas.text(0, height - 1, "╚" + "═" * (width - 2) + "╝", CYAN)


def _streets(data):
    """Улицы квартала: блоки между дорогами, перекрёстки и проходы."""
    count = len(data.points)
    cols = 1 if count == 1 else 2 if count <= 4 else 3
    rows = (count + cols - 1) // cols
    rows = max(1, rows)
    avail = data.width - 4
    gap = 3
    block_w = max(12, (avail - gap * (cols - 1)) // cols)
    grid_w = cols * block_w + gap * (cols - 1)
    x0 = 2 + max(0, (avail - grid_w) // 2)
    block_h = 3
    row_step = block_h + 1
    top = 1
    height = top + rows * row_step + 1
    canvas = _empty(data.width, height)

    # Дороги идут через всё полотно: карта продолжается за краем.
    for row in range(rows - 1):
        y = top + block_h + row * row_step
        for x in range(data.width):
            canvas.put(x, y, "═", CYAN)
    road_x = []
    for col in range(cols - 1):
        x = x0 + (col + 1) * block_w + col * gap + 1
        road_x.append(x)
        for y in range(0, height):
            canvas.put(x, y, "║", CYAN)
    for x in road_x:
        for row in range(rows - 1):
            y = top + block_h + row * row_step
            canvas.put(x, y, "╬", CYAN)
        # Вертикальная улица уходит за верх и низ полотна.
        canvas.put(x, 0, "║", CYAN)
        canvas.put(x, height - 1, "║", CYAN)

    positions = {}
    for index, name in enumerate(data.points):
        row, col = divmod(index, cols)
        if row >= rows:
            break
        x = x0 + col * (block_w + gap)
        y = top + row * row_step
        _street_block(canvas, x, y, block_w, block_h, name, data)
        positions[name] = (x, y, block_w, row, col)

    undrawn = []
    for a, b in sorted(_linked(data)):
        if a not in positions or b not in positions:
            continue
        ax, ay, aw, arow, acol = positions[a]
        bx, by, bw, brow, bcol = positions[b]
        if arow == brow and abs(acol - bcol) == 1:
            left_col = min(acol, bcol)
            x = x0 + (left_col + 1) * block_w + left_col * gap + 1
            canvas.put(x, ay + 1, "╪", CYAN)
        elif acol == bcol and abs(arow - brow) == 1:
            top_row = min(arow, brow)
            y = top + block_h + top_row * row_step
            x = ax + block_w // 2
            canvas.put(x, y, "╪", CYAN)
        else:
            undrawn.append((a, b))
    return canvas, undrawn


def _street_block(canvas, x, y, width, height, name, data):
    """Один квартал: тяжёлая рамка и подпись внутри."""
    canvas.text(x, y, "┏" + "━" * (width - 2) + "┓", CYAN)
    canvas.put(x, y + 1, "┃", CYAN)
    canvas.put(x + width - 1, y + 1, "┃", CYAN)
    canvas.text(x, y + 2, "┗" + "━" * (width - 2) + "┛", CYAN)
    text = clip(data.label(name, max(4, width - 2)), width - 2)
    pad = max(0, (width - 2 - len(text)) // 2)
    canvas.text(x + 1 + pad, y + 1, text, data.marker(name)[1])


def _skyline(data):
    """Силуэт города: дома разной высоты на одной земле, мосты между ними."""
    entries = []
    for name in data.points:
        label = data.label(name, 22)
        width = max(10, min(22, len(label) + 4))
        entries.append([name, label, width, 5 + _seed(name) % 3])
    rows = []
    row, used = [], 0
    for entry in entries:
        need = entry[2] if not row else entry[2] + 3
        if row and used + need > data.width:
            rows.append(row)
            row, used = [entry], entry[2]
            continue
        row.append(entry)
        used += need
    if row:
        rows.append(row)

    heights = [max(entry[3] for entry in row) for row in rows]
    height = sum(heights) + len(rows) + 2
    canvas = _empty(data.width, height)

    positions = {}
    y = 1
    for row_index, row in enumerate(rows):
        total = sum(entry[2] for entry in row) + 3 * (len(row) - 1)
        x = max(0, (data.width - total) // 2)
        base = y + heights[row_index] - 1
        for entry in row:
            name, label, tower_w, tower_h = entry
            top = base - tower_h
            _tower(canvas, x, top, tower_w, base, label, data.marker(name)[1])
            positions[name] = (x, top, tower_w, base, row_index)
            x += tower_w + 3
        for cell in range(data.width):
            canvas.put(cell, base, "▁", CYAN)
        y += heights[row_index] + 1

    undrawn = []
    for a, b in sorted(_linked(data)):
        if a not in positions or b not in positions:
            continue
        ax, _at, aw, abase, arow = positions[a]
        bx, _bt, bw, bbase, brow = positions[b]
        if arow != brow:
            undrawn.append((a, b))
            continue
        left, right = (a, b) if ax < bx else (b, a)
        lx, _lt, lw, lbase, _lr = positions[left]
        rx = positions[right][0]
        if rx - lx - lw != 3:
            undrawn.append((a, b))
            continue
        bridge = min(lbase, bbase) - 2
        for cell in range(lx + lw, rx):
            canvas.put(cell, bridge, "═", CYAN)
        canvas.put(lx + lw - 1, bridge, "╪", CYAN)
        canvas.put(rx, bridge, "╪", CYAN)
    return canvas, undrawn


def _tower(canvas, x, top, width, base, label, color):
    """Один дом: крыша, стены, подпись у земли."""
    canvas.text(x, top, "▄" * width, CYAN)
    for y in range(top + 1, base):
        canvas.put(x, y, "█", CYAN)
        canvas.put(x + width - 1, y, "█", CYAN)
    text = clip(label, width - 4)
    pad = max(1, (width - 2 - len(text)) // 2)
    canvas.text(x + pad, base - 1, text, color)


def _contour(data):
    """Контур страны: неровная граница и области внутри неё."""
    count = len(data.points)
    cols = 1 if count == 1 else 2 if count <= 4 else 3
    rows = max(1, (count + cols - 1) // cols)
    height = min(20, max(12, 6 + rows * 3))
    canvas = _empty(data.width, height)
    seed = 0
    for name in data.points:
        seed ^= _seed(name)
    left, right = _contour_sides(data.width, height, seed)
    _contour_border(canvas, height, left, right)
    inner_top, inner_bottom = 3, height - 4
    inner_left = max(left[inner_top : inner_bottom + 1]) + 4
    inner_right = min(right[inner_top : inner_bottom + 1]) - 4
    if inner_left > inner_right - 6:
        inner_left, inner_right = 4, data.width - 5
    _contour_cells(canvas, data, inner_left, inner_right, inner_top, inner_bottom)
    return canvas, []


def _contour_sides(width, height, seed):
    """Левая и правая границы контура: сплюснутый овал с неровным краем."""
    cx = width / 2
    half_max = width / 2 - 7
    middle = max(0.5, (height - 1) / 2)
    left, right = [], []
    for y in range(height):
        t = (y - (height - 1) / 2) / middle
        bulge = max(0.0, 1 - t * t) ** 0.5
        half = half_max * (0.3 + 0.7 * bulge)
        shift_left = (seed >> ((y * 5 + 3) % 29)) % 7 - 3
        shift_right = (seed >> ((y * 7 + 11) % 29)) % 7 - 3
        left.append(max(1, int(round(cx - half + shift_left))))
        right.append(min(width - 2, int(round(cx + half + shift_right))))
        if left[-1] >= right[-1]:
            left[-1], right[-1] = int(cx) - 1, int(cx) + 1
    return left, right


def _contour_border(canvas, height, left, right):
    """Обводит контур пунктиром: берег страны, а не стена."""
    canvas.put(left[0], 0, "·", CYAN)
    canvas.put(right[0], 0, "·", CYAN)
    for x in range(left[0] + 2, right[0], 2):
        canvas.put(x, 0, "·", CYAN)
    for y in range(1, height):
        _dotted_line(canvas, (left[y - 1], y - 1), (left[y], y))
        _dotted_line(canvas, (right[y - 1], y - 1), (right[y], y))
        canvas.put(left[y], y, "·", CYAN)
        canvas.put(right[y], y, "·", CYAN)
    canvas.put(left[-1], height - 1, "·", CYAN)
    canvas.put(right[-1], height - 1, "·", CYAN)
    for x in range(left[-1] + 2, right[-1], 2):
        canvas.put(x, height - 1, "·", CYAN)


def _contour_cells(canvas, data, left, right, top, bottom):
    """Области внутри контура: пунктирные границы, подписи, проходы."""
    count = len(data.points)
    cols = 1 if count == 1 else 2 if count <= 4 else 3
    rows = max(1, (count + cols - 1) // cols)
    cell_w = max(8, (right - left + 1) // cols)
    cell_h = max(3, (bottom - top + 1) // rows)
    cells = {}
    for index, name in enumerate(data.points):
        row, col = divmod(index, cols)
        if row >= rows:
            break
        x0 = left + col * cell_w
        y0 = top + row * cell_h
        cells[name] = (x0, y0, row, col)
    # Пунктирные межи областей.
    for col in range(1, cols):
        x = left + col * cell_w
        for y in range(top, bottom + 1):
            canvas.put(x, y, "┊", CYAN)
    for row in range(1, rows):
        y = top + row * cell_h
        for x in range(left, right + 1):
            canvas.put(x, y, "┈", CYAN)
    # Подписи поверх межей.
    for name, (x0, y0, _row, _col) in cells.items():
        text = _fit_label(data.label(name), cell_w - 1)
        pad = max(0, (cell_w - len(text)) // 2)
        canvas.text(x0 + pad, y0 + cell_h // 2, text, data.marker(name)[1])
    # Проходы между соседними областями.
    for a, b in sorted(_linked(data)):
        if a not in cells or b not in cells:
            continue
        ax, ay, arow, acol = cells[a]
        bx, by, brow, bcol = cells[b]
        if arow == brow and abs(acol - bcol) == 1:
            x = min(ax, bx) + cell_w
            canvas.put(x, ay + cell_h // 2, "╪", CYAN)
        elif acol == bcol and abs(arow - brow) == 1:
            y = min(ay, by) + cell_h
            canvas.put(ax + cell_w // 2, y, "╪", CYAN)


def _fit_label(text, width):
    """Подпись в клетку: имя важнее хвоста с числом локаций."""
    if len(text) <= width:
        return text
    head = text.split(" ↓", 1)[0]
    if len(head) <= width:
        return head
    return clip(head, max(3, width))


def _hemisphere(data):
    """Полушарие планеты: купол над горизонтом, сетка и точки-города."""
    height = 16
    base = height - 2
    canvas = _empty(data.width, height)
    left, right = _dome_sides(data.width, base)
    _dome_border(canvas, base, left, right)
    _dome_grid(canvas, base, left, right, data.width // 2)
    anchors = _dome_anchors(data, base, left, right)
    undrawn = []
    for first, second in sorted(_linked(data)):
        if first not in anchors or second not in anchors:
            undrawn.append((first, second))
            continue
        _dotted_line(canvas, anchors[first], anchors[second])
    taken = set()
    for name in data.points:
        point = anchors.get(name)
        if point is None:
            continue
        x, y = point
        if _tag(canvas, taken, data, name, x, y, 16, left[y] + 1, right[y] - 1) is None:
            _tag(
                canvas, taken, data, name, max(left[y] + 2, x - 6), y, 16, left[y] + 1, right[y] - 1
            )
    return canvas, undrawn


def _dome_anchors(data, base, left, right):
    """Точки-города на полушарии: своя широта и долгота у каждой."""
    count = len(data.points)
    anchors = {}
    for index, name in enumerate(data.points):
        if count == 1:
            y = base // 2
        else:
            y = 3 + index * (base - 6) // max(1, count - 1)
        y = max(2, min(base - 2, y))
        span = max(1, right[y] - left[y] - 14)
        offset = (_seed(name) % 1000) * span // 1000
        x = left[y] + 5 + offset
        anchors[name] = (min(right[y] - 3, x), y)
    return anchors


def _dome_sides(width, base):
    """Левая и правая границы купола на каждой строке."""
    cx = width / 2
    rx = min(width / 2 - 3, 34)
    left, right = [], []
    for y in range(base + 1):
        t = (base - y) / max(1, base)
        half = rx * max(0.0, 1 - t * t) ** 0.5
        left.append(max(0, int(round(cx - half))))
        right.append(min(width - 1, int(round(cx + half))))
    return left, right


def _dome_border(canvas, base, left, right):
    """Купол: диагонали по бокам, горизонт во всю ширину."""
    for y in range(1, base):
        slope_left = left[y] - left[y - 1]
        slope_right = right[y] - right[y - 1]
        canvas.put(left[y], y, "╱" if slope_left < 0 else "╲" if slope_left > 0 else "│", CYAN)
        canvas.put(
            right[y],
            y,
            "╲" if slope_right > 0 else "╱" if slope_right < 0 else "│",
            CYAN,
        )
    canvas.put(left[0], 0, "·", CYAN)
    canvas.put(right[0], 0, "·", CYAN)
    for x in range(canvas.width):
        canvas.put(x, base, "─", CYAN)
    for x in (left[base], right[base]):
        canvas.put(x, base, "╧", CYAN)


def _dome_grid(canvas, base, left, right, cx):
    """Сетка полушария: меридиан и две параллели из точек."""
    for y in range(2, base - 1, 2):
        if left[y] + 2 < cx < right[y] - 2:
            canvas.put(cx, y, "·", CYAN)
    for part in (3, 5):
        y = base * part // 6
        for x in range(left[y] + 3, right[y] - 2, 2):
            if canvas.cells[y][x] is None:
                canvas.put(x, y, "·", CYAN)


#: Оборотов в рукаве галактики.
SPIRAL_TURNS = 2.6


def _orbits(data):
    """Орбиты системы: светило в центре, миры на эллипсах, связи пунктиром."""
    count = len(data.points)
    rings = 1 if count <= 3 else 2 if count <= 7 else 3
    height = 17
    canvas = _empty(data.width, height)
    cx, cy = data.width // 2, height // 2
    radii = [(20, 5), (28, 6), (34, 7)][:rings]
    for rx, ry in radii:
        _orbit_ring(canvas, cx, cy, rx, ry)

    anchors = {}
    for ring, (rx, ry) in enumerate(radii):
        names = [
            name for index, name in enumerate(data.points) if _ring_of(index, count, rings) == ring
        ]
        phase = -math.pi / 2 + ring * 0.55
        for slot, name in enumerate(names):
            angle = phase + 2 * math.pi * slot / len(names)
            x = int(round(cx + rx * math.cos(angle)))
            y = int(round(cy + ry * math.sin(angle)))
            anchors[name] = (min(data.width - 1, max(0, x)), min(height - 1, max(0, y)))

    taken = set()
    _star(canvas, cx, cy, taken)
    for first, second in sorted(_linked(data)):
        if first in anchors and second in anchors:
            _dotted_line(canvas, anchors[first], anchors[second])
    for name in data.points:
        x, y = anchors[name]
        prefer = 1 if x >= cx else -1
        if _tag(canvas, taken, data, name, x, y, 22, prefer=prefer) is None:
            shift = 7 if prefer == 1 else -7
            nx = max(1, min(data.width - 2, x + shift))
            _tag(canvas, taken, data, name, nx, y, 22, prefer=prefer)
    return canvas, []


def _ring_of(index, count, rings):
    """Кольцо точки: ближние к игроку миры идут по внутренним орбитам."""
    if count <= 1:
        return 0
    return min(rings - 1, index * rings // count)


def _orbit_ring(canvas, cx, cy, rx, ry):
    """Пунктирный эллипс орбиты."""
    steps = max(24, (rx + ry) * 2)
    for step in range(steps):
        angle = 2 * math.pi * step / steps
        x = int(round(cx + rx * math.cos(angle)))
        y = int(round(cy + ry * math.sin(angle)))
        if 0 <= x < canvas.width and 0 <= y < canvas.height:
            if canvas.cells[y][x] is None:
                canvas.put(x, y, "·", CYAN)


def _spiral(data):
    """Спираль галактики: два рукава звёздной пыли и миры на их ветвях."""
    count = len(data.points)
    height = 17
    canvas = _empty(data.width, height)
    cx, cy = data.width // 2, height // 2
    rx, ry = min(34, cx - 2), cy - 2
    _spiral_dust(canvas, cx, cy, rx, ry)

    split = (count + 1) // 2
    arms = (data.points[:split], data.points[split:])
    anchors = {}
    for arm, names in enumerate(arms):
        for slot, name in enumerate(names):
            part = slot / (len(names) - 1) if len(names) > 1 else 0.5
            t = 0.32 + 0.56 * part
            angle = SPIRAL_TURNS * math.pi * t + arm * math.pi
            x = int(round(cx + rx * t * math.cos(angle)))
            y = int(round(cy + ry * t * math.sin(angle)))
            anchors[name] = (max(0, min(data.width - 1, x)), max(0, min(height - 1, y)))

    taken = set()
    _star(canvas, cx, cy, taken, "✦")
    for first, second in sorted(_linked(data)):
        if first in anchors and second in anchors:
            _dotted_line(canvas, anchors[first], anchors[second])
    for name in data.points:
        x, y = anchors[name]
        prefer = 1 if x >= cx else -1
        if _tag(canvas, taken, data, name, x, y, 22, prefer=prefer) is None:
            shift = 8 if prefer == 1 else -8
            nx = max(1, min(data.width - 2, x + shift))
            _tag(canvas, taken, data, name, nx, y, 22, prefer=prefer)
    return canvas, []


def _spiral_dust(canvas, cx, cy, rx, ry):
    """Звёздная пыль двух рукавов: редкие точки по логарифмической спирали."""
    for arm in (0.0, math.pi):
        for step in range(0, 360, 4):
            t = 0.06 + 0.94 * step / 356
            angle = SPIRAL_TURNS * math.pi * t + arm
            x = int(round(cx + rx * t * math.cos(angle)))
            y = int(round(cy + ry * t * math.sin(angle)))
            if 0 <= x < canvas.width and 0 <= y < canvas.height:
                if canvas.cells[y][x] is None:
                    canvas.put(x, y, "·", CYAN)


def _star(canvas, cx, cy, taken, glyph="☼"):
    """Светило в центре фигуры: знак и четыре луча из точек."""
    canvas.put(cx, cy, glyph, YELLOW)
    taken.add((cx, cy))
    for dx, dy in ((0, -1), (0, 1), (-1, 0), (1, 0)):
        x, y = cx + dx, cy + dy
        if 0 <= x < canvas.width and 0 <= y < canvas.height:
            canvas.put(x, y, "·", CYAN)
            taken.add((x, y))


def _tag(canvas, taken, data, name, x, y, limit=18, lo=0, hi=None, prefer=None):
    """Ставит маркер точки и её имя рядом, не задевая другие подписи.

    Маркер остаётся в точке; имя уходит вправо, а если там нет места —
    влево.  ``prefer`` задаёт сторону, с которой начинать: на орбите имя
    уходит наружу от светила.  Строкой выше или ниже подпись сдвигается,
    когда сосед занят.
    """
    if hi is None:
        hi = canvas.width - 1
    mark, color = data.marker(name)
    text = data.label(name, limit)[1:]
    if (x, y) in taken:
        return None
    sides = (prefer, -prefer) if prefer in (1, -1) else (1, -1)
    for dy in (0, 1, -1, 2, -2):
        ty = y + dy
        if not 0 <= ty < canvas.height:
            continue
        for side in sides:
            if side == 1:
                tx = x + 1
            else:
                tx = x - len(text)
            if tx < lo or tx + len(text) - 1 > hi:
                continue
            cells = [(tx + offset, ty) for offset in range(len(text))]
            if any(cell in taken for cell in cells):
                continue
            if any(cell in taken for cell in ((tx - 1, ty), (tx + len(text), ty))):
                continue
            if (x, y) in cells:
                continue
            for cx, cy in cells:
                taken.add((cx, cy))
            taken.add((x, y))
            canvas.put(x, y, mark, color)
            canvas.text(tx, ty, text, color)
            return (x, y)
    return None


def _dotted_line(canvas, start, end):
    """Пунктир между двумя точками: связь на картинке."""
    x1, y1 = start
    x2, y2 = end
    steps = max(abs(x2 - x1), abs(y2 - y1))
    if steps == 0:
        return
    for step in range(1, steps):
        x = round(x1 + (x2 - x1) * step / steps)
        y = round(y1 + (y2 - y1) * step / steps)
        cell = canvas.cells[y][x]
        if cell is None or cell[0] == "·":
            canvas.put(x, y, "·", CYAN)
