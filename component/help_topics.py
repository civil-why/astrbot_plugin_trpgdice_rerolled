"""分主题帮助文案（对应 REDESIGN.md §3.8 / OPTIMIZATION_AND_ESTIMATE.md E7）。

`.help` 无参数输出目录，`.help <主题>` 输出该主题；`.dicehelp` 仍输出完整帮助（向后兼容）。
文案暂不跟随游戏系统切换（等有第二个系统时再做）。
"""

from __future__ import annotations

from typing import Dict, Optional

TOPICS: Dict[str, str] = {
    "r": (
        "【掷骰】\n"
        "`.r 1d100` 掷 1 个 100 面骰\n"
        "`.r 3d6+2d4-1d8` 组合表达式\n"
        "`.r (1d6+2)*2` 支持括号与四则运算\n"
        "`.r 10d6k5` 保留最高 5 个（等同 kh5）\n"
        "`.r 4d6dl1` 去掉最低 1 个\n"
        "`.r 2d20kh1` / `.r 2d20kl1` 取最高/最低\n"
        "`.r 6#4d6k3` 同一表达式连掷 6 次\n"
        "`.r 1d100b2` / `.r 1d100p1` COC 奖励骰 / 惩罚骰\n"
        "`.r 4dF` Fate 骰；`.r 8d10>7` WoD 成功数\n"
        "`.r 1d20+@敏捷/5` 引用人物卡属性\n"
        "`.rd 20 备注` 简化掷骰；`.rh 1d100` 暗骰（私聊发结果）"
    ),
    "st": (
        "【人物卡属性】\n"
        "`.st 力量65` 设置属性（没有卡时自动用昵称建卡）\n"
        "`.st san+5` / `.st hp-2d6` 增减属性（支持骰子公式）\n"
        "`.st 力量70 敏捷60` 批量设置\n"
        "`.st bind` 把当前人物卡绑定到本群（本群检定优先用它）\n"
        "`.st unbind` 解除本群绑定\n"
        "`.st export` 导出当前人物卡 JSON\n"
        "`.st import <JSON>` 导入人物卡"
    ),
    "pc": (
        "【人物卡管理】\n"
        "`.pc create <名称> [属性值]` 创建人物卡\n"
        "`.pc show [属性名]` 显示当前/本群绑定卡\n"
        "`.pc list` 列出所有人物卡\n"
        "`.pc change <名称>` 切换当前人物卡\n"
        "`.pc update <属性名> <值/公式>` 更新属性\n"
        "`.pc delete <名称>` 删除人物卡\n"
        "`.sn` 把当前人物卡同步到群名片"
    ),
    "coc": (
        "【COC 检定】\n"
        "`.ra 侦查 [技能值]` 技能检定\n"
        "`.rab [n] 射击 [技能值]` 奖励骰检定\n"
        "`.rap [n] 闪避 [技能值]` 惩罚骰检定\n"
        "`.en 技能名 [技能值]` 技能成长\n"
        "`.setcoc 1~4` 设置大成功/大失败规则\n"
        "`.coc [数量]` 生成 COC 调查员属性"
    ),
    "san": (
        "【理智】\n"
        "`.sc 1d6/1d10` SAN Check（成功扣 1d6 / 失败扣 1d10）\n"
        "`.sc 1d3 1d6` 空格分隔等同 `/`\n"
        "`.sc 1d8` 仅指定失败损失，成功不扣\n"
        "`.ti` 临时疯狂症状；`.li` 长期疯狂症状"
    ),
    "init": (
        "【先攻】\n"
        "`.ri` 掷先攻（按配置的先攻骰范围）\n"
        "`.ri +3` / `.ri -2` 掷先攻并加减调整值\n"
        "`.ri 12 [角色名]` 直接设定先攻值\n"
        "`.ri 1d20+3 [角色名]` 表达式先攻（支持 `@属性`）\n"
        "`.init` 查看先攻列表；`.init clr` 清空；`.init del [角色名]` 删除\n"
        "`.ed` 结束当前回合\n"
        "先攻表已持久化，重启不丢。"
    ),
    "log": (
        "【跑团日志】\n"
        "`.log new <日志名>` 开始新日志\n"
        "`.log off` 暂停并生成本段小结 + 高光\n"
        "`.log on [日志名]` 恢复日志\n"
        "`.log end` 结束并导出 JSON（兼容染色器）\n"
        "`.log list` / `.log del <名>` / `.log get <名>` / `.log stat [名] [--all]`\n"
        "`.log draw [序号|cover|all]` 用万象画卷把高光画成插图\n"
        "日志开启期间，骰娘的戏外发言会自动包进（ ）且不写入日志。"
    ),
    "bot": (
        "【骰娘开关】\n"
        "`.bot` 查看骰娘简介\n"
        "`.bot on` / `.bot off` 按群独立开关（群内所有人可用）\n"
        "`.bot off all` / `.bot on all` 全局开关（仅骰主）\n"
        "`.dismiss` 让骰娘退出本群\n"
        "群内也可以直接 `@骰娘 .r 1d100` 免前缀触发命令。"
    ),
    "sys": (
        "【游戏系统】\n"
        "`.sys` 查看本群当前系统\n"
        "`.sys list` 列出可用系统\n"
        "`.sys use <名称>` 切换本群系统（占位系统不可切换）\n"
        "大成功/大失败规则仍用 `.setcoc 1~4` 设置。"
    ),
    "ext": (
        "【扩展模块】\n"
        "`.ext` / `.ext list` 列出内置模块与本群开关\n"
        "`.ext on <模块>` / `.ext off <模块>` 按群启停（群内人人可用）\n"
        "目前内置模块：deck（牌堆）。"
    ),
    "draw": (
        "【牌堆】\n"
        "`.draw list` 列出牌堆与本群剩余张数\n"
        "`.draw <牌堆名> [数量]` 不重复抽牌（1~5 张）\n"
        "`.draw reset <牌堆名|all>` 洗回已抽的牌\n"
        "牌堆内容只读：改 data/decks/*.yaml 后用 `.pack reload` 生效。\n"
        "本群没启用时先 `.ext on deck`。"
    ),
    "pack": (
        "【数据包】\n"
        "`.pack list` 列出 data/packs 下的数据包\n"
        "`.pack reload` 重新扫描 data 目录（系统模板 / 牌堆 / 同义词表）\n"
        "数据包结构：data/packs/<包名>/pack.yaml + systems/ + decks/"
    ),
    "perm": (
        "【权限】\n"
        "骰主 = AstrBot 管理员（可在配置 permission.masters 追加 ID）。\n"
        "`.master` 查看骰主说明与自己的身份\n"
        "`.black list` / `.black add <user|group> <ID>` / `.black del <user|group> <ID>` 黑名单（骰主）\n"
        "`.bot off all` / `.bot on all` 全局关闭 / 开启（骰主）\n"
        "本群开关 `.bot on/off` 与 `.ext on/off` 仍是群内人人可用。"
    ),
    "misc": (
        "【其它】\n"
        "`.dnd [数量]` 生成 D&D 冒险者属性\n"
        "`.fireball [环位]` 火球术伤害（3~20 环）\n"
        "`.jrrp` 今日运势\n"
        "`.card` 重新发一张常用指令卡片（入群时会自动发一次）\n"
        "`.dicehelp` 完整帮助；`.help <主题>` 分主题帮助"
    ),
    "card": (
        "【指令卡片】\n"
        "`.card` 重新发送一张「常用指令」图片卡片\n"
        "骰娘被拉进新群时会自动发一次（同一群有冷却，防止反复拉群刷屏）\n"
        "可用配置 `welcome` 调整：是否自动发送 / 是否用图片 / 冷却秒数 / 标题\n"
        "缺少 Pillow 或中文字体时自动回落成纯文本版卡片。"
    ),
}

