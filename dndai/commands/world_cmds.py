"""Команды мира, локаций, карты и NPC."""

import re

from dndai.commands.context import GameContext
from dndai.commands.result import CommandResult
from dndai.core.colors import BLUE, CYAN, GREEN, ORANGE, PURPLE, RED, RESET, YELLOW
from dndai.core.i18n import t
from dndai.game import economy, places, resources
from dndai.game.rpg import parse_npc_command
from dndai.game.world import (
    SCALE_LADDER,
    VOICE_TAGS,
    current_view_scale,
    parse_scale,
    parse_world_command,
    scale_choices,
    scale_display,
    show_map,
    show_map_all,
    show_world,
)


def npc_command(act, ctx: GameContext):
    # Добавление (позиционное: имя | голос | заметка | отношение)
    parsed = parse_npc_command(act)
    if parsed:
        action, data = parsed
        if action == "npc_add":
            name, voice, note, relation = data
            if ctx.npcs.add(name, voice, note, relation):
                ctx.persist()
                return CommandResult(f"{GREEN}{t('world.npc_added', name=name)}{RESET}")
            return CommandResult(f"{YELLOW}{t('world.npc_add_fail')}{RESET}")
        return None

    # Удаление
    m_del = re.match(r"(?i)!?\s*npc\s+(?:удал(?:ить)?|del|rm)\s+(\S+)", act)
    if m_del:
        if ctx.npcs.remove(m_del.group(1)):
            ctx.persist()
            return CommandResult(f"{GREEN}{t('world.npc_removed')}{RESET}")
        return CommandResult(f"{YELLOW}{t('world.npc_not_found')}{RESET}")

    # Показ
    if re.match(r"(?i)!?\s*npc\s*$", act):
        ctx.npcs.show()
        return CommandResult.silent()
    return None


def world_command(act, ctx: GameContext):
    parsed = parse_world_command(act)
    if not parsed:
        return None
    action, data = parsed
    w = ctx.world
    if action == "show":
        show_world(w)
        return CommandResult.silent()
    if action == "goto":
        target = data
        known = target in w.nodes or target in w.connections
        # `!идти` — один шаг: соседи ∪ родитель ∪ дети; новые точки растут деревом
        if known and w.location and target != w.location:
            if not places.is_passable(w, target):
                state = places.describe(w, target)
                return CommandResult(
                    f"{YELLOW}{t('world.goto_state_blocked', target=target, state=state)}{RESET}"
                )
            allowed = w.move_options()
            if target not in allowed:
                moves = ", ".join(f"<<{o}>>" for o in allowed[:6])
                if len(allowed) > 6:
                    moves += f" … +{len(allowed) - 6}"
                if moves:
                    return CommandResult(
                        f"{YELLOW}{t('world.goto_blocked', target=target, list=moves)}{RESET}"
                    )
                return CommandResult(f"{YELLOW}{t('world.goto_no_exits', target=target)}{RESET}")
        if not known:
            w.auto_parent(target, w.location)
        w.set_location(target)
        w.map_view = None  # обзор сбрасывается на уровень новой локации
        for note in resources.advance_time(w, ctx.timew, 1):
            print(f"  {YELLOW}{note}{RESET}")
        ctx.persist()
        outs = w.neighbors()  # пути из текущей локации (граф карты)
        exits = (
            f" {t('world.exits_from', list=', '.join('<<' + o + '>>' for o in outs))}"
            if outs
            else ""
        )
        return CommandResult(f"{CYAN}{t('world.location_changed', loc=w.location)}{exits}{RESET}")
    if action == "fact":
        if w.add_fact(data):
            ctx.persist()
            return CommandResult(f"{GREEN}{t('world.fact_added', fact=data)}{RESET}")
        return CommandResult(f"{YELLOW}{t('world.fact_exists')}{RESET}")
    if action == "voice":
        npc, tag = data
        if w.set_voice(npc, tag):
            ctx.persist()
            return CommandResult(f"{GREEN}{t('world.voice_set', npc=npc, tag=tag)}{RESET}")
        voices = ", ".join(VOICE_TAGS.keys())
        return CommandResult(f"{YELLOW}{t('world.voice_unknown', list=voices)}{RESET}")
    if action == "place":
        a, b = data
        if w.set_parent(a, b):
            ctx.persist()
            label = scale_display(parse_scale(w.scale_of(a))) or "—"
            return CommandResult(f"{GREEN}{t('world.place_set', a=a, b=b, scale=label)}{RESET}")
        return CommandResult(f"{YELLOW}{t('world.place_cycle', a=a, b=b)}{RESET}")
    if action == "place_level":
        a, label = data
        scale = parse_scale(label)
        if w.set_scale(a, scale):
            ctx.persist()
            return CommandResult(
                f"{GREEN}{t('world.place_level_set', a=a, scale=scale_display(scale))}{RESET}"
            )
        return CommandResult(f"{YELLOW}{t('world.place_bad')}{RESET}")
    if action == "connect":
        a, b = data
        w.connect(a, b)
        ctx.persist()
        return CommandResult(f"{GREEN}{t('world.map_linked', a=a, b=b)}{RESET}")
    return None


