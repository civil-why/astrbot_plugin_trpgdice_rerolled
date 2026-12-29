"""命令解析工具（对应 OPTIMIZATION_AND_ESTIMATE.md E3「解析降级为工具函数」）。

只提供几样东西：前缀剥离、命令词切分、引号感知分词 + Args 游标、
掷骰表达式切分、技能检定参数解析。不做「管线架构」，
router 内部按需调用，逐个命令替换旧正则。
"""

from __future__ import annotations

import re
from typing import List, NamedTuple, Optional, Tuple

# 与 v2 保持一致的唤醒前缀
PREFIXES: Tuple[str, ...] = (".", "。", "/")

_CMD_RE = re.compile(r"^([a-zA-Z]+)")


def has_prefix(message: str) -> bool:
    """消息是否以唤醒前缀开头。"""
    return bool(message) and message.startswith(PREFIXES)


def strip_prefix(message: str) -> Tuple[bool, str]:
    """剥离唤醒前缀，返回 (是否有前缀, 剩余文本)。"""
    if not message:
        return False, ""
    for prefix in PREFIXES:
        if message.startswith(prefix):
            return True, message[len(prefix):]
    return False, message


def split_command(rest: str) -> Tuple[str, str]:
    """从已剥离前缀的文本中取出命令词与其余原文。

    返回 (命令词小写, 剩余原文)。没有命令词时返回 ("", 原文)。
    """
    text = rest or ""
    match = _CMD_RE.match(text)
    if not match:
        return "", text.strip()
    return match.group(1).lower(), text[match.end():].strip()


def tokenize(text: str) -> List[str]:
    """引号感知分词：``"..."`` / ``'...'`` 内的空白不切分，引号本身被丢弃。"""
    tokens: List[str] = []
    buf: List[str] = []
    quote: Optional[str] = None

    for ch in text or "":
        if quote:
            if ch == quote:
                quote = None
            else:
                buf.append(ch)
            continue
        if ch in ("\"", "'"):
            quote = ch
            continue
        if ch.isspace():
            if buf:
                tokens.append("".join(buf))
                buf = []
            continue
        buf.append(ch)

    if buf:
        tokens.append("".join(buf))
    return tokens


class Args:
    """命令参数的游标式读取器，取代「每个命令各写一套正则」。"""

    def __init__(self, text: str = ""):
        self._tokens: List[str] = tokenize(text)
        self._pos = 0

    # ---- 状态 ----
    @property
    def tokens(self) -> List[str]:
        return list(self._tokens)

    @property
    def empty(self) -> bool:
        return self._pos >= len(self._tokens)

    def __len__(self) -> int:
        return len(self._tokens)

    # ---- 读取 ----
    def peek(self, offset: int = 0) -> str:
        index = self._pos + offset
        if 0 <= index < len(self._tokens):
            return self._tokens[index]
        return ""

    def next_str(self, default: str = "") -> str:
        if self.empty:
            return default
        value = self._tokens[self._pos]
        self._pos += 1
        return value

    def next_int(self, default: Optional[int] = None) -> Optional[int]:
        value = self.next_str("")
        if not value:
            return default
        try:
            return int(value)
        except (TypeError, ValueError):
            return default

    def rest(self) -> str:
        """返回并消费剩余全部 token（以单空格拼接）。"""
        if self.empty:
            return ""
        value = " ".join(self._tokens[self._pos:])
        self._pos = len(self._tokens)
        return value

    def remaining(self) -> List[str]:
        """返回剩余 token 的副本（不消费）。"""
        return list(self._tokens[self._pos:])


# --------------------------------------------------------------------------- #
# 掷骰表达式 / 备注切分
# --------------------------------------------------------------------------- #
# v2 用一条窄正则切「表达式 / 备注」，只认 NdM、kN、+-*，
# 导致 kh1 / dl1 / b2 / 4dF / 8d10>7 / @属性 / 括号 在到达引擎前就被截断成备注。
# 这里改成状态机：只在「需要操作数 / 需要运算符」的位置消费 token，其余一律算备注。

_DICE_TERM_RE = re.compile(r"\d*[dD]\d+")
_FATE_TERM_RE = re.compile(r"\d*[dD][fF]")
_SELECTOR_RE = re.compile(
    r"(?:[kKpP][lhLH]?\d+|[dD][lhLH]\d+|[bBpP]\d+|ro[<>=]\d+|r(?:r|o|a)\d+|mi\d+|ma\d+)"
)
_ATTR_TOKEN_RE = re.compile(r"@[\u4e00-\u9fa5a-zA-Z_][\u4e00-\u9fa5a-zA-Z0-9_]*")
_NUMBER_RE = re.compile(r"\d+")
_CMP_RE = re.compile(r"[<>]=?-?\d+")
_REPEAT_PREFIX_RE = re.compile(r"\d+#")
_HAS_DICE_RE = re.compile(r"\d*[dD](?:\d+|[fF])")
_OPERATOR_CHARS = "+-*/xX"


def _match_operand(text: str, pos: int) -> Optional[int]:
    """在 pos 处匹配一个操作数（骰子 / 属性 / 数字 / 左括号），返回结束位置或 None。"""
    for pattern in (_DICE_TERM_RE, _FATE_TERM_RE, _ATTR_TOKEN_RE, _NUMBER_RE):
        match = pattern.match(text, pos)
        if not match:
            continue
        end = match.end()
        if pattern is _DICE_TERM_RE or pattern is _FATE_TERM_RE:
            while True:  # 骰子后面可以跟一串选择器（kh1、dl1、b2、ro<3 …）
                selector = _SELECTOR_RE.match(text, end)
                if not selector:
                    break
                end = selector.end()
        return end
    if text[pos:pos + 1] == "(":
        return pos + 1
    return None


