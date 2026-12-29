"""`.sys` / `.ext` / `.pack` 管理指令 Mixin（P2 规则体系）。

- ``.sys``            查看本群当前游戏系统
- ``.sys list``       列出可用系统
- ``.sys use <名称>`` 切换本群系统（占位系统会被拒绝）
- ``.ext`` / ``.ext list``            列出内置玩法模块与本群开关
- ``.ext on <模块>`` / ``.ext off <模块>``  按群启停（群内人人可用，与 `.bot on/off` 一致）
- ``.pack`` / ``.pack list``          列出 L1 数据包
- ``.pack reload``                    重新扫描 data 目录（系统模板 / 牌堆 / 同义词表）

文案内联不走 output 模板：这些都是管理指令，模板键缺失时 ``get_output`` 会返回空串，
内联更稳，也避免把管理文案塞进用户可改的模板体系。
"""

from __future__ import annotations

from ..component import bot_switch

try:  # 插件包内导入
    from ..core import extensions as ext_registry
    from ..core import packs, systems
except ImportError:  # 单测把插件目录当作顶层路径时
    from core import extensions as ext_registry  # type: ignore
    from core import packs, systems  # type: ignore

_SYS_USAGE = (
    "[提示] .sys 用法：\n"
    ".sys            查看本群当前系统\n"
    ".sys list       列出可用系统\n"
    ".sys use <名称> 切换本群系统"
)

_EXT_USAGE = (
    "[提示] .ext 用法：\n"
    ".ext            列出内置模块与本群开关\n"
    ".ext on <模块>  在本群启用模块\n"
    ".ext off <模块> 在本群停用模块"
)

_PACK_USAGE = "[提示] .pack 用法：\n.pack list   列出数据包\n.pack reload 重新扫描 data 目录"

_ON_WORDS = {"on", "enable", "start", "开", "开启"}
_OFF_WORDS = {"off", "disable", "stop", "关", "关闭"}


