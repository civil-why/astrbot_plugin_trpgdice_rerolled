# v3 回归清单（P0+P1 核心 + P2 规则体系）

> 验收方式：**单测 + 手工回归清单**。
>
> 单测已在开发机跑过一遍：`python -m unittest discover -s tests -p "test_*.py"`
> → **212 通过 / 0 失败 / 55 跳过**。跳过的三类：
> ① 引擎求值用例（需要 `pip install d20`）；
> ② 涉及 `component.*` 的用例（需要 astrbot，可用 `PYTHONPATH` 指向只含 `astrbot/api.py` 的桩目录）；
> ③ P2 的数据包 / 系统 / 牌堆用例（需要 pyyaml；开发机没有 pyyaml，用
> `PYTHONPATH=tests/_stubs` 顶一个极简 YAML 解析器后 **42 条全绿**）。
> **实机（QQ 群）回归仍需你手动过一遍。**
>
> 范围：P0（统一存储 / 解析工具 / 死代码清理 / 同义词外置）+ P1（表达式引擎 v2 / 先攻持久化 /
> 群内绑卡 / OOC 括号规则 / 增补包）+ P2（系统模板 / `.sys` / `.ext` / L1 数据包 / 牌堆 / 权限体系）。
> 命令面保持 100% 向后兼容（C5）。

---

## 0. 前置准备

```bash
cd D:/code/Python/AstrBot/data/plugins/astrbot_plugin_trpgdice_rerolled

# 1) 安装表达式引擎依赖（可选；不装会自动回落 v2 旧解析器）
pip install -r requirements.txt        # d20>=1.1.0

# 2) 备份现有数据（迁移是单向的，旧文件会被改名为 *.migrated）
cp -r data data.bak && cp -r chara_data chara_data.bak   # Windows 用资源管理器复制即可
```

单测（`core/*`、`engine/*` 不依赖 AstrBot，可直接跑）：

```bash
python -m unittest discover -s tests -p "test_*.py" -v
# 装了 pytest 也可以：python -m pytest tests -q
```

- `tests/test_args.py` 解析工具 + 掷骰表达式/备注切分
- `tests/test_synonyms.py` 同义词读时归一化 / 写入只同步已存在键
- `tests/test_storage.py` 4 张表 CRUD、脏数据容错、旧存储迁移、每日备份
- `tests/test_engine.py` 预处理纯逻辑 + 引擎求值（未装 d20 时整组跳过）
- `tests/test_speak.py` OOC 括号规则（game / ooc 两条路径）
- `tests/test_group_card.py` `.sn` 群名片生成（长度压缩 / 脏数据 / max_hp 回落）
- `tests/test_packs.py` L1 数据包清单校验与扫描（含坏包整包跳过）
- `tests/test_systems.py` 系统模板；**重点**：`data/systems/coc7.yaml` 求出的范围与
  `component/rules.py` 硬编码逐条一致（C5 底线）
- `tests/test_decks.py` 牌堆解析、不重复抽取、按群隔离、已抽索引落盘
- `tests/test_extensions.py` 内置模块注册表与按群开关（含 `ExtBase` 自注册）
- `tests/test_permission.py` 骰主判定（AstrBot 管理员 + 追加 ID）与黑名单 CRUD

---

## 1. v2 命令面向后兼容（必须全部通过）

前缀 `.` / `。` / `/` 三者等价。

### 掷骰
| 命令 | 期望 |
| --- | --- |
| `.r 1d100` | 正常掷骰，输出含玩家名与结果 |
| `.r 3d6+2d4-1d8` | 组合表达式，总和正确 |
| `.r 10d6k5` | 保留最高 5 颗 |
| `.r 3#1d20` | 连掷 3 次，输出 3 行 |
| `.r 1d100 攻击哥布林` | 备注正常显示，不被吞进表达式 |
| `.r` / `.r 攻击` | 无骰子表达式 → 按 `dice.default_faces` 掷，不带备注（v2 行为） |
| `.rd 20 备注` / `.rd` | 简化掷骰，备注保留 |
| `.rh 1d100` | 群内提示「已进行隐藏掷骰」，结果私聊发送 |
| 超限 | `dice.max_count` / `max_faces` / `max_repeat` 超限时给出错误提示，不崩 |

