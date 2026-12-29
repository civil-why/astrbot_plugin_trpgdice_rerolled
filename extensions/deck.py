"""牌堆模块（内置硬编码，对应 REDESIGN.md §3.4）。"""

from __future__ import annotations

from .base import ExtBase


class DeckExt(ExtBase):
    name = "deck"
    description = "牌堆：.draw 抽牌 / .draw reset 洗回 / .draw list 查看"
    commands = ("draw",)
    default_enabled = True
