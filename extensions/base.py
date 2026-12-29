"""内置玩法模块的基类（对应 REDESIGN.md §3.11 L2 / C2）。

按 C2：玩法模块**内置硬编码**，不做动态加载。子类定义即自注册到
``core.extensions``，``.ext list / on / off`` 只读这张注册表。
"""

from __future__ import annotations

from typing import Tuple

try:  # 插件包内导入
    from ..core import extensions as registry
except ImportError:  # 单测把插件目录当作顶层路径时
    from core import extensions as registry  # type: ignore


class ExtBase:
    """内置玩法模块的统一接口。

    子类只需声明元信息，命令实现仍在 ``handler/`` 里（router 是唯一入口）。
    """

    name: str = ""
    description: str = ""
    commands: Tuple[str, ...] = ()
    default_enabled: bool = True

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        name = str(getattr(cls, "name", "") or "").strip()
        if name:
            registry.register(
                name,
                getattr(cls, "description", ""),
                getattr(cls, "commands", ()),
                getattr(cls, "default_enabled", True),
            )
