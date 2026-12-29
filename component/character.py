import os
import json
import uuid
import random
import re

from .output import get_output

try:  # 插件包内导入
    from ..core import storage
    from ..core import synonyms
except ImportError:  # 单测把插件目录当作顶层路径时
    from core import storage  # type: ignore
    from core import synonyms  # type: ignore

# 人物卡名称：仅允许中英文、数字、空格、下划线和连字符，最长 40 字
_NAME_PATTERN = re.compile(r'^[\u4e00-\u9fa5a-zA-Z0-9 _\-]{1,40}$')
# 属性名：同上，最长 20 字
_ATTR_PATTERN = re.compile(r'^[\u4e00-\u9fa5a-zA-Z0-9_]{1,20}$')

PLUGIN_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_FOLDER = os.path.join(PLUGIN_DIR, "..", "chara_data")

EXPORT_VERSION = 1


def get_user_folder(user_id: str):
    """
    获取用户的人物卡存储文件夹路径，不存在则自动创建。
    """
    folder = os.path.join(DATA_FOLDER, str(user_id))
    os.makedirs(folder, exist_ok=True)
    return folder

def get_all_characters(user_id: str):
    """
    获取用户所有人物卡，返回 {人物卡名: 人物卡id} 字典。
    """
    folder = get_user_folder(user_id)
    characters = {}
    for filename in os.listdir(folder):
        if filename.endswith(".json"):
            path = os.path.join(folder, filename)
            try:
                with open(path, "r", encoding="utf-8") as f:
                    data = json.load(f)
            except (OSError, ValueError):
                continue
            if not isinstance(data, dict):
                continue
            name = data.get("name")
            chara_id = data.get("id")
            if not name or not chara_id:
                continue
            characters[name] = chara_id
    return characters

def get_character_file(user_id: str, chara_id: str):
    """
    获取指定人物卡的文件路径。
    """
    return os.path.join(get_user_folder(user_id), f"{chara_id}.json")

def get_current_character_file(user_id: str):
    """
    获取当前选中人物卡的记录文件路径。
    """
    return os.path.join(get_user_folder(user_id), "current.txt")

def get_current_character_id(user_id: str):
    """
    获取当前选中的人物卡ID。
    """
    path = get_current_character_file(user_id)
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            return f.read().strip()
    return None

def get_current_character(user_id: str):
    """
    获取当前选中的人物卡数据（字典），没有则返回None。
    """
    chara_id = get_current_character_id(user_id)
    if not chara_id:
        return None
    return load_character(user_id, chara_id)

def set_current_character(user_id: str, chara_id: str):
    """
    设置当前选中的人物卡ID，写入current.txt。
    """
    with open(get_current_character_file(user_id), "w", encoding="utf-8") as f:
        f.write(chara_id if chara_id is not None else "")

def load_character(user_id: str, chara_id: str):
    """
    加载指定人物卡的数据（字典），不存在则返回None。
    """
    if not chara_id:
        return None
    path = get_character_file(user_id, chara_id)
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return None
    return None

def save_character(user_id: str, chara_id: str, data: dict):
    """
    保存人物卡数据到文件（原子写：tmp + os.replace）。

    v3 起不再做「同义词写时复制」：属性读取走 core.synonyms 读时归一化，
    写入时由 set_attr_value 只同步该卡里已存在的同义词键。
    """
    path = get_character_file(user_id, chara_id)
    tmp_path = path + ".tmp"
    try:
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=4, ensure_ascii=False)
        os.replace(tmp_path, path)
    except OSError:
        if os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass
        raise


# ----------------- 属性读写（同义词归一化） -----------------

def resolve_attr_key(attributes: dict, key: str):
    """返回该卡中与 key 同义且实际存在的键；不存在返回 None。"""
    return synonyms.resolve_key(attributes, key)


def get_attr_value(attributes: dict, key: str, default=None):
    """按同义词归一化读取属性值。"""
    return synonyms.get_value(attributes, key, default)


def set_attr_value(attributes: dict, key: str, value, allow_new: bool = False):
    """写入属性值并同步该卡中已存在的同义词键；返回实际写入的键名或 None。"""
    return synonyms.set_value(attributes, key, value, allow_new=allow_new)


def get_skill_value(user_id: str, skill_name: str):
    """
    获取当前选中人物卡的某项技能值，不存在则返回0。
    """
    chara_data = get_current_character(user_id)
    if not chara_data:
        return 0
    value = get_attr_value(chara_data.get("attributes", {}), skill_name, 0)
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


# ----------------- 群内绑卡 / 会话解析 -----------------

