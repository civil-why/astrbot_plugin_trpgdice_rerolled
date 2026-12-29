"""入群指令卡片：把「常用 + 有用」的指令渲染成一张图片。

用途：骰娘被拉进新群时发一张卡片（见 :mod:`handler.welcome_handler`），也可以用
``.card`` 重新索取。图片由 Pillow 现场绘制，不依赖网络、不依赖 AstrBot。

设计取舍：
  * **内容与渲染分离** —— :data:`SECTIONS` 是唯一数据源，:func:`build_text` 产出纯文本
    兜底，:func:`render` 产出 PNG。Pillow 或中文字体缺失时自动回落纯文本，不会静默失败。
  * **不引入新依赖** —— Pillow 已在 AstrBot 的 requirements 里（pillow>=11.2.1）。
  * **不引入 describe_yourself 插件** —— 它只发纯文本、且与本插件的入群事件会重复触发。
  * 指令文案与 ``component/help_topics.py`` 保持一致；改动这里请同步那边。
"""

from __future__ import annotations

import os
from typing import Any, Callable, List, Optional, Sequence, Tuple

# (小节标题, ((指令, 说明), ...))
SECTIONS: Tuple[Tuple[str, Tuple[Tuple[str, str], ...]], ...] = (
    (
        "掷骰",
        (
            (".r 1d100", "掷 1 个 100 面骰"),
            (".r 3d6+2", "组合表达式，支持四则与括号"),
            (".r 2d20kh1", "取最高 kh / 取最低 kl / 去最低 dl"),
            (".r 1d100b2", "COC 奖励骰 b，惩罚骰把 b 换成 p"),
            (".r 1d20+@敏捷/5", "引用人物卡属性参与运算"),
            (".rd 20 备注", "简化掷骰，数字后面是备注"),
            (".rh 1d100", "暗骰，结果私聊发给你"),
        ),
    ),
    (
        "人物卡",
        (
            (".st 力量65", "设置属性（没有卡时自动建卡）"),
            (".st san+5", "增减属性，支持 .st hp-2d6 这类骰子公式"),
            (".pc show", "查看当前卡 / 本群绑定的卡"),
            (".pc list", "列出你的全部人物卡"),
            (".st bind", "把当前卡绑定到本群，检定优先用它"),
            (".sn", "把血量 / 理智 / 敏捷同步到群名片"),
        ),
    ),
    (
        "检定与理智",
        (
            (".ra 侦查 50", "技能检定（不填技能值就读人物卡）"),
            (".rab 2 侦查", "带 2 个奖励骰检定"),
            (".rap 1 聆听", "带惩罚骰检定"),
            (".en 侦查", "技能成长检定"),
            (".sc 1d3/1d9", "理智检定，成功扣 1d3，失败扣 1d9"),
            (".ti / .li", "临时 / 长期疯狂症状"),
        ),
    ),
    (
        "先攻与日志",
        (
            (".ri 1d20+3 角色名", "加入先攻（支持表达式与 @属性）"),
            (".init", "查看先攻顺序"),
            (".ed", "结束当前回合"),
            (".log new <名称>", "开始记录跑团日志"),
            (".log end", "结束并导出日志"),
        ),
    ),
    (
        "其它",
        (
            (".coc", "生成 COC 调查员"),
            (".jrrp", "今日运势"),
            (".draw <牌堆名>", "抽牌，先用 .draw list 看有哪些牌堆"),
            (".help", "分主题帮助目录"),
            (".dicehelp", "完整帮助"),
            (".bot off / .bot on", "本群开关骰娘"),
        ),
    ),
)

DEFAULT_TITLE = "常用指令"
DEFAULT_SUBTITLE = "大家好！下面是常用指令，直接发在群里即可。"
FOOTER = "完整帮助 .dicehelp ｜ 分主题 .help <主题> ｜ 指令前缀 . 。 /"

_COMPONENT_DIR = os.path.dirname(os.path.abspath(__file__))
CARD_PATH = os.path.normpath(os.path.join(_COMPONENT_DIR, "..", "data", "welcome_card.png"))

# 卡片视觉参数
CARD_WIDTH = 780
PAD = 40
HEADER_HEIGHT = 118
BG = (244, 245, 250)
CARD_BG = (255, 255, 255)
ACCENT = (72, 92, 168)
TEXT = (40, 44, 52)
MUTED = (122, 128, 142)
CHIP_BG = (233, 237, 252)
CHIP_TEXT = (48, 64, 150)
LINE = (226, 229, 238)

# 中文字体候选（按顺序尝试）。可用环境变量 TRPGDICE_FONT 强制指定。
_REGULAR_FONTS = (
    "C:/Windows/Fonts/msyh.ttc",
    "C:/Windows/Fonts/simhei.ttf",
    "C:/Windows/Fonts/simsun.ttc",
    "C:/Windows/Fonts/Deng.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
    "/System/Library/Fonts/PingFang.ttc",
    "/System/Library/Fonts/STHeiti Light.ttc",
    "/Library/Fonts/Arial Unicode.ttf",
)
_BOLD_FONTS = (
    "C:/Windows/Fonts/msyhbd.ttc",
    "C:/Windows/Fonts/simhei.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/noto-cjk/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
    "/System/Library/Fonts/PingFang.ttc",
)