### COC
| 命令 | 期望 |
| --- | --- |
| `.ra 侦查` / `.ra 侦查 50` | 技能检定；有卡取卡值，无卡用给定值 |
| `.rab 2 射击` / `.rap 1 闪避` | 奖励骰 / 惩罚骰，输出格式与 v2 一致 |
| `.en 聆听` | 技能成长，写回人物卡 |
| `.sc 1d6/1d10` / `.sc 1d3 1d6` / `.sc 1d8` / `.sc` | 三种格式 + 默认值提示均正常 |
| `.ti` / `.li` | 临时 / 长期疯狂症状 |
| `.setcoc 1~4` | 群规则写入统一存储；重启后仍生效 |

### 先攻
| 命令 | 期望 |
| --- | --- |
| `.ri` / `.ri +3` / `.ri -2` | v2 语义：掷先攻骰 ± 调整值 |
| `.ri 12 哥布林` | 直接设定先攻值并指定角色名 |
| `.init` / `.init clr` / `.init del 哥布林` / `.init del` | 查看 / 清空 / 删除（缺省删自己） |
| `.ed` | 回合推进，输出「当前 → 下一个」 |
| 重启 AstrBot | **先攻表仍在**（v3 新增，v2 会丢） |

### 人物卡
| 命令 | 期望 |
| --- | --- |
| `.st 力量65` | 无卡时自动用昵称建卡并提示 |
| `.st san+5` / `.st hp-2d6` | 增减属性，骰子公式可解析 |
| `.st 力量70 敏捷60` | 批量设置 |
| `.pc create 名称 属性值` / `.pc show [属性]` / `.pc list` / `.pc change 名称` / `.pc update 属性 值` / `.pc delete 名称` | 全部与 v2 一致 |
| `.sn` | 群名片同步：仅群聊可用；平台不支持 / 无卡 / 接口失败分别给出提示，**失败不再谎报成功** |
| 同义词 | 卡里只有 `力量` 时，`.st str 70` / `.ra 力量` / `.sc` 都能命中；**不会**再把全部同义词键写进卡文件 |

### 杂项 / 开关 / 日志
| 命令 | 期望 |
| --- | --- |
| `.coc` / `.coc 3` / `.dnd 2` | 生成角色；数量上限 20（v3 新增护栏） |
| `.dicehelp` | 完整帮助（向后兼容） |
| `.fireball 5` / `.fireball` | 火球术伤害；非法环数给用法提示 |
| `.jrrp` | 今日运势（同一天同一人结果不变） |
| `.bot` / `.bot on` / `.bot off` | 按群独立开关，状态持久（重启后仍在） |
| `.dismiss` | 退群；私聊使用给提示 |
| `.log new 名` / `on` / `off` / `end` / `list` / `del 名` / `get 名` / `stat` / `draw` | 全部与 v2 一致；缺参数时给用法提示 |
| 撤回消息 | 日志中对应消息被移除 |

### LLM 工具
- `llm_tool_roll_dice` / `llm_tool_san_check` 仍可被模型调用；SAN 检定写回**会话卡**（群绑卡 → 当前卡 → 自动建卡）。

---

## 2. v3 新增功能

### 2.1 表达式引擎（需 `pip install d20`）
| 命令 | 期望 |
| --- | --- |
| `.r (1d6+2)*2` | 括号与四则运算 |
| `.r 2d20kh1` / `.r 2d20kl1` | d20 原生选择器 |
| `.r 4d6dl1` / `.r 4d6dh1` | 去掉最低 / 最高（预处理改写为 `pl`/`ph`） |
| `.r 1d100b2` / `.r 1d100p1` | COC 奖励 / 惩罚骰，明细含 `[D100: …, 奖励骰: …]` |
| `.r 3#b` / `.r 2#p` | v2 简写，等价 `3#1d100b1` / `2#1d100p1` |
| `.r 4dF` | Fate 骰（等价 `4d3-8`） |
| `.r 8d10>7` | WoD 成功数（整式才走成功数；`8d10>7+1` 走 d20 比较运算） |
| `.r 1d20+@敏捷/5` | 引用人物卡属性；属性不存在时明确报错 |
| `.r 2d20ro<3` | d20 重骰算符 |
| `.r 2x1d6` | v2 兼容乘号（只在操作数之间替换，不破坏 `@max_san` 这类属性名） |
| `.ri 1d20+3 哥布林` | 表达式先攻（含 `@属性`）；解析失败回落 v2 数字解析并给用法提示 |