def resolve_character_id(user_id: str, group_id=None):
    """检定用卡解析顺序：群内绑定卡 → 用户当前卡 → None。"""
    if group_id:
        bound = storage.get_binding(group_id, user_id)
        if bound:
            if load_character(user_id, bound):
                return bound
            # 绑定的卡已被删除：清理失效绑定
            storage.delete_binding(group_id, user_id)
    return get_current_character_id(user_id)


def get_character_for_session(user_id: str, group_id=None):
    """按会话（群）解析人物卡数据；没有则返回 None。"""
    chara_id = resolve_character_id(user_id, group_id)
    if not chara_id:
        return None
    return load_character(user_id, chara_id)


def get_skill_value_for_session(user_id: str, skill_name: str, group_id=None):
    """按会话解析技能值（群绑卡优先），不存在返回 0。"""
    chara_data = get_character_for_session(user_id, group_id)
    if not chara_data:
        return 0
    value = get_attr_value(chara_data.get("attributes", {}), skill_name, 0)
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def get_character_name_for_session(user_id: str, group_id=None):
    """按会话解析人物卡名；没有人物卡时返回 None。"""
    chara_data = get_character_for_session(user_id, group_id)
    if not chara_data:
        return None
    name = str(chara_data.get("name") or "").strip()
    return name or None


def make_attr_resolver(user_id: str, group_id=None):
    """构造表达式引擎的 @属性 解析器。"""
    def resolver(key: str):
        chara_data = get_character_for_session(user_id, group_id)
        if not chara_data:
            return None
        value = get_attr_value(chara_data.get("attributes", {}), key, None)
        if value is None:
            return None
        try:
            return int(value)
        except (TypeError, ValueError):
            return None

    return resolver


def bind_current_character(user_id: str, group_id):
    """把当前人物卡绑定到本群，返回 (是否成功, 提示文本)。"""
    if not group_id:
        return False, "绑卡只能在群聊中使用。"
    chara_id = get_current_character_id(user_id)
    if not chara_id:
        return False, "未选择人物卡（先用 .pc change 切换）。"
    data = load_character(user_id, chara_id)
    if not data:
        return False, f"人物卡 ID {chara_id} 不存在。"
    if not storage.set_binding(group_id, user_id, chara_id):
        return False, "写入绑定失败（存储不可用）。"
    return True, f"已把人物卡「{data.get('name', '')}」绑定到本群，本群检定默认使用它。"


def unbind_character(user_id: str, group_id):
    """解除本群绑卡，返回 (是否成功, 提示文本)。"""
    if not group_id:
        return False, "解绑只能在群聊中使用。"
    if not storage.get_binding(group_id, user_id):
        return False, "本群没有绑定人物卡。"
    storage.delete_binding(group_id, user_id)
    return True, "已解除本群的人物卡绑定，恢复使用全局当前卡。"


# ----------------- 导入 / 导出 -----------------

def export_character(user_id: str, chara_id: str = None):
    """导出人物卡为可分发的字典；没有卡返回 None。"""
    chara_id = chara_id or get_current_character_id(user_id)
    if not chara_id:
        return None
    data = load_character(user_id, chara_id)
    if not data:
        return None
    return {
        "plugin": "astrbot_plugin_trpgdice_rerolled",
        "version": EXPORT_VERSION,
        "character": {
            "name": data.get("name", ""),
            "attributes": dict(data.get("attributes", {}) or {}),
        },
    }


def import_character(user_id: str, payload):
    """导入人物卡，返回 (是否成功, 提示文本)。

    支持本插件导出结构（含 character 字段）与裸人物卡字典 {"name", "attributes"}。
    """
    if isinstance(payload, str):
        try:
            payload = json.loads(payload)
        except ValueError:
            return False, "导入失败：不是合法的 JSON。"
    if not isinstance(payload, dict):
        return False, "导入失败：数据结构不正确。"

    body = payload.get("character") if isinstance(payload.get("character"), dict) else payload
    name = sanitize_name(str(body.get("name") or "").strip())
    if not name:
        return False, "导入失败：缺少人物卡名称。"

    raw_attrs = body.get("attributes")
    if not isinstance(raw_attrs, dict):
        return False, "导入失败：缺少 attributes 字段。"

    attributes = {}
    for key, value in raw_attrs.items():
        if not isinstance(key, str) or not is_valid_attr_name(key):
            continue
        try:
            attributes[key] = max(0, min(int(value), 9999))
        except (TypeError, ValueError):
            continue
    if not attributes:
        return False, "导入失败：没有可用的属性。"

    if name in get_all_characters(user_id):
        return False, f"人物卡 [{name}] 已存在，请先 .pc delete {name} 或改用 .st 导入属性。"

    create_character(user_id, name, attributes)
    return True, f"已导入人物卡「{name}」（{len(attributes)} 项属性）并设为当前卡。"