_TOKEN_STICKY = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._+-*/@#<>=()")


# ----------------- 字体 -----------------


def find_font(bold: bool = False) -> Optional[str]:
    """返回一个可用的中文字体路径；找不到返回 None。"""
    forced = str(os.environ.get("TRPGDICE_FONT", "") or "").strip()
    if forced and os.path.isfile(forced):
        return forced

    for candidate in (_BOLD_FONTS if bold else ()) + _REGULAR_FONTS:
        if candidate and os.path.isfile(candidate):
            return candidate
    return None


def available() -> bool:
    """当前环境能否渲染出图片（Pillow + 中文字体都在）。"""
    try:
        import PIL  # noqa: F401
    except Exception:
        return False
    return find_font() is not None


# ----------------- 纯文本兜底 -----------------


def build_text(title: str = "", subtitle: str = "") -> str:
    """纯文本版指令卡片（Pillow / 字体缺失时使用）。"""
    head = (title or "").strip() or DEFAULT_TITLE
    lines: List[str] = [f"【{head}】"]
    sub = (subtitle or "").strip() or DEFAULT_SUBTITLE
    if sub:
        lines.append(sub)

    for section_title, rows in SECTIONS:
        lines.append("")
        lines.append(f"▸ {section_title}")
        for cmd, desc in rows:
            lines.append(f"  {cmd}  ——  {desc}")

    lines.append("")
    lines.append(FOOTER)
    return "\n".join(lines)


# ----------------- 图片渲染 -----------------


def _tokens(text: str) -> List[str]:
    """把文本切成 token：连续的 ASCII 单词不拆，其余按字符。"""
    out: List[str] = []
    buf = ""
    for ch in text:
        if ch in _TOKEN_STICKY:
            buf += ch
            continue
        if buf:
            out.append(buf)
            buf = ""
        out.append(ch)
    if buf:
        out.append(buf)
    return out


def _wrap(text: str, max_width: float, measure: Callable[[str], float]) -> List[str]:
    """按像素宽度折行；连续 ASCII 单词尽量不拆，单个 token 就超宽时逐字符硬拆。"""
    lines: List[str] = []
    for para in str(text or "").split("\n"):
        current = ""
        for token in _tokens(para):
            if len(token) > 1 and measure(token) > max_width:
                # 单个 token 比整行还宽：只能逐字符拆，否则会溢出卡片
                for ch in token:
                    trial = current + ch
                    if current and measure(trial) > max_width:
                        lines.append(current.rstrip())
                        current = ch
                    else:
                        current = trial
                continue
            trial = current + token
            if current and measure(trial) > max_width:
                lines.append(current.rstrip())
                current = "" if token == " " else token
            else:
                current = trial
        lines.append(current.rstrip())
    return lines or [""]