def split_roll_expr(text: str) -> Tuple[str, str]:
    """把「表达式 + 备注」切开，返回 (表达式, 备注)。

    只在语法上成立的位置消费 token：备注里的数字、中文、英文都不会被吞进表达式。
    """
    text = text or ""
    pos = 0
    depth = 0
    safe_pos = 0  # 最近一次括号配平的位置，括号没闭合时回退到这里
    expect_operand = True

    repeat = _REPEAT_PREFIX_RE.match(text)
    if repeat:
        pos = repeat.end()
        # v2 兼容：N#b / N#p（奖励骰 / 惩罚骰简写）
        if text[pos:pos + 1] in ("b", "B", "p", "P"):
            pos += 1
            expect_operand = False
        safe_pos = pos

    while pos < len(text):
        if expect_operand:
            if text[pos] == "(":
                # 左括号本身不是操作数：进入括号后仍然期待操作数
                depth += 1
                pos += 1
                continue
            end = _match_operand(text, pos)
            if end is None:
                break
            pos = end
            expect_operand = False
            if depth == 0:
                safe_pos = pos
            continue

        char = text[pos]
        if char == ")":
            if depth <= 0:
                break
            depth -= 1
            pos += 1
            if depth == 0:
                safe_pos = pos
            continue
        cmp_match = _CMP_RE.match(text, pos)
        if cmp_match:  # WoD 成功数 / d20 比较运算
            pos = cmp_match.end()
            safe_pos = pos
            continue
        if char in _OPERATOR_CHARS:
            if _match_operand(text, pos + 1) is None:
                break  # 末尾的运算符属于备注
            pos += 1
            expect_operand = True
            continue
        break

    if depth != 0:  # 括号没闭合：只保留配平的前缀，其余算备注
        pos = safe_pos

    return text[:pos], text[pos:]


def has_dice(expr: str) -> bool:
    """表达式里是否至少有一个骰子项（NdM / NdF）。"""
    return bool(_HAS_DICE_RE.search(expr or ""))


# --------------------------------------------------------------------------- #
# 技能检定参数解析（.ra / .rab / .rap / .en）
# --------------------------------------------------------------------------- #
# v2 在 router 里用「去空格全文 + 固定偏移 message[2:]」算出干净的技能名 expr，
# 但分发时传给 handler 的却是 expr_raw（命令词之后的原文），于是
# `.ra 侦查 50` 的技能名变成「侦查 50」、`.rab 2 侦查 50` 变成「2 侦查 50」。
# 这里把解析收敛成一个纯函数：语义与 v2 一致，但技能名保留内部空格。

_SKILL_TRAILING_NUM_RE = re.compile(r"(\d[\d\s]*)$")
_SKILL_FIRST_NUM_RE = re.compile(r"\d+")


class SkillArg(NamedTuple):
    """技能检定参数解析结果。"""

    cmd: str  # 归一化后的命令词：ra / rab / rap / en
    name: str  # 技能名（不含尾随技能值与奖惩骰数）
    skill_value: Optional[str]  # 显式给出的技能值；None 表示读卡
    dice_count: str  # 奖惩骰数（仅 rab / rap 有意义）


def split_skill_arg(
    rest: str,
    cmd: str = "ra",
    allow_bonus_penalty: bool = True,
) -> SkillArg:
    """解析技能检定命令的参数。

    Args:
        rest: 命令词之后的原文（保留空格）。
        cmd: router 识别出的命令词。
        allow_bonus_penalty: 是否识别 ``.ra b2 侦查`` 这种把奖惩骰写在参数里的写法
            （``.en`` 不支持，与 v2 一致）。

    Returns:
        :class:`SkillArg`。技能名不再包含尾随的技能值与奖惩骰数。
    """
    text = (rest or "").strip()
    dice_count = "1"

    if allow_bonus_penalty and cmd[:2] == "ra" and cmd not in ("rd", "rh"):
        # v2 兼容：.ra b2 侦查 / .ra p 聆听
        if cmd == "ra" and text[:1] in ("b", "p"):
            cmd = "ra" + text[0]
            text = text[1:].strip()
        # v2 兼容：.rabbit / .rapid 这类多写了几字母的命令词，v2 会按第 3 个字母归一化
        elif cmd[2:3] in ("b", "p"):
            cmd = "ra" + cmd[2]

    # 尾随数字是显式技能值（允许数字之间有空格，与 v2 去空格后取尾部数字等价）
    skill_value: Optional[str] = None
    match = _SKILL_TRAILING_NUM_RE.search(text)
    if match:
        skill_value = re.sub(r"\s+", "", match.group(1))
        text = text[:match.start()].strip()

    # 奖惩骰数：技能名里第一个数字串（v2 行为）
    if cmd in ("rab", "rap"):
        count_match = _SKILL_FIRST_NUM_RE.search(text)
        if count_match:
            dice_count = count_match.group()
            text = text[count_match.end():].strip()

    if text.isdigit():
        skill_value = text
    if not text and skill_value:
        text = skill_value

    return SkillArg(cmd, text, skill_value, dice_count)