def sanitize_name(name: str) -> str:
    """清理人物卡名称，去掉非法字符并截断至 40 字。"""
    # 去掉路径分隔符等危险字符
    name = re.sub(r'[/\\:*?"<>|\x00-\x1f]', '', name).strip()
    return name[:40] or "调查员"


def is_valid_attr_name(attr: str) -> bool:
    """属性名只允许中英文和数字，长度 1-20。"""
    return bool(_ATTR_PATTERN.match(attr))


def create_character(user_id: str, name: str, attributes: dict):
    """
    创建新人物卡，自动生成唯一ID，并设为当前人物卡。
    返回新人物卡ID。
    """
    name = sanitize_name(name)
    # 过滤非法属性名，属性值限制在 [0, 9999]
    safe_attrs = {
        k: max(0, min(int(v), 9999)) if isinstance(v, (int, float)) else v
        for k, v in attributes.items()
        if isinstance(k, str) and is_valid_attr_name(k)
    }
    chara_id = str(uuid.uuid4())
    data = {"id": chara_id, "name": name, "attributes": safe_attrs}
    save_character(user_id, chara_id, data)
    set_current_character(user_id, chara_id)
    return chara_id

# 默认人物卡属性（与 .pc create 的初始值保持一致）
DEFAULT_ATTRIBUTES_DATA = (
    "力量0str0敏捷0dex0意志0pow0体质0con0外貌0app0教育0知识0edu0"
    "体型0siz0智力0灵感0int0san0san值0理智0理智值0幸运0运气0mp0魔法0hp0"
    "体力0会计5人类学1估价5考古学1取悦15攀爬20计算机5计算机使用5电脑5"
    "信用0信誉0信用评级0克苏鲁0克苏鲁神话0cm0乔装5闪避0汽车20驾驶20汽车驾驶20"
    "电气维修10电子学1话术5斗殴25手枪20急救30历史5恐吓15跳跃20拉丁语1母语0"
    "法律5图书馆20图书馆使用20聆听20开锁1撬锁1锁匠1机械维修10医学1博物学10"
    "自然学10领航10导航10神秘学5重型操作1重型机械1操作重型机械1重型1说服10"
    "精神分析1心理学10骑术5妙手10侦查25潜行20生存10游泳20投掷20追踪10驯兽5"
    "潜水1爆破1读唇1催眠1炮术1"
)


def default_attributes() -> dict:
    """生成默认人物卡的初始属性字典。"""
    attributes = {
        attr: int(value)
        for attr, value in re.findall(r"([\u4e00-\u9fa5a-zA-Z]+)(\d+)", DEFAULT_ATTRIBUTES_DATA)
    }
    attributes["max_hp"] = (attributes.get("siz", 0) + attributes.get("con", 0)) // 10
    attributes["max_san"] = attributes.get("pow", 0)
    return attributes


def get_current_character_name(user_id: str):
    """当前人物卡的名字，没有人物卡时返回 None。"""
    chara_data = get_current_character(user_id)
    if not chara_data:
        return None
    name = str(chara_data.get("name") or "").strip()
    return name or None


def get_or_create_character(user_id: str, name: str) -> str:
    """按名字获取人物卡并设为当前卡；同名卡不存在时用默认属性新建。

    用于直接使用 ``.st`` 时自动以平台昵称建卡。
    """
    name = sanitize_name(name or "调查员")
    characters = get_all_characters(user_id)
    if name in characters:
        chara_id = characters[name]
        set_current_character(user_id, chara_id)
        return chara_id
    return create_character(user_id, name, default_attributes())

def delete_character(user_id: str, name: str):
    """
    删除指定名字的人物卡。
    若删除的是当前人物卡，则清空current.txt。
    返回 (是否成功, 被删除人物卡ID)。
    """
    characters = get_all_characters(user_id)
    chara_id = get_current_character_id(user_id)
    if name not in characters:
        return False, None
    chara_to_delete_id = characters[name]
    path = get_character_file(user_id, chara_to_delete_id)
    try:
        os.remove(path)
    except FileNotFoundError:
        return False, None
    if chara_to_delete_id == chara_id:
        set_current_character(user_id, None)
    return True, chara_to_delete_id