def render(path: Optional[str] = None, title: str = "", subtitle: str = "") -> Optional[str]:
    """把指令卡片渲染成 PNG，返回文件路径；无法渲染时返回 None。

    任何失败（没装 Pillow、没有中文字体、磁盘只读……）都返回 None，
    调用方应当回落 :func:`build_text`。
    """
    try:
        from PIL import Image, ImageDraw, ImageFont
    except Exception:
        return None

    regular = find_font(bold=False)
    if not regular:
        return None
    bold = find_font(bold=True) or regular

    def font(size: int, is_bold: bool = False):
        return ImageFont.truetype(bold if is_bold else regular, size)

    try:
        f_title = font(32, True)
        f_sub = font(18)
        f_section = font(22, True)
        f_cmd = font(19, True)
        f_desc = font(19)
        f_foot = font(15)

        probe = ImageDraw.Draw(Image.new("RGB", (8, 8)))

        def measure(text: str, fnt) -> float:
            try:
                return float(probe.textlength(text, font=fnt))
            except Exception:
                box = fnt.getbbox(text)
                return float(box[2] - box[0])

        inner = CARD_WIDTH - PAD * 2
        widest_cmd = max(measure(cmd, f_cmd) for _, rows in SECTIONS for cmd, _ in rows)
        cmd_col = int(min(widest_cmd + 30, inner * 0.46))
        desc_x = PAD + cmd_col + 16
        desc_w = CARD_WIDTH - PAD - desc_x

        # ---- 预排版：先算总高度，再一次性建图 ----
        plan: List[tuple] = []
        y = HEADER_HEIGHT + 30
        for section_title, rows in SECTIONS:
            plan.append(("section", section_title, y))
            y += 40
            for cmd, desc in rows:
                lines = _wrap(desc, desc_w, lambda t, f=f_desc: measure(t, f))
                row_h = max(len(lines) * 27, 34)
                plan.append(("row", cmd, lines, y, row_h))
                y += row_h + 10
            y += 16

        footer_y = y + 4
        total_h = footer_y + 34 + PAD

        image = Image.new("RGB", (CARD_WIDTH, total_h), BG)
        draw = ImageDraw.Draw(image)

        # 卡片底板
        draw.rounded_rectangle(
            (12, 12, CARD_WIDTH - 12, total_h - 12),
            radius=18,
            fill=CARD_BG,
            outline=LINE,
            width=2,
        )
        # 头部色块
        draw.rounded_rectangle((12, 12, CARD_WIDTH - 12, HEADER_HEIGHT), radius=18, fill=ACCENT)
        draw.rectangle((12, HEADER_HEIGHT - 20, CARD_WIDTH - 12, HEADER_HEIGHT), fill=ACCENT)

        head = (title or "").strip() or DEFAULT_TITLE
        sub = (subtitle or "").strip() or DEFAULT_SUBTITLE
        draw.text((PAD, 34), head, font=f_title, fill=(255, 255, 255))
        draw.text((PAD, 80), sub, font=f_sub, fill=(220, 226, 248))

        for item in plan:
            if item[0] == "section":
                _, section_title, top = item
                draw.rounded_rectangle(
                    (PAD, top + 4, PAD + 5, top + 26), radius=2, fill=ACCENT
                )
                draw.text((PAD + 16, top), section_title, font=f_section, fill=ACCENT)
                continue

            _, cmd, lines, top, row_h = item
            draw.rounded_rectangle(
                (PAD, top + 1, PAD + cmd_col, top + 33),
                radius=8,
                fill=CHIP_BG,
            )
            draw.text((PAD + 14, top + 4), cmd, font=f_cmd, fill=CHIP_TEXT)
            for index, line in enumerate(lines):
                draw.text((desc_x, top + 4 + index * 27), line, font=f_desc, fill=TEXT)

        draw.line((PAD, footer_y - 10, CARD_WIDTH - PAD, footer_y - 10), fill=LINE, width=1)
        draw.text((PAD, footer_y + 6), FOOTER, font=f_foot, fill=MUTED)

        target = path or CARD_PATH
        folder = os.path.dirname(target)
        if folder:
            os.makedirs(folder, exist_ok=True)
        tmp = f"{target}.tmp"
        image.save(tmp, format="PNG")
        os.replace(tmp, target)
        return target
    except Exception as exc:  # 渲染失败不影响骰娘正常工作
        print(f"[TRPGDice] 渲染入群指令卡片失败: {exc}")
        return None


def sections() -> Sequence[Tuple[str, Tuple[Tuple[str, str], ...]]]:
    """只读访问指令数据（测试 / 其它模块使用）。"""
    return SECTIONS


# ----------------- 入群判定与冷却（纯逻辑，供 handler 调用） -----------------

NOTICE_GROUP_INCREASE = "group_increase"
DEFAULT_COOLDOWN = 300
_KEEP_SECONDS = 60 * 60 * 24 * 30  # 超过 30 天的发送记录直接清掉，避免无限增长


def notice_field(source: Any, name: str) -> Any:
    """从 OneBot 原始事件里取字段，兼容 dict 与对象两种形态。"""
    if source is None:
        return None
    if isinstance(source, dict):
        return source.get(name)
    return getattr(source, name, None)


def is_bot_join(raw: Any, self_id: Any) -> bool:
    """判断这条 notice 是不是「骰娘自己入群」。

    只认 ``notice_type == group_increase`` 且 ``user_id == self_id``；
    普通群成员入群、退群、撤回等一律返回 False。
    """
    if notice_field(raw, "notice_type") != NOTICE_GROUP_INCREASE:
        return False
    joined = notice_field(raw, "user_id")
    if joined is None or self_id in (None, ""):
        return False
    return str(joined) == str(self_id)


def should_send(
    records: Any,
    group_id: str,
    now: int,
    cooldown: int = DEFAULT_COOLDOWN,
    keep_seconds: int = _KEEP_SECONDS,
) -> Tuple[bool, Any]:
    """冷却判定。

    Args:
        records: 统一存储层里读到的 ``{群号: 上次发送时间戳}``，脏数据会被容错处理。
        group_id: 当前群号。
        now: 当前时间戳（秒）。
        cooldown: 同一群两次发送的最小间隔；<= 0 表示不限制。
        keep_seconds: 超过这个时间的记录会被清掉。

    Returns:
        ``(是否允许发送, 需要写回的新 records)``。不限制（cooldown <= 0）时原样返回
        ``records``，调用方用 ``updated is records`` 判断是否需要落盘。
    """
    data = dict(records) if isinstance(records, dict) else {}
    if cooldown <= 0:
        return True, records

    try:
        last = int(data.get(str(group_id)))
    except (TypeError, ValueError):
        last = None
    if last is not None and now - last < cooldown:
        return False, data

    data[str(group_id)] = int(now)
    pruned = {}
    for key, value in data.items():
        try:
            stamp = int(value)
        except (TypeError, ValueError):
            continue
        if now - stamp < keep_seconds:
            pruned[str(key)] = stamp
    return True, pruned