引擎行为差异（预期内）：安装 d20 后**骰点明细格式与 v2 旧解析器不同**（v3 引擎特性）。
配置 `dice.engine`：`auto`（默认，装了 d20 就用）/ `v2`（强制）/ `legacy`（只用旧解析器）。
未安装 d20 时 `auto` 自动回落旧解析器，上述新语法会退回 v2 行为或报错。

### 2.2 群内绑卡
- `.st bind` 把当前卡绑定到本群；`.st unbind` 解除。
- 解析顺序：**群绑卡 → 用户当前卡 → 自动建卡**。同一用户在不同群可绑不同卡。
- `.ra` / `.sc` / `.en` / `.sn` / `.pc show` / `.bot` 卡片信息均走会话卡。

### 2.3 卡导入导出
- `.st export`：优先发送 JSON 文件（落盘到 `data/exports/`），失败回退为 JSON 文本。
- `.st import <JSON>`：支持 `.st export` 的结构与裸 `{name, attributes}`。

### 2.4 分主题帮助
- `.help` 输出目录；`.help r|st|pc|coc|san|init|log|bot|misc` 输出对应主题；未知主题回目录 + 提示。
- 别名可用：`.help roll` / `.help ra` / `.help sc` / `.help ri` 等。

### 2.5 @骰娘 免前缀
- `@骰娘 .r 1d100` 与 `.r 1d100` 等价；`@骰娘 r 1d100`（裸命令）自动补前缀。
- 配置 `bot.at_command` 可关；平台不提供 At 组件时用 `bot.at_names` 文本兜底。
- 非本插件命令词不会误触发。

### 2.6 OOC 发言括号规则（硬需求 C4）
- **无活跃日志会话**：骰娘发言原样输出（日常聊天不加括号）。
- **`.log new` 之后**：骰娘的戏外发言（简介、开关确认、报错与用法提示、`.coc/.dnd/.jrrp/.dicehelp/.help`）统一包进 `（ ）`，且**不写入日志**。
- 掷骰 / 检定 / 小结 / 高光 / 配图说明照常写入日志，**不加括号**。
- 配置 `ooc.enabled=false` 可关闭括号（ooc 仍不写日志）。
- 已带括号的文本不会重复包裹。

### 2.7 `.sn` 群名片加固
| 场景 | 期望 |
| --- | --- |
| 私聊使用 `.sn` | 提示「群名片只能在群聊里修改哦~」，**不再把空群号丢给 OneBot** |
| 平台不支持（telegram / qq_official / unknown） | `nick.platform_unsupported` |
| 平台接口报错 / 无权限 / 返回 `status=failed` | 提示 `nick.failed`，**不再谎报「昵称修改成功~」**，异常也不会冒到命令链 |
| 属性是脏数据（字符串 / None / 字典） | 安全转成 0，不抛 ValueError |
| 名片超长 | 按 UTF-8 字节（汉字 3 字节）依次：去掉 DEX → 压缩卡名 → 硬截断，不会被平台拒绝 |
| `max_hp` | **只认同名键**（同义词表里 `max_hp` 与 `hp` 同组，走归一化会读回当前 HP）；缺失或非法回落 `(CON+SIZ)//10` |
| 长度上限 | 配置项 `nick.max_bytes`，默认 60；设为 0 表示不限制 |
| 群绑卡 | `.sn` 取的是本群绑定卡（无绑定则当前卡） |

---

## 3. 存储与迁移

- 首次启动创建 `data/dice.db`（4 张表：group_rule / group_binding / initiative / kv_config）。
- 旧文件单向迁移并改名为 `*.migrated`：`data/cocrule.db`、`data/bot_state.json`、`data/plugin_overrides.json`。
  - 迁移后确认：`.setcoc` 规则、`.bot on/off` 状态、输出覆盖仍在。
  - 迁移幂等：重启不会重复迁移；`kv_config` 已有值时**不覆盖**。