def grow_up(user_id: str, skill_name: str, skill_value: int = None, group_id=None):
    """
    技能成长判定（COC规则）
    不依赖 event，返回结果字符串，由调用端处理发送。
    """
    update_skill_value = False
    chara_id = resolve_character_id(user_id, group_id)
    chara_data = load_character(user_id, chara_id) if chara_id else None

    # 如果未提供 skill_value，则从当前人物卡读取
    if skill_value is None:
        skill_value = get_skill_value_for_session(user_id, skill_name, group_id)
        update_skill_value = True

    # 校验 skill_value 是否为整数
    try:
        skill_value = int(skill_value)
    except ValueError:
        return get_output("pc.show.attr_missing", skill_name=skill_name)

    # 掷骰
    tens_digit = random.randint(0, 9)
    ones_digit = random.randint(0, 9)
    roll_result = 100 if (tens_digit == 0 and ones_digit == 0) else (tens_digit * 10 + ones_digit)

    # 成长判定：roll > skill_value 或 roll > 95 成长
    if roll_result > skill_value or roll_result > 95:
        en_value = random.randint(1, 10)
        new_value = skill_value + en_value
        result = get_output("pc.grow.success", skill_name=skill_name, skill_value=skill_value, en_value=en_value, new_value = new_value)
        if update_skill_value and chara_data:
            set_attr_value(chara_data.setdefault("attributes", {}), skill_name, new_value)
            save_character(user_id, chara_id, chara_data)
    else:
        result = get_output("pc.grow.failure")

    # 返回完整输出
    return get_output(
        "pc.grow.boost_result",
        skill_name=skill_name,
        roll_result=roll_result,
        skill_value=skill_value,
        result=result
    )


# ----------------- 群名片（.sn） -----------------

def safe_int(value, default: int = 0) -> int:
    """把任意属性值安全转成 int（外部导入的卡里可能是字符串 / None / 脏数据）。"""
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def utf8_len(text: str) -> int:
    """群名片长度按 UTF-8 字节计（平台限制是字节数，一个汉字算 3 字节）。"""
    return len(str(text).encode("utf-8"))


def build_group_card(chara_data: dict, max_bytes: int = 60) -> str:
    """按人物卡生成群名片：``名字 HP:当前/上限 SAN:理智 DEX:敏捷``。

    - 所有属性值做安全整数转换，脏数据不会抛异常；
    - ``max_hp`` **只认卡上的同名键**（同义词表里 ``max_hp`` 与 ``hp`` 同组，
      走归一化会读回当前 HP），缺失或非法时回落 ``(CON + SIZ) // 10``；
    - 超过 ``max_bytes``（UTF-8 字节）时依次：砍掉 DEX → 压缩卡名 → 硬截断，
      保证不会因为超长被平台拒绝。
    """
    chara_data = chara_data if isinstance(chara_data, dict) else {}
    attrs = chara_data.get("attributes", {})
    attrs = attrs if isinstance(attrs, dict) else {}
    name = str(chara_data.get("name") or "").strip() or "调查员"

    con = safe_int(get_attr_value(attrs, "con", 0))
    siz = safe_int(get_attr_value(attrs, "siz", 0))
    formula_max_hp = (con + siz) // 10

    raw_max_hp = attrs.get("max_hp")  # 只认同名键：max_hp 与 hp 在同义词表里同组
    max_hp = formula_max_hp if raw_max_hp is None else safe_int(raw_max_hp, formula_max_hp)
    hp = safe_int(get_attr_value(attrs, "hp", 0))
    san = safe_int(get_attr_value(attrs, "san", 0))
    dex = safe_int(get_attr_value(attrs, "dex", 0))

    def compose(card_name: str, with_dex: bool) -> str:
        parts = [f"HP:{hp}/{max_hp}", f"SAN:{san}"]
        if with_dex:
            parts.append(f"DEX:{dex}")
        stats = " ".join(parts)
        return f"{card_name} {stats}" if card_name else stats

    try:
        max_bytes = int(max_bytes)
    except (TypeError, ValueError):
        max_bytes = 60

    card = compose(name, True)
    if max_bytes <= 0 or utf8_len(card) <= max_bytes:
        return card

    # 1) 先去掉 DEX
    card = compose(name, False)
    if utf8_len(card) <= max_bytes:
        return card

    # 2) 再压缩卡名（至少保留能放下的部分，放不下就只留数值）
    stats = compose("", False)
    budget = max_bytes - utf8_len(stats) - 1  # 预留卡名与数值之间的空格
    trimmed = ""
    for char in name:
        if utf8_len(trimmed + char) > budget:
            break
        trimmed += char
    card = compose(trimmed, False)
    if utf8_len(card) <= max_bytes:
        return card

    # 3) 兜底：按字节硬截断（数值本身超长的极端情况）
    return card.encode("utf-8")[:max_bytes].decode("utf-8", "ignore")
