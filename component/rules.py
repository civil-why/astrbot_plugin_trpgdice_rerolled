from typing import List

from .output import get_output, get_config

try:  # 插件包内导入
    from ..core import storage
    from ..core import systems
except ImportError:  # 单测把插件目录当作顶层路径时
    from core import storage  # type: ignore
    from core import systems  # type: ignore

# 从配置获取COC规则配置，确保类型正确
def _get_great_sf_rule_default() -> int:
    value = get_config("coc_rules.default_rule", 2)
    if isinstance(value, int):
        return value
    return 2

def _get_great_sf_rule_str() -> List[str]:
    value = get_config("coc_rules.rule_strings", ["", "严格规则", "COC7版规则", "阶段性规则", "宽松规则"])
    if isinstance(value, list):
        return value
    return ["", "严格规则", "COC7版规则", "阶段性规则", "宽松规则"]

GREAT_SF_RULE_DEFAULT = _get_great_sf_rule_default()
GREAT_SF_RULE_STR = _get_great_sf_rule_str()

# # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # #
#  COC great success/failure rule.                                          #
#  -- 1: strict rule.                                                       #
#        1 => great success, 100 => great failure                           #
#  -- 2: official COC7th rule (default, recommended).                       #
#        for skills < 50:                                                   #
#            1 => great success, 96~100 => great failure                    #
#        for skills >= 50:                                                  #
#            1 => great success, 96~100 => great failure                    #
#  -- 3: phased rule (recommended).                                         #
#        for skills < 50:                                                   #
#            1 => great success, 96~100 => great failure                    #
#        for skills >= 50:                                                  #
#            1~5 => great success, 100 => great failure                     #
#  -- 4: loose rule.                                                        #
#        1~min(5, skill level) => great success, 96~100 => great failure    #
# # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # #

def coc_rule_init():
    """兼容保留：建表由统一存储层（core.storage）负责，这里什么都不做。"""
    return None


def active_system_name(group=None):
    """本群当前游戏系统名（``.sys`` 切换）；读取失败返回 None，走硬编码回落。"""
    try:
        return systems.active_name(group)
    except Exception:
        return None


def _template_range(skill_level, rule, kind, system=None):
    """按系统模板求范围；模板缺失 / 写法非法 / 规则未定义时返回 None（回落硬编码）。"""
    try:
        return systems.range_for(system, rule, kind, skill_level)
    except Exception:
        return None


def great_success_range(skill_level:int, rule:int, system=None)->list:
    '''
    Ask for range of great success in current rule.
    Args:
        skill_level(int): Skill level of ra check.
        system(str): 游戏系统名（None 表示用默认系统模板，模板不可用时回落硬编码）。
    Returns:
        list: The range of great success (if first member is pos), or error info (if neg).
    '''

    templated = _template_range(skill_level, rule, "great_success", system)
    if templated is not None:
        return templated

    def min(a:int, b:int)->int: return a if a < b else b

    res = []

    # get result
    if   rule == 1 or rule == 2:
        res = range(1, 1+1)
    elif rule == 3:
        res = range(1, 1+1) if skill_level < 50 else range(1, 5+1)
    elif rule == 4:
        res = range(1, min(5, skill_level)+1)
    else:
        res = [-2, "InvalidRuleNum"]

    return res

def great_failure_range(skill_level:int, rule:int, system=None)->list:
    '''
    Ask for range of great failure in current rule.
    Args:
        skill_level(int): Skill level of ra check.
        system(str): 游戏系统名（None 表示用默认系统模板，模板不可用时回落硬编码）。
    Returns:
        list: The range of great failure (if first member is pos), or error info (if neg).
    '''

    templated = _template_range(skill_level, rule, "great_failure", system)
    if templated is not None:
        return templated

    res = []

    # get result
    if   rule == 1:
        res = range(100, 100+1)
    elif rule == 2 or rule == 3:
        res = range(96, 100+1) if skill_level < 50 else range(100, 100+1)
    elif rule == 4:
        res = range(96, 100+1)
    else:
        res = [-2, "InvalidRuleNum"]

    return res

def set_great_sf_rule(rule:int, group:str)->int:
    '''
    Change rule # in given group.
    Args:
        rule(int): rule id.
        group(str): 群号 / 会话键。
    Returns:
        int: 1 for succeed, neg number for error.
    '''
    if rule < 1 or rule > 4:
        rule = GREAT_SF_RULE_DEFAULT

    return 1 if storage.set_rule(group, rule) else -1

def get_great_sf_rule(group:str)->int:
    '''
    Ask rule # in given group.
    Args:
        group(str): 群号 / 会话键。
    Returns:
        int: rule id；无记录或读取失败时返回默认规则。
    '''
    value = storage.get_rule(group, None)
    if value is None:
        return GREAT_SF_RULE_DEFAULT
    try:
        rule = int(value)
    except (TypeError, ValueError):
        return GREAT_SF_RULE_DEFAULT
    return rule if 1 <= rule <= 4 else GREAT_SF_RULE_DEFAULT


def modify_coc_great_sf_rule_command(group_id, command: str = " "):
    """
    Check or Modify current great success/failure rule.
    """
    # check command
    rule_set = 0
    if not command:
        command = " "
    if command[0] == "1":
        rule_set = 1
    elif command[0] == "2":
        rule_set = 2
    elif command[0] == "3":
        rule_set = 3
    elif command[0] == "4":
        rule_set = 4
    elif command[0] == "0":
        rule_set = GREAT_SF_RULE_DEFAULT
    else:
        rule_set = -1

    # set rule
    if rule_set > 0:
        set_great_sf_rule(rule_set, str(group_id))
        return get_output("coc_roll.set_rule", rule=GREAT_SF_RULE_STR[rule_set])
    # plain help
    else:
        res_str = (
            "setcoc帮助：\n"
            f"/setcoc 1 → {GREAT_SF_RULE_STR[1]}（大成功1，大失败100）\n"
            f"/setcoc 2 → {GREAT_SF_RULE_STR[2]}（大成功1，阶段性大失败）\n"
            f"/setcoc 3 → {GREAT_SF_RULE_STR[3]}（阶段性大成功，阶段性大失败）\n"
            f"/setcoc 4 → {GREAT_SF_RULE_STR[4]}（大成功1~5，大失败96~100）\n"
            f"/setcoc 0 → 默认规则（当前为{GREAT_SF_RULE_STR[GREAT_SF_RULE_DEFAULT]}）\n"
            f"当前规则：{GREAT_SF_RULE_STR[int(get_great_sf_rule(group_id))]}"
        )
        return res_str
