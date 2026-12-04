"""Системные сообщения должны быть цветными, а не только заголовки."""

import re

import pytest

from dndai.commands import dispatch
from dndai.core.config import COLOR
from dndai.game.rpg import Enemies, Quests, SpellBook, StatusEffects
from tests.test_dispatch import make_ctx

ANSI = re.compile(r"\x1b\[[0-9;]*m")

pytestmark = pytest.mark.skipif(not COLOR, reason="цвета выключены (COLOR=0)")


def _coloured_only(capsys):
    """Строки вывода без пустых, каждая должна нести ANSI-код."""
    out = capsys.readouterr().out
    lines = [line for line in out.splitlines() if ANSI.sub("", line).strip()]
    assert lines, "команда ничего не напечатала"
    plain = [ANSI.sub("", line) for line in lines if not ANSI.search(line)]
    assert not plain, f"строки без цвета: {plain!r}"


def test_market_rows_are_coloured(capsys):
    ctx = make_ctx()
    ctx.world.set_location("Таверна")

    dispatch("!рынок", ctx)

    _coloured_only(capsys)


def test_quest_rows_are_coloured(capsys):
    ctx = make_ctx()
    ctx.quests = Quests(
        {
            "active": [{"id": 1, "title": "Найти кота", "desc": "В подвале"}],
            "done": [{"id": 2, "title": "Заплатить долг"}],
        }
    )

    dispatch("!квесты", ctx)

    _coloured_only(capsys)


def test_effect_and_enemy_rows_are_coloured(capsys):
    ctx = make_ctx()
    ctx.status = StatusEffects([{"name": "яд", "rounds": 3}])
    ctx.enemies = Enemies([{"name": "Гоблин", "hp": 5, "max_hp": 10, "ac": 12, "init": 14}])

    dispatch("!эффекты", ctx)
    _coloured_only(capsys)

    dispatch("!враги", ctx)
    _coloured_only(capsys)


def test_spell_rows_are_coloured(capsys):
    ctx = make_ctx()
    ctx.spells = SpellBook(
        [{"name": "Огненный шар", "dmg": "3d6", "save_dc": 13, "desc": "Жар и пламя"}]
    )

    dispatch("!закл", ctx)

    _coloured_only(capsys)


def test_world_facts_and_voices_are_coloured(capsys):
    ctx = make_ctx()
    ctx.world.facts = ["Магия здесь запрещена"]
    ctx.world.npc_voices = {"Бармен": "циничный"}

    dispatch("!мир", ctx)

    _coloured_only(capsys)