- 每日首次启动在 `data/backups/backup-YYYY-MM-DD.zip` 打一份备份（`dice.db` + `chara_data`），保留最近 7 份。
- 人物卡与跑团日志仍为文件存储（不进 SQLite）。

---

## 4. 本次顺带修掉的 v2 缺陷（回归时行为会变，属预期）

1. `.rh 1d20` 之前会退化成默认 `1d100`（router 用 `message[1:]` 取偏移），现在按表达式掷。
2. `.r` 的表达式/备注切分由窄正则改为状态机：`kh1`、`dl1`、`b2`、`4dF`、`8d10>7`、`@属性`、
   括号表达式之前会被截断成备注或退化成默认骰，现在能正确到达引擎。
3. 预处理层 `x → *` 只在两个操作数之间替换，避免把 `@max_san` 这类属性名改坏。
4. `.sn` 不再「失败也报成功」：`set_group_card` 捕获异常并识别 `status=failed`，失败走 `nick.failed`。
5. `.sn` 私聊不再崩：先判群号，缺群号直接给提示。
6. `.sn` 名片超长不再被平台拒绝：按 UTF-8 字节压缩（去 DEX → 压卡名 → 硬截断）。
7. `.sn` 遇到脏属性值不再抛 ValueError；`max_hp` 改为只认同名键，`.st max_hp 15` 之后名片与 `.pc show` 一致。
8. `.ra / .rab / .rap / .en` 的技能名不再带尾随技能值与奖惩骰数（见 4.1）。

### 4.1 技能检定参数解析（`core.args.split_skill_arg`）

v2 在 router 里算出了干净的技能名 `expr`，但分发时传的是 `expr_raw`（命令词之后的原文），
导致技能名里混进尾随数值。现在解析收敛到 `core/args.py::split_skill_arg()`。

| 输入 | v2 输出的技能名 | 现在 |
| --- | --- | --- |
| `.ra 侦查 50` | `侦查 50` | `侦查` |
| `.ra 侦查50` | `侦查50` | `侦查` |
| `.rab 2 侦查 50` | `2 侦查 50` | `侦查` |
| `.rap 1 聆听` | `1 聆听` | `聆听` |
| `.ra b2 侦查 50` | `b2 侦查 50` | `侦查` |
| `.en 射击 30` | `射击 30` | `射击` |

**回归要点**：
- `cmd` / `skill_value` / `dice_count` 与 v2 **逐条一致**（43 个用例已用脚本比对，0 差异）；
  只有技能名被剥干净。
- 技能名**保留内部空格**：`.ra Spot Hidden` → `Spot Hidden`（v2 的内部 `expr` 会变成 `SpotHidden`）。
- `.ra biology` 仍按 v2 归一化为 `rab`（第 3 个字母是 `b`），技能名 `iology` —— **v2 既有怪行为，刻意保留**。
- `.en` 不识别 `b`/`p` 前缀（与 v2 一致）。
- `.rabbit` / `.rapid` 归一化为 `rab` / `rap`（与 v2 一致）。
- **影响面**：技能名会进 `get_skill_value_for_session()` 读卡，也会进 `grow_up()` 写卡。
  修复后 `.en 侦查 50` 成长成功时写回的是卡上真实存在的「侦查」键，v2 写的是不存在的「侦查 50」（`set_value` 返回 None，静默不写）。

---

## 5. 已知遗留（本次未改，供后续决策）

- `dice.detail` 输出键在 `_conf_schema.json` 中不存在，`.st hp+2d6` 的骰子明细为空（v2 既有）。
- `component/log.py::add_message` 每条消息全量落盘（REDESIGN §10.6 性能隐患），本次未动。
- 先攻输出未走统一发言出口：不加括号、不写日志（保持 v2 行为）。
- 同义词表把 `max_hp` 与 `hp`/`体力` 归为同组（v2 遗留）：`.st hp-2` 会同步写卡里已存在的 `max_hp`，
  可能出现「当前 HP 与上限一起变」。`.sn` 已改为只读同名 `max_hp` 规避，但写入侧未改。

---

## 6. P2 规则体系回归（新增）