_ALIASES = {
    "roll": "r",
    "rd": "r",
    "rh": "r",
    "dice": "r",
    "status": "st",
    "ra": "coc",
    "rab": "coc",
    "rap": "coc",
    "en": "coc",
    "setcoc": "coc",
    "sc": "san",
    "ti": "san",
    "li": "san",
    "ri": "init",
    "ed": "init",
    "dismiss": "bot",
    "switch": "bot",
    "dnd": "misc",
    "fireball": "misc",
    "jrrp": "misc",
    "system": "sys",
    "exts": "ext",
    "module": "ext",
    "deck": "draw",
    "packs": "pack",
    "reload": "pack",
    "permission": "perm",
    "black": "perm",
    "master": "perm",
}

INDEX = (
    "【帮助目录】用法：.help <主题>\n"
    "· r    掷骰（含表达式引擎语法）\n"
    "· st   人物卡属性 / 绑卡 / 导入导出\n"
    "· pc   人物卡管理\n"
    "· coc  技能检定与成长\n"
    "· san  理智检定与疯狂\n"
    "· init 先攻\n"
    "· log  跑团日志与配图\n"
    "· bot  骰娘开关与退群\n"
    "· sys  游戏系统切换\n"
    "· ext  扩展模块开关\n"
    "· draw 牌堆\n"
    "· pack 数据包\n"
    "· perm 权限与黑名单\n"
    "· card 常用指令卡片\n"
    "· misc 其它命令\n"
    "完整帮助：.dicehelp"
)


def resolve(name: str) -> Optional[str]:
    """把用户输入的主题名归一化成已存在的主题键。"""
    key = (name or "").strip().lower().lstrip(".。/")
    if not key:
        return None
    key = _ALIASES.get(key, key)
    return key if key in TOPICS else None


def render(name: str = "") -> str:
    """返回帮助文本：空参数返回目录，未知主题返回目录 + 提示。"""
    key = resolve(name)
    if not name or not name.strip():
        return INDEX
    if key is None:
        return f"没有这个主题：{name.strip()}\n\n{INDEX}"
    return TOPICS[key]
