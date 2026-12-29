"""内置玩法模块（硬编码分发，ExtBase 接口 + ``.ext`` 按群开关）。

导入本包即完成全部内置模块的自注册（见 ``extensions/base.py``）。
"""

from __future__ import annotations

from .base import ExtBase
from . import deck  # noqa: F401  导入即注册

BUILTIN_MODULES = ("deck",)

__all__ = ["ExtBase", "BUILTIN_MODULES"]