### 6.1 `.sys` 游戏系统
| 命令 | 期望 |
| --- | --- |
| `.sys` | 显示本群当前系统（默认 coc7） |
| `.sys list` | 列出 coc7（可用）与 dnd5e（标注「占位，不可切换」） |
| `.sys use coc7` | 已是当前系统时提示无需切换 |
| `.sys use dnd5e` | 明确拒绝并说明「尚未模板化」，**不改变任何行为** |
| `.sys use ghost` | 提示没有这个系统并列出可用项 |
| **C5 重点** | `.setcoc 1~4` 后 `.ra/.rab/.rap` 的大成功/大失败判定与 v2 逐条一致（单测已用模板 vs 硬编码逐条比对） |

### 6.2 `.ext` 扩展模块
| 命令 | 期望 |
| --- | --- |
| `.ext` / `.ext list` | 列出内置模块与本群状态（deck 默认启用） |
| `.ext off deck` → `.draw list` | 提示「本群未启用牌堆模块，用 .ext on deck 开启」 |
| `.ext on deck` | 恢复抽牌；状态按群隔离、重启保留 |
| `.ext on ghost` | 提示没有这个模块 |
| 权限 | `.ext on/off` **群内人人可用**（与 `.bot on/off` 一致） |

### 6.3 `.pack` 数据包
| 命令 | 期望 |
| --- | --- |
| `.pack` / `.pack list` | 无包时提示目录结构；有包时列出 name/version/author/provides/warnings |
| `.pack reload` | 重新扫描 data 目录并报告系统 / 牌堆 / 数据包数量与错误 |
| 坏包 | `pack.yaml` 缺失或无法解析 → 整包跳过、文件不加载、`.pack list` 标 `[未加载]` |
| 依赖缺失 | 只记 warning，包内容照常加载 |

### 6.4 `.draw` 牌堆（简版只读）
| 命令 | 期望 |
| --- | --- |
| `.draw` | 用法提示 |
| `.draw list` | 列出牌堆与本群剩余张数（示例牌堆 `example` 5 张） |
| `.draw example` | 抽 1 张，输出剩余张数；**已抽的不会重复** |
| `.draw example 3` | 抽 3 张（1~5 张），条数不足时提示 |
| 抽完后再抽 | 提示已抽完 + `.draw reset` 用法 |
| `.draw reset example` / `.draw reset all` | 洗回；状态按群隔离、重启不重置 |
| `.draw ghost` / `.draw example 9` | 明确报错，不崩 |
| 只读 | 命令不能新建 / 增删条目；改 `data/decks/*.yaml` 后 `.pack reload` 生效 |

### 6.5 权限体系
| 场景 | 期望 |
| --- | --- |
| 默认状态 | 黑名单为空、`permission.masters` 为空、`dismiss.allow_members=true` → **行为与 v2 完全一致** |
| `.master` | 任何人可看；显示自己是不是骰主（骰主 = AstrBot 管理员） |
| `.black list` | 骰主可看；非骰主提示「只有骰主可以用」 |
| `.black add user <ID>` / `.black add group <ID>` | 骰主可加；重复加提示已存在 |
| `.black del user <ID>` | 骰主可删；不存在提示 |
| 黑名单命中 | 该用户 / 群的所有指令被**直接丢弃**（不回复、不写日志）；骰主不受影响 |
| `.bot off all` | 仅骰主；所有群 / 私聊不再响应 |
| 全局关闭后 `.bot on` | 提示「已被骰主全局关闭」，本群开关无法启用 |
| `.bot on all` | 仅骰主；恢复各群各自的开关状态 |
| `.dismiss` | 默认人人可用；`dismiss.allow_members=false` 后仅骰主 |
| **C5 重点** | `.bot on` / `.bot off`（本群开关）仍然群内人人可用，不受权限限制 |

### 6.6 P2 已知取舍（不是漏项）
- **薄模板化**：模板只承载规则范围与元信息，判定分级逻辑仍在代码；模板写错自动回落硬编码。
- **dnd5e 是占位**：`.sys use dnd5e` 会被拒绝；`.dnd` 生成角色仍走现有硬编码实现。
- **牌堆简版**：不做权重 / 多抽模式 / 海豹牌组格式兼容（按拍板）。
- **P2 管理指令文案内联**，没有进 output 模板体系（避免模板键缺失导致空串）。