def _map_zoom(ctx: GameContext, step: int):
    """Шаг обзора карты: ±1 по лестнице уровней."""

    w = ctx.world
    if w.zoom_map(step):
        ctx.persist()
        show_map(w)
        return CommandResult.silent()
    cur = current_view_scale(w)
    key = "world.map_zoom_edge" if cur in SCALE_LADDER else "world.map_zoom_none"
    return CommandResult(f"{YELLOW}{t(key)}{RESET}")


def map_show(act, ctx: GameContext):
    m = re.match(r"(?i)!?\s*(?:карта|map)(?:\s+(.*))?\s*$", act)
    if not m:
        return None
    arg = (m.group(1) or "").strip().lower()
    w = ctx.world
    if not arg:
        show_map(w)
        return CommandResult.silent()
    if arg in ("вверх", "up", "+"):
        return _map_zoom(ctx, 1)
    if arg in ("вниз", "down", "-"):
        return _map_zoom(ctx, -1)
    if arg in ("всё", "все", "all"):
        show_map_all(w)
        return CommandResult.silent()
    scale = parse_scale(arg)
    if scale in SCALE_LADDER:
        w.map_view = scale
        ctx.persist()
        show_map(w)
        return CommandResult.silent()
    return CommandResult(
        f"{YELLOW}{t('world.map_level_unknown', value=arg, list=scale_choices())}{RESET}"
    )


def map_connect(act, ctx: GameContext):
    m = re.match(r"(?i)!?\s*связь\s+<<(.+?)>>\s+<<(.+?)>>", act)
    if m:
        a, b = m.group(1).strip(), m.group(2).strip()
        ctx.world.connect(a, b)
        ctx.persist()
        return CommandResult(f"{GREEN}{t('world.map_linked', a=a, b=b)}{RESET}")
    return None


# ── Состояния мест ────────────────────────────────────────────────────────


