"""表达式引擎 v2（对应 REDESIGN.md §3.1，对标海豹 dicescript 的子集）。

模块划分：
- preprocessor : 语法预处理（COC 奖惩骰 / 连掷 / @属性 / Fate / keep-drop 语法映射 / 限额校验）
- evaluator    : 基于开源库 ``d20``（Avrae，MIT）求值 + 骰点过程渲染

本包**不依赖 AstrBot**，可独立单测；``d20`` 缺失或表达式不被支持时，
``evaluator.roll()`` 返回 None，由 ``component/dice.py`` 回落 v2 旧正则解析器。
"""

from . import evaluator, preprocessor  # noqa: F401

__all__ = ["evaluator", "preprocessor"]
