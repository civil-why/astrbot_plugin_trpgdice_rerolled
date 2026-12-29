"""权限指令 Mixin（P2 权限体系）。

骰主 = AstrBot 管理员（``event.is_admin()``）+ 配置 ``permission.masters`` 追加的 ID。

- ``.master``                 查看骰主说明与自己的身份（任何人可看）
- ``.black`` / ``.black list``  查看黑名单（骰主）
- ``.black add <user|group> <ID>`` / ``.black del <user|group> <ID>``  增删黑名单（骰主）
- ``.bot off all`` / ``.bot on all``  全局关闭 / 开启（骰主）

**本群开关 ``.bot on/off`` 不受权限限制**，保持群内人人可用。
"""

from __future__ import annotations

from ..component import bot_switch

try:  # 插件包内导入
    from ..core import permission
except ImportError:  # 单测把插件目录当作顶层路径时
    from core import permission  # type: ignore

_BLACK_USAGE = (
    "[提示] .black 用法：\n"
    ".black list                  查看黑名单\n"
    ".black add <user|group> <ID> 加入黑名单\n"
    ".black del <user|group> <ID> 移出黑名单\n"
    "命中黑名单的用户 / 群，骰娘会直接忽略其所有指令。"
)

_NOT_MASTER = "[错误] 只有骰主（AstrBot 管理员）可以用这个命令。"

_ERROR_TEXT = {
    "bad_kind": "[错误] 第一个参数必须是 user 或 group。",
    "bad_value": "[错误] 缺少要操作的 ID。",
    "exists": "[提示] 已经在黑名单里了。",
    "missing": "[提示] 不在黑名单里。",
    "storage_error": "[错误] 操作失败：存储不可用。",
}


class PermissionMixin:

    # ----------------- .master -----------------
    async def master_command(self, event):
        is_master = permission.is_master(event)
        extra = permission.extra_masters()
        lines = [
            "【骰主】骰主 = AstrBot 管理员" + (f" + 配置追加的 {len(extra)} 个 ID" if extra else ""),
            f"你当前{'是' if is_master else '不是'}骰主。",
            "骰主可用命令：",
            "· .bot off all / .bot on all  全局关闭 / 开启骰娘",
            "· .black add|del|list        黑名单管理",
            "普通群成员仍可用：.bot on / .bot off（本群开关）、.ext on / .ext off、.dismiss。",
        ]
        yield event.plain_result(await self.say(event, "\n".join(lines), "ooc"))

    # ----------------- .black -----------------
    async def black_command(self, event, rest: str = ""):
        if not permission.is_master(event):
            yield event.plain_result(await self.say(event, _NOT_MASTER, "ooc"))
            return

        parts = (rest or "").split()
        sub = parts[0].lower() if parts else "list"

        if sub in ("list", "ls", ""):
            data = permission.list_all()
            users = "、".join(data["users"]) or "无"
            groups = "、".join(data["groups"]) or "无"
            text = f"【黑名单】\n用户：{users}\n群：{groups}"
        elif sub in ("add", "del", "remove", "delete"):
            kind = parts[1] if len(parts) > 1 else ""
            value = parts[2] if len(parts) > 2 else ""
            ok, code = (
                permission.add(kind, value)
                if sub == "add"
                else permission.remove(kind, value)
            )
            if not ok:
                text = _ERROR_TEXT.get(code, "[错误] 操作失败。")
            else:
                bucket = "用户" if permission.bucket(kind) == "users" else "群"
                action = "加入" if sub == "add" else "移出"
                text = f"已把{bucket} {value} {action}黑名单。"
        else:
            text = _BLACK_USAGE

        yield event.plain_result(await self.say(event, text, "ooc"))

    # ----------------- .bot off all / on all -----------------
    async def bot_global_switch(self, event, enable: bool):
        if not permission.is_master(event):
            yield event.plain_result(await self.say(event, _NOT_MASTER, "ooc"))
            return

        if not bot_switch.set_global_enabled(enable, updated_by=event.get_sender_id()):
            yield event.plain_result(
                await self.say(event, "[错误] 全局开关写入失败：存储不可用。", "ooc")
            )
            return

        if enable:
            text = "已全局开启骰娘（各群恢复各自的开关状态）。"
        else:
            text = "已全局关闭骰娘：所有群 / 私聊都不再响应，只有骰主 .bot on all 能恢复。"
        yield event.plain_result(await self.say(event, text, "ooc"))