def _state_effects_line(world, name):
    """Эффекты состояния одной строкой: пройти, рынок, добыча, цены."""

    eff = places.effects(world, name)
    parts = [
        t("world.state_passable_yes" if eff.get("passable") else "world.state_passable_no"),
        t("world.state_market_yes" if eff.get("market") else "world.state_market_no"),
        t("world.state_prod", percent=int(eff.get("production", 1000)) // 10),
        t("world.state_price", mult=economy.fmt_mult(int(eff.get("price", 1000)))),
    ]
    return " · ".join(parts)


def _print_state(ctx, name):
    world = ctx.world
    print(f"\n{CYAN}{t('world.state_title', name=name)}{RESET}")
    if not places.state_of(world, name):
        print(f"  {GREEN}{t('world.state_clean')}{RESET}")
        return
    print(f"  {RED}{places.describe(world, name)}{RESET}")
    print(f"  {CYAN}{_state_effects_line(world, name)}{RESET}")


def _print_states(ctx):
    changed = places.changed(ctx.world)
    print(f"\n{CYAN}{t('world.state_list_title', n=len(changed))}{RESET}")
    if not changed:
        print(f"  {GREEN}{t('world.state_none')}{RESET}")
        return
    for name, _record in changed[:12]:
        print(f"    {RED}{name}{RESET} — {places.describe(ctx.world, name)}")
    if len(changed) > 12:
        print(f"  {YELLOW}{t('world.map_more', n=len(changed) - 12)}{RESET}")
    print(f"  {YELLOW}{t('world.state_hint')}{RESET}")


def state_command(act, ctx: GameContext):
    """`!состояние` — что случилось с местами; правка: <<место>> тег | причина | флаги."""

    text = act.strip()
    if not re.match(r"(?i)!?\s*(?:состояние|state)\b", text):
        return None
    if re.match(r"(?i)!?\s*(?:состояние|state)\s*$", text):
        _print_states(ctx)
        return CommandResult.silent()
    m = re.match(r"(?i)!?\s*(?:состояние|state)\s+<<(.+?)>>\s*(.*)$", text)
    if not m:
        m = re.match(r"(?i)!?\s*(?:состояние|state)\s+(\S+)\s*(.*)$", text)
    if not m:
        return None
    name, rest = m.group(1).strip(), m.group(2).strip()
    if not rest:
        _print_state(ctx, name)
        return CommandResult.silent()

    segments = [segment.strip() for segment in rest.split("|")]
    head = segments[0].split(None, 1)
    tag = head[0] if head else ""
    note = head[1] if len(head) > 1 else ""
    if not note and len(segments) > 1:
        note = segments[1]
    flags = []
    if len(segments) > 2:
        flags = [flag.strip() for flag in segments[2].split(",") if flag.strip()]

    day = getattr(getattr(ctx, "timew", None), "day", None)
    if not ctx.world.set_state(name, tag, note=note, flags=flags, day=day):
        return CommandResult(f"{YELLOW}{t('world.state_bad', value=tag)}{RESET}")
    ctx.persist()
    if places.normalize(tag) == "цела":
        return CommandResult(f"{GREEN}{t('world.state_reset', name=name)}{RESET}")
    return CommandResult(
        f"{RED}{t('world.state_set', name=name, state=places.describe(ctx.world, name))}{RESET}"
    )


# ── Ресурсы и месторождения ───────────────────────────────────────────────


def _rate_line(world, loc, kind, day):
    """Дневная добыча с поправкой на состояние и сезон."""

    spec = resources.PRODUCTION_TYPES[kind]
    factor = (
        places.production_factor(world, loc) * resources.season_factor(spec["kind"], day) // 1000
    )
    parts = [
        f"{name} {amount * factor // 1000}" for name, amount in (spec.get("out") or {}).items()
    ]
    return ", ".join(parts)


def _print_resources(ctx, loc):
    world = ctx.world
    day = getattr(getattr(ctx, "timew", None), "day", 1)
    kind = resources.production_type(world, loc)
    print(
        f"\n{CYAN}{t('world.res_title', loc=loc)}{RESET} "
        f"{YELLOW}· {resources.season_of(day)}{RESET}"
    )
    if not kind:
        print(f"  {YELLOW}{t('world.res_none')}{RESET}")
        print(f"  {CYAN}{t('world.res_hint')}{RESET}")
        return
    print(
        f"  {GREEN}"
        f"{t('world.res_production', kind=resources.production_label(kind), type=resources.kind_label(kind))}"
        f"{RESET}"
    )
    rates = _rate_line(world, loc, kind, day)
    if rates:
        print(f"  {CYAN}{t('world.res_output', list=rates)}{RESET}")
    needs = resources.inputs(world, loc)
    if needs:
        pairs = ", ".join(f"{name} {amount}" for name, amount in needs.items())
        print(f"  {CYAN}{t('world.res_input', list=pairs)}{RESET}")

    rows = resources.deposit_rows(world, loc)
    if rows:
        parts = []
        for name, left, cap, regen, dead in rows:
            if dead:
                parts.append(f"{name} — {t('world.res_dead')}")
            elif regen:
                parts.append(f"{name} {left}/{cap} (+{regen})")
            else:
                parts.append(f"{name} {left}/{cap}")
        print(f"  {YELLOW}{t('world.res_in_ground', list=', '.join(parts))}{RESET}")

    store = resources.stock_rows(world, loc)
    if store:
        pairs = ", ".join(f"{name} {amount}" for name, amount in store)
        print(f"  {CYAN}{t('world.res_stock', list=pairs)}{RESET}")

    lacking = [name for name, amount in needs.items() if resources.stock(world, loc, name) < amount]
    if lacking:
        print(f"  {RED}{t('world.res_lacking', list=', '.join(lacking))}{RESET}")


def _print_all_resources(ctx):
    world = ctx.world
    places_list = resources.producing(world)
    print(f"\n{CYAN}{t('world.res_all_title', n=len(places_list))}{RESET}")
    if not places_list:
        print(f"  {YELLOW}{t('world.res_none_anywhere')}{RESET}")
        return
    for loc in places_list[:14]:
        kind = resources.production_type(world, loc)
        line = f"{loc} — {resources.production_label(kind)}"
        rates = resources.rates(world, loc)
        if rates:
            line += ": " + ", ".join(f"{name} {amount}" for name, amount in rates)
        dead = [
            name
            for name, _left, _cap, _regen, is_dead in resources.deposit_rows(world, loc)
            if is_dead
        ]
        if dead:
            line += f" ({t('world.res_dead_list', list=', '.join(dead))})"
        print(f"    {line}")
    if len(places_list) > 14:
        print(f"  {YELLOW}{t('world.map_more', n=len(places_list) - 14)}{RESET}")
    gone = [name for name in resources.RESOURCES if not resources.alive(world, name)]
    if gone:
        print(f"  {RED}{t('world.res_gone', list=', '.join(gone))}{RESET}")


def resources_command(act, ctx: GameContext):
    """`!ресурсы` — производство и склады; `всё` — весь мир; `тип <вид>` — задать."""

    m = re.match(r"(?i)!?\s*(?:ресурсы|resource|resources)\b\s*(.*)$", act.strip())
    if not m:
        return None
    arg = m.group(1).strip()
    world = ctx.world
    if arg in ("всё", "все", "all"):
        _print_all_resources(ctx)
        return CommandResult.silent()
    m_type = re.match(r"(?i)(?:тип|type)\s+(.+)$", arg)
    if m_type:
        kind = m_type.group(1).strip().lower()
        if not resources.set_production(world, world.location, kind):
            options = ", ".join(resources.PRODUCTION_TYPES)
            return CommandResult(
                f"{YELLOW}{t('world.res_bad_type', value=kind, list=options)}{RESET}"
            )
        ctx.persist()
        label = (
            t("world.res_prod_none")
            if kind in ("нет", "убрать")
            else resources.production_label(kind)
        )
        return CommandResult(
            f"{GREEN}{t('world.res_type_set', loc=world.location, kind=label)}{RESET}"
        )
    if arg:
        _print_resources(ctx, arg)
        return CommandResult.silent()
    _print_resources(ctx, world.location)
    return CommandResult.silent()


def _market_profile_line(profile, sources):
    """Строка профиля рынка с источником каждого поля."""
    parts = []
    if profile.get("size"):
        parts.append(
            f"{t('market.size_' + profile['size'])} "
            f"({t('market.src_' + (sources.get('size') or 'auto'))})"
        )
    if profile.get("wealth"):
        parts.append(
            t(
                "market.wealth_part",
                wealth=t("market.wealth_" + profile["wealth"]),
                src=t("market.src_" + (sources.get("wealth") or "auto")),
            )
        )
    if profile.get("tags"):
        tag_sources = sources.get("tags") or {}
        tags = ", ".join(
            f"{t('market.tag_' + tag)} ({t('market.src_' + tag_sources.get(tag, 'auto'))})"
            for tag in profile["tags"]
        )
        parts.append(t("market.tags_part", tags=tags))
    return ", ".join(parts) if parts else t("market.profile_neutral")


def _print_market(ctx: GameContext):
    """Печать рынка текущей локации: профиль, условия, покупка/скупка."""
    world = ctx.world
    location = world.location or "?"
    if not economy.market_open(world, location):
        state = places.describe(world, location)
        print(f"\n{YELLOW}{t('market.closed', loc=location)}{RESET}")
        if state:
            print(f"  {RED}{state}{RESET}")
        print(f"  {CYAN}{t('market.closed_hint')}{RESET}")
        return
    profile, sources = economy.profile_for(world, location)
    cond, matched = economy.conditions_factor(world)
    print(f"\n{CYAN}{t('market.title', loc=location)}{RESET}")
    print(f"  {BLUE}{_market_profile_line(profile, sources)}{RESET}")
    if matched:
        conds = ", ".join(f"{label} {economy.fmt_mult(perm)}" for label, perm in matched)
        print(
            f"  {CYAN}"
            f"{t('market.conditions_line', conds=conds, total=economy.fmt_mult(cond))}"
            f"{RESET}"
        )
    else:
        print(f"  {YELLOW}{t('market.conditions_none')}{RESET}")
    print(f"  {CYAN}{t('market.prices_header')}{RESET}")
    for name, buy, sell, over in economy.price_rows(world):
        mark = f"{PURPLE}{t('market.mark_dm')}{RESET}" if over else ""
        print(f"    {ORANGE}{name}{RESET} — {GREEN}{buy}{RESET} / {YELLOW}{sell}{RESET}{mark}")
    print(f"  {YELLOW}{t('market.hint')}{RESET}")


def market_command(act, ctx: GameContext):
    """`!рынок` — цены и профиль локации; настройка: тип/достаток/сброс."""
    text = act.strip()
    if re.match(r"(?i)!?\s*(?:рынок|market)\s*$", text):
        _print_market(ctx)
        return CommandResult.silent()
    m = re.match(
        r"(?i)!?\s*(?:рынок|market)\s+(тип|type|достаток|wealth|сброс|reset)\b\s*(.*)$",
        text,
    )
    if m:
        kind, value = m.group(1).lower(), (m.group(2) or "").strip()
        world = ctx.world
        location = world.location
        if not location:
            return CommandResult(f"{YELLOW}{t('market.no_location')}{RESET}")
        value = value.strip(" ,.;«»<>").lower()
        if kind in ("тип", "type"):
            size = economy.parse_size(value)
            if not size:
                return CommandResult(
                    f"{YELLOW}"
                    f"{t('market.unknown_value', value=value, options=t('market.size_options'))}"
                    f"{RESET}"
                )
            record = economy.ensure_market(world, location)
            record["size"] = size
            record.setdefault("src", {})["size"] = "manual"
            ctx.persist()
            label = t("market.size_" + size)
            return CommandResult(f"{GREEN}{t('market.type_set', loc=location, size=label)}{RESET}")
        if kind in ("достаток", "wealth"):
            wealth = economy.parse_wealth(value)
            if not wealth:
                return CommandResult(
                    f"{YELLOW}"
                    f"{t('market.unknown_value', value=value, options=t('market.wealth_options'))}"
                    f"{RESET}"
                )
            record = economy.ensure_market(world, location)
            record["wealth"] = wealth
            record.setdefault("src", {})["wealth"] = "manual"
            ctx.persist()
            label = t("market.wealth_" + wealth)
            return CommandResult(
                f"{GREEN}{t('market.wealth_set', loc=location, wealth=label)}{RESET}"
            )
        # сброс
        if economy.reset_market(world, location):
            ctx.persist()
            return CommandResult(f"{GREEN}{t('market.reset_done', loc=location)}{RESET}")
        return CommandResult(f"{YELLOW}{t('market.reset_none', loc=location)}{RESET}")
    if re.match(r"(?i)!\s*(?:рынок|market)\b", text):
        return CommandResult(f"{YELLOW}{t('market.hint')}{RESET}")
    return None