class SystemMixin:

    # ----------------- .sys -----------------
    async def sys_command(self, event, rest: str = ""):
        parts = (rest or "").split()
        sub = parts[0].lower() if parts else ""
        scope = bot_switch.session_key(event)

        if sub in ("", "info", "current", "now", "当前"):
            text = self._sys_current_text(scope)
        elif sub == "list":
            text = self._sys_list_text(scope)
        elif sub in ("use", "set", "switch", "切换"):
            target = parts[1].strip() if len(parts) > 1 else ""
            text = self._sys_use_text(scope, target)
        else:
            text = _SYS_USAGE

        yield event.plain_result(await self.say(event, text, "ooc"))

    def _sys_current_text(self, scope: str) -> str:
        name = systems.active_name(scope)
        system = systems.get(name)
        title = system.title if system else name
        return (
            f"本群当前系统：{title}（{name}）\n"
            "可用 .sys list 查看全部系统，.sys use <名称> 切换。\n"
            "大成功/大失败规则仍用 .setcoc 1~4 设置。"
        )

    def _sys_list_text(self, scope: str) -> str:
        all_systems = systems.list_systems()
        if not all_systems:
            return "没有找到任何系统模板（检查 data/systems 目录）。"
        current = systems.active_name(scope)
        lines = ["可用系统："]
        for system in all_systems:
            mark = "（当前）" if system.name == current else ""
            tag = " [占位，不可切换]" if system.placeholder else ""
            desc = f" — {system.description}" if system.description else ""
            lines.append(f"· {system.name}（{system.title}）{tag}{mark}{desc}")
        return "\n".join(lines)

    def _sys_use_text(self, scope: str, target: str) -> str:
        if not target:
            return _SYS_USAGE
        system = systems.get(target)
        if system is None:
            available = "、".join(item.name for item in systems.list_systems()) or "无"
            return f"[错误] 没有这个系统：{target}\n可用：{available}"
        if system.placeholder:
            return (
                f"[提示]「{system.title}」尚未模板化，暂不能切换。\n"
                f"{system.description or '当前仍按 COC 规则运行。'}"
            )
        if systems.active_name(scope) == system.name:
            return f"本群已经是「{system.title}」（{system.name}），无需切换。"
        if not systems.set_active(scope, system.name):
            return "[错误] 切换失败：存储不可用。"
        return f"已把本群系统切换为「{system.title}」（{system.name}）。"

    # ----------------- .ext -----------------
    async def ext_command(self, event, rest: str = ""):
        parts = (rest or "").split()
        sub = parts[0].lower() if parts else ""
        scope = bot_switch.session_key(event)

        if sub in ("", "list", "ls"):
            text = self._ext_list_text(scope)
        elif sub in _ON_WORDS or sub in _OFF_WORDS:
            target = parts[1].strip() if len(parts) > 1 else ""
            text = self._ext_set_text(scope, target, sub in _ON_WORDS)
        else:
            text = _EXT_USAGE

        yield event.plain_result(await self.say(event, text, "ooc"))

    def _ext_list_text(self, scope: str) -> str:
        modules = ext_registry.list_exts()
        if not modules:
            return "没有已注册的玩法模块。"
        lines = ["内置玩法模块（本群状态）："]
        for info in modules:
            status = "已启用" if ext_registry.is_enabled(info.name, scope) else "已停用"
            commands = "、".join(f".{cmd}" for cmd in info.commands) or "—"
            lines.append(f"· {info.name}（{status}）{info.description}｜命令：{commands}")
        lines.append("切换：.ext on <模块> / .ext off <模块>")
        return "\n".join(lines)

    def _ext_set_text(self, scope: str, target: str, enable: bool) -> str:
        if not target:
            return _EXT_USAGE
        info = ext_registry.get(target)
        if info is None:
            available = "、".join(item.name for item in ext_registry.list_exts()) or "无"
            return f"[错误] 没有这个模块：{target}\n可用：{available}"
        if ext_registry.is_enabled(info.name, scope) == enable:
            state = "已启用" if enable else "已停用"
            return f"本群模块 {info.name} 已经{state}，无需重复操作。"
        if not ext_registry.set_enabled(info.name, scope, enable):
            return "[错误] 切换失败：存储不可用。"
        state = "启用" if enable else "停用"
        return f"已在本群{state}模块 {info.name}（{info.description}）。"

    # ----------------- .pack -----------------
    async def pack_command(self, event, rest: str = ""):
        parts = (rest or "").split()
        sub = parts[0].lower() if parts else ""

        if sub in ("", "list", "ls"):
            text = self._pack_list_text()
        elif sub in ("reload", "refresh", "重载"):
            text = self._pack_reload_text()
        else:
            text = _PACK_USAGE

        yield event.plain_result(await self.say(event, text, "ooc"))

    def _pack_list_text(self) -> str:
        discovery = packs.discover()
        if not discovery.packs:
            return (
                "data/packs 下没有数据包。\n"
                "数据包结构：data/packs/<包名>/pack.yaml + systems/ + decks/"
            )
        lines = [f"已加载数据包（{len(discovery.packs)} 个）："]
        for info in discovery.packs:
            if not info.ok:
                lines.append(f"· {info.name} [未加载] {'；'.join(info.errors)}")
                continue
            provides = []
            if info.provides.get("systems"):
                provides.append("系统：" + "、".join(info.provides["systems"]))
            if info.provides.get("decks"):
                provides.append("牌堆：" + "、".join(info.provides["decks"]))
            if info.provides.get("synonyms"):
                provides.append("同义词表")
            detail = f"｜{'；'.join(provides)}" if provides else ""
            author = f" by {info.author}" if info.author else ""
            lines.append(f"· {info.name} v{info.version}{author}{detail}")
            for warning in info.warnings:
                lines.append(f"    ⚠️ {warning}")
        return "\n".join(lines)

    def _pack_reload_text(self) -> str:
        discovery = packs.reload()
        lines = [
            "已重新扫描 data 目录：",
            f"· 系统模板 {len(systems.list_systems())} 个",
            f"· 牌堆 {len(self._deck_count())} 个",
            f"· 数据包 {len(discovery.packs)} 个",
        ]
        errors = list(discovery.errors) + list(systems.errors())
        if errors:
            lines.append("⚠️ 加载过程中的问题：")
            lines.extend(f"· {item}" for item in errors[:10])
        return "\n".join(lines)

    @staticmethod
    def _deck_count():
        try:
            from ..core import decks
        except ImportError:  # pragma: no cover
            from core import decks  # type: ignore
        return decks.list_decks()
