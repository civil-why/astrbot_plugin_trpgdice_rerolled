# 星星骰娘 v3「海豹化」改造设计文档

> 基于 `astrbot_plugin_trpgdice_rerolled` v2.1.1 现状，对标 [sealdice（海豹骰）](https://github.com/sealdice) 架构的功能改造规划。
> 本文档只做设计，不改代码。

---

## 0. 总体目标

1. **功能对齐海豹**：把海豹骰的核心能力（表达式引擎、规则模板、属性作用域、牌堆、先攻、权限、扩展包机制等）以 AstrBot 插件形态落地，让 AstrBot 用户获得与海豹对等的跑团体验。
2. **LLM 深度融入 RP**：不止"美化输出"，而是让 LLM 成为跑团语境的一部分——检定后自动剧情化描述、骰娘人设对话、NPC 扮演、日志上下文注入。
3. **总结与绘图闭环**：跑团日志 → 阶段小结 → 高光 → 插图 → 团录导出，形成完整工作流。
4. **架构健康**：借改造机会解决 v2 的技术债（存储分散、死代码、解析脆弱、内存态不持久化）。

**设计原则**（参考海豹的项目哲学）：
- 规则即数据：COC7 / DND5e / 自定义规则都走统一的"系统模板"机制，不写死在代码里；
- 扩展即模块：每种玩法（coc7、dnd5e、deck、fun）是可开关的扩展单元，扩展包按 3.11 机制接入；
- 骰点核心与平台解耦：表达式引擎不依赖 AstrBot，可独立测试；
- LLM 全程可关：所有 AI 增强功能均可配置关闭，关闭后核心骰点功能零影响。

---

## 1. 现状盘点与问题清单

### 1.1 已有能力（保留为基线）

| 能力 | 现状 | 评价 |
|---|---|---|
| 基础掷骰 `.r/.rd/.rh` | 支持 `N#expr`、`k` 保留骰、`+-*`、备注 | 够用但引擎弱（见 1.2） |
| COC 检定 `.ra/.rab/.rap` | 奖励/惩罚骰、4 种 setcoc 规则 | 正常 |
| San Check / 疯狂 `.sc/.ti/.li` | phobias/mania 数据表 | 正常 |
| 人物卡 `.pc/.st/.sn` | 按用户 JSON 存储、同义词同步、自动建卡 | 作用域设计有缺陷（见 1.2） |
| 先攻 `.ri/.init/.ed` | 内存态 | **不持久化，重启即丢** |
| 日志 `.log` 全套 | JSON 会话、撤回移除、染色器兼容导出、LLM 小结+高光 | 基础好 |
| 高光配图 `.log draw` | 联动万象画卷、hash 复用、冷却/忙锁 | 基础好 |
| LLM 美化 | decorate（core 固定）/rewrite 双模式 | 设计好，可升级 |
| LLM 工具 8 个 | 掷骰/检定/改模板等 Function Calling | 可扩充 |
| 按群开关 `.bot` | JSON 持久化、群内人人可用 | 正常 |
| 平台适配器 | aiocqhttp/telegram/qqofficial/unknown | 正常 |

### 1.2 主要问题（改造动机）

| # | 问题 | 位置 |
|---|---|---|
| P1 | **表达式引擎弱**：正则解析，不支持括号、嵌套骰、变量引用、WoD/Fate/DX 骰法、骰点过程变量 | `dice.py: parse_dice_expression` |
| P2 | **规则写死**：setcoc 4 种规则硬编码在代码里，加新规则要改代码；无法定义"游戏系统"（属性模板、检定模板） | `rules.py` |
| P3 | **属性作用域单一**：人物卡是"按用户全局"的，没有海豹式的"全局属性 + 群内绑卡"，同一个用户在 A 团 B 团会互相污染 | `character.py` |
| P4 | **先攻不持久化**：模块级 dict，重启丢失 | `initiative_handler.py` |
| P5 | **存储碎片化**：cocrule.db（SQLite）、bot_state.json、plugin_overrides.json、chara_data/、group_logs/ 五套存储各自为政，事务性、备份、清理都麻烦 | 全局 |
| P6 | **同义词表硬编码**：60+ 行列表写死在 `save_character()`，且"同步所有同义词键"的策略会让人物卡文件膨胀 3~4 倍 | `character.py` |
| P7 | **幽灵装饰器**：Mixin 上的 `@filter.command` 全部不生效（router 接管），重复入口让维护者困惑；`_fix_handler_module_paths()` 这种补丁本身就是症状 | `handler/*.py`、`handler/__init__.py` |
| P8 | **死代码**：`roll_coc_bonus_penalty`、`halt_session`、`get_config_int`、`has_output_template`、`get_override_list`、`character.set_nickname` 全量阅读未见调用 | 多处 |
| P9 | **遗留文件**：`data/cmd_config.json`、`data/t2i_templates/`、`V20_char_sheet/setup.sql`、`.omo/` 均无代码引用 | 仓库 |
| P10 | **硬编码**：运势文案/回复写死在 `dice.py`。（Bot 昵称"风铃Velinithra"为**测试用途，按要求保留不动**，不列入改造） | `dice.py` |
| P11 | **配置双轨**：AstrBotConfig + plugin_overrides.json 两套覆盖逻辑，优先级规则隐蔽 | `output.py` |
| P12 | **命令解析分散**：router.py 里 `en/ra/rd/r` 各写一套正则提取，脆弱且不可复用（如 `.ri 敏捷/5` 这种公式表达式无法支持） | `router.py` |

---

## 2. 功能变更总览

| 类型 | 数量 | 摘要 |
|---|---|---|
| ➕ 新增 | 11 | 表达式引擎 v2、游戏系统模板（规则扩展体系）、群内绑卡、牌堆、先攻持久化 v2、权限体系、扩展包兼容机制、帮助系统、进群/退群事件、团录导出、OOC 发言括号规则 |
| 🔧 改造 | 13 | 统一存储层、命令解析管线、属性模板化、reply→LLM 动态回复、LLM RP 模式、小结/绘图增强、人物卡同义词外置、配置单轨化等 |
| 🗑 删除 | 8 | 4 组遗留文件、6 处死代码、幽灵装饰器、SQLite 规则库、硬编码同义词表等 |

---

## 3. 新增功能详细设计

### 3.1 ➕ 表达式引擎 v2（DiceScript-lite）

**对标**：海豹 `dicescript`（RollVM V2）。dicescript 是 Go 实现，没有官方 Python 版，自研一个**子集引擎**（递归下降解析 + 栈式求值），不追求图灵完备，只覆盖跑团需要。

**v3 支持范围**：

```
基础      1d100, 3d6, 2d20k1, 2d20q1, d20kh2/dl1, 4d6dl1
组合      (1d6+2)*2, 1d20+@力量/5, (3d6)b2       ← 括号、嵌套、变量
COC       B/P 奖惩骰进入表达式、1d100 vs 50 判定、.ra 直接引用模板
WoD       8d10>7（成功数制）、again 10again
Fate      4dF
DX        3d6>=x 铭刻式可后续加
过程      输出每一步：([3,5,2]k2=8)+2=10
变量      @力量 @san 引用当前人物卡属性；&t1=3d6 临时变量（进阶）
```

**实现要点**：
- 新建 `engine/` 模块：`lexer.py` → `parser.py`（递归下降）→ `evaluator.py` → `renderer.py`（骰点过程渲染）；
- 随机源抽象 `RandomSource`（默认 `random.SystemRandom`，保留接口给可复现种子）；
- 旧正则解析器保留为 fallback（表达式引擎解析失败时降级 + 报错提示），一个版本后再移除；
- 引擎独立于 AstrBot，配 pytest 单测（对齐海豹 93% 覆盖率的思路，至少覆盖全部语法特性）。

### 3.2 ➕ 游戏系统模板体系（规则扩展）

**对标**：海豹 `game_system_template.go` + `ext_xxx.go`。

把"规则"从 if-else 变成**数据**。每个游戏系统 = 一份 YAML/JSON 模板 + 一个 Python 扩展类：

```yaml
# data/systems/coc7.yaml
name: coc7
display: "COC 7版"
attrs:            # 属性模板与默认值
  力量: {roll: "3d6*5"}
  体力: {derived: "(@体型+@体质)/10"}
checks:           # 检定命令模板
  ra: {dice: 1d100, levels: {大成功: [1,{rule}], 极难: "/5", 困难: "/2", 普通: "<=skill"}}
rules:            # setcoc 可选规则
  coc7: {great_success: "1 或 <=5(技能>=50)", ...}
sanity: {ti_table: phobias.json, ...}
```

- `systems/` 内置 `coc7`、`dnd5e` 两个系统，均由模板驱动；
- `.sys list / .sys use coc7` 按群切换游戏系统（取代 setcoc 成为体系入口，setcoc 变成 coc7 系统内的子命令，保留命令兼容）；
- 新增扩展管理命令 `.ext list / .ext on deck / .ext off fun`（对标海豹 ext 开关），玩法模块（牌堆、娱乐、团队）可按群启停；
- 第三方规则扩展走数据包通道，兼容机制见 3.11。

### 3.3 ➕ 属性作用域与群内绑卡

**对标**：海豹 GroupPlayerInfo 的"全局属性 + 群内绑定"。

```
.st 力量65        → 写入当前人物卡（全局存储，跨群共用一张卡）
.st bind          →（新增）把当前卡绑定到本群，本群检定用这张卡
.st unbind        →（新增）解除本群绑定
```

- 数据结构：`character_bindings[group_id][user_id] = chara_id`，人物卡本体仍按用户全局存储；
- 检定解析顺序：群内绑定卡 → 用户当前卡 → 自动建卡（现行为保留）；
- 好处：一人多团各用各的卡，同名不同人的先攻问题也随之缓解。

### 3.4 ➕ 牌堆 deck

**对标**：海豹 `ext_deck.go` + 牌组文件生态。

- `.draw 新建牌堆` / `.draw 牌堆名`（抽牌）、`reset` 重置（洗回已抽牌）、`list` 查看；
- 牌组文件放 `data/decks/<名称>.yaml`，兼容海豹牌组文件格式（单抽/多抽/权重/不重复抽取），可直接导入社区牌组资源；
- 支持"不重复抽取"模式：已抽索引落盘（合并进统一存储层），重启不重置。

### 3.5 ➕ 先攻 v2

- 持久化进统一存储层（P4 修复）；
- `.ri` 支持公式：`.ri 敏捷/5`（引用绑卡属性，走表达式引擎）；
- `.init del 同名问题`：用 `player_id` 区分已实现，补充展示时标注；
- `.ed` 补充"回合数"概念与轮次提醒（可选配置）；
- 增加团（party）概念对齐海豹 ext_core_team：`.team` 共享属性（进阶，视需求后置）。

### 3.6 ➕ 权限体系

**对标**：海豹 master / 黑白名单。

- 配置项 `permission.masters`：骰主用户列表；
- 管理指令：`.bot off all`（骰主全局关闭）、`.black add/del` 群/用户黑名单、`.master` 查看帮助；
- 黑名单拦截在 router 最前端，命中直接丢弃事件；
- `.dismiss` 收紧为可配置（`dismiss.allow_members: true/false`，默认保持现行为"人人可退群"，但骰主可关）。

### 3.7 🔧 reply 引擎 → LLM 动态回复（不照搬）

海豹 `ext_reply.go` 是"关键词/正则 → 固定文案"的规则引擎，诞生于无 LLM 的时代。**本项目不照搬这个形态**：有 LLM 的情况下，每条回复都可以现场生成，固定文案库是负资产（维护成本高、回复千篇一律、LLM 工具还要额外开"改模板"口子）。只取其精华：

- **保留"触发器"概念但只做轻量配置**：触发条件（被 @、进群、包含关键词等）→ 决定"是否回、以什么姿态回"，内容由 persona 驱动的 LLM 每次现写，可带掷骰等工具调用，做到每次回复都不同；
- **保留工程性约束**（这才是海豹 reply 的精华）：按群开关、频率/次数限制、免打扰时段、触发优先级，防止刷屏和死循环；
- **纯确定性场景**（帮助、错误提示、确认信息）继续走输出模板体系，不进 LLM——该省 token 的地方省。

### 3.8 ➕ 帮助系统

- `.dicehelp` 现在是一整段巨型文本 → 改为分主题：`.help r / .help st / .help log / .help coc`，无参数输出目录；
- 帮助文案进模板体系（跟随游戏系统切换），支持自定义补充。

### 3.9 ➕ 进群/退群事件

- 并入 describe_yourself 的能力：bot 进群自动发欢迎（走 LLM 动态回复，见 3.7，可配置）；
- 成员进群可选提示（`.st bind` 引导），退群自动清理先攻项与群内绑卡。

### 3.10 ➕ 团录导出

跑团收尾（`.log end`）时可选生成一份图文「团录」：
- 内容 = 各阶段小结 + 高光 + 已生成插图 + 参与者/时长统计（`stat_sessions` 已有数据）；
- 输出为单文件 HTML（本地渲染，不依赖外部服务）或长图；
- 属于"总结与绘图闭环"的终点（详见第 5 节）。

### 3.11 ➕ 扩展包兼容机制（一个插件如何兼容扩展包）

AstrBot 没有"子插件/嵌套插件"机制，一个 Star 插件内部就是封闭世界。扩展兼容按重量分三级：

**L1 数据包（零代码，主力通道）**

- 规则系统模板（coc7.yaml 这类）、牌组、疯狂症状表、骰娘文案包，全部是数据文件；
- 加载器扫描 `data/systems/`、`data/decks/`、`data/packs/<包名>/`，每个包带清单 `pack.yaml`（name / version / author / provides / requires）；
- 分发方式 = 发一个 zip 或 git 仓库，用户放进 data 目录，`.pack reload` 热加载；
- 第三方做一套新规则系统**不需要写一行 Python**——这是海豹"规则即数据/模板即规则"思想的真正落点，也是扩展兼容的主通道。

**L2 玩法模块（内置代码，硬编码取舍）**

> **取舍决定**：原设计为"manifest + importlib 运行时动态加载"的代码扩展包。评估后认为动态加载的安全校验、异常隔离、生命周期管理对单个 AstrBot 插件属于过度工程，**放弃动态加载，改为内置代码模块**——想加新玩法就改代码随插件发版（与海豹 2.0 之前、以及本插件现有 initiative/coc 模块的工作方式一致）。

- `extensions/` 目录下按统一 `ExtBase` 接口实现各玩法模块：`register(router)`、`on_message(ctx)`、`get_llm_tools()`；
- 内置模块随插件代码分发（coc7、dnd5e、deck、fun、team 等），**支持 `.ext on/off` 按群启停不变**——"可开关"保留，"可热插"舍弃；
- 模块自身需要的数据（模板、牌组、文案）仍走 L1 数据通道，因此"不改代码加规则/牌堆"的核心诉求不受影响；

**L3 跨插件协作（AstrBot 插件生态之间）**

- 另一个 AstrBot 插件想借用骰能力：骰娘对外暴露 duck-typing API（`roll(expr)`、`san_check(...)` 等），完全复刻万象画卷 `generate_images_for_plugin` 的既有模式；Web 侧走 `register_web_api`（已有 `check_draw` 先例）；
- 平台能力（发消息、退群等）必须经过平台适配器，扩展不得绕过适配器直连平台 API。

**原则：数据优先于代码。** 常见需求（新规则、新牌组、新文案）走 L1 数据包；玩法模块硬编码内置但统一接口、可按群开关；L3 面向插件生态协作。海豹用 JS 虚拟机解决扩展问题，在本项目里被"L1 数据包 + 内置可开关模块"替代（理由见第 6 节取舍分析）。

---

## 4. LLM RP 设计

### 4.1 ➕ 骰娘人设（persona）

新增配置组 `persona`：
```yaml
persona:
  name: ""            # 骰娘名字（LLM 人设与 .bot 简介用；save_log 的测试硬编码不受影响）
  avatar_desc: ""     # 外观描述（供绘图一致性）
  style: "活泼话痨"    # 预设风格档
  system_prompt: ""   # 自定义系统提示词（覆盖 style）
  reply_length: "短"  # 短/中/长
```
- 所有 LLM 输出（美化、RP 描述、对话）统一从 persona 组装 system prompt；
- `.bot` 简介自动带上人设；
- 注：日志侧 `save_log` 的硬编码昵称"风铃Velinithra"**按要求保留为测试值**，不迁移不改动。

### 4.2 ➕ RP 对话模式

现状痛点：AstrBot 本体的 LLM 对话与骰娘完全割裂——掷了 `1d100` 大失败，接着问 LLM "我接下来怎么样"，模型完全不知道刚才骰了什么。

方案（利用插件已在 router 中劫持全部消息的架构）：
1. **骰点上下文登记**：插件维护 `rp_context[session]` 环形缓冲（最近 N 条掷骰/检定/SC 结果 + 最近小结），仅在 `rp_mode.enabled` 时登记；
2. **上下文注入**：通过 AstrBot 的对话预设/请求钩子，把该缓冲注入为 system 上下文（"最近跑团事件：……"），让本体 LLM 能"知道"骰点历史；
3. **RP 风格注入**：`rp_mode.system_prompt` 追加跑团叙事风格（叙述者视角、第二人称、不代玩家决策等护栏）；
4. 配置三档：`off / light（只注入骰点事实）/ full（注入事实+叙事风格）`，默认 off，不影响现有用户。

### 4.3 🔧 检定后 RP 描述（decorate 升级）

现有 decorate 模式（core 固定 + LLM 写前后缀）保留为默认。新增 `rp_narrate` 开关：
- 触发：`.ra/.rab/.rap/.sc` 判定完成后，额外生成 1~2 句**第三人称剧情描述**（"XX 的手指在骰面上停顿，60 点——侦查术终究没能捕捉到那道阴影。"）；
- 关键设计：**描述与数值分离展示**——先发固定 core（判定结果），再跟一段描述；LLM 超时/失败直接跳过（沿用现有 15s 硬超时 + 回退机制）；
- 可按检定等级配置触发（如只对大成功/大失败生成描述，避免刷屏）。

### 4.4 ➕ NPC 扮演（进阶，可后置）

- `.npc add <名字> <人设描述>`：GM 注册 NPC；
- `@骰娘 NPC名: 说的话` 或 `.npc talk 名字 事件`：LLM 以该 NPC 人设回复，上下文来自当前日志会话尾部 + NPC 档案；
- 消耗可控：独立 provider/model 配置（沿用 `llm_mode.provider_id` 模式）。

### 4.5 🔧 LLM 工具扩充

现有 8 个工具之外新增：`st_modify`（改属性）、`pc_switch`、`initiative_manage`、`log_control`、`deck_draw`；全部强制走 `bot_switch.is_enabled` 校验（沿用现有模式），并补充参数长度/类型防护。

---

## 5. 总结与绘图增强

现有 `.log off → LLM 小结+高光 → .log draw → 万象画卷` 链路质量不错，做增强而非重做：

| # | 改造 | 说明 |
|---|---|---|
| S1 | 小结管理命令 | `.log summary [序号]` 查看历史小结；`.log draw 2 3` 支持跨段选高光 |
| S2 | 自动绘图选项 | `log_illustration.auto_draw: false`：`.log off` 后可自动画第一条高光（默认关，防误耗额度，与现行为一致） |
| S3 | 人设一致性 | 绘图 prompt 自动拼入 persona.avatar_desc + 绑卡「外貌」属性，减少跑团插图角色变脸 |
| S4 | 章节封面自动归档 | cover 图按会话命名归档，团录直接引用 |
| S5 | 团录导出 | `.log end` 后可选生成 HTML 团录（小结+高光+插图+统计），见 3.10 |
| S6 | 小结游标健壮性 | 现有 summary_cursor 机制保留；补充"小结失败不推进游标"已有，增加失败重试提示 |
| S7 | 导出格式 | `.log get txt`：纯文本导出（打印/发布友好），染色器 JSON 保持不变 |
| S8 | OOC 发言括号规则 | **新增硬规则：`.log on` 期间，骰娘一切非游戏内容发言必须包裹在（ ）内，且不写入日志**；掷骰/检定/小结/配图视为游戏内容照常入 log。详见 5.1 |

### 5.1 ➕ OOC 发言括号规则

跑团日志惯例里 `（ ）` 代表戏外发言。要求：日志开启期间，骰娘的"戏外话"不得混入剧情记录。

- **实现**：插件收敛统一发言出口 `say(event, text, kind)`，`kind ∈ {game, ooc}`；
- **判定**：掷骰结果、`.ra/.rab/.rap/.sc/.ti/.li` 检定、`.log` 小结与高光、配图说明、团录 = `game`；其余（`.bot` 简介与开关确认、错误与用法提示、LLM 闲聊/RP 对话回复、进群欢迎）= `ooc`；
- **行为**：
  - 存在活跃日志会话时：ooc 文本统一包裹 `（...）` 发送，并且**跳过 `add_message` 落盘**（"不能影响 log"）；
  - 无日志会话时：输出原样，不加括号（避免日常聊天被无谓包括号）；
- **连带收益**：LLM 小结的 transcript、RP 上下文缓冲（4.2）天然过滤掉骰娘自己的 OOC 闲话，不会出现"骰娘自言自语被当成剧情概括"的污染；
- `game` 类发言维持现状（`save_log` + `isDice=True` 标记），`isDice` 字段语义扩为 `is_game`，导出格式保持染色器兼容。

---

## 6. 海豹功能取舍分析（不照搬清单）

海豹是独立骰子程序，本项目是 AstrBot 宿主内的插件——**凡是宿主已提供的能力一律复用，凡是 LLM 能做得更好的不再用静态规则，凡是过度工程的一律砍掉**。

| 海豹功能 | 结论 | 理由 |
|---|---|---|
| `ext_reply` 关键词回复规则引擎 | ❌ 不照搬 | 有 LLM 时固定文案库是负资产；改为"轻触发器 + LLM 现场生成"（见 3.7），只保留其开关/限频/优先级等工程性精华 |
| goja JS 虚拟机 + js_api + JS 插件生态 | ❌ 不照搬 | AstrBot 自有 Python 插件生态，插件内再嵌一个 JS 解释器是重复建设，且把"可执行代码"暴露给第三方是多余的安全面；扩展需求由 3.11 的数据包 + 内置可开关模块承接 |
| dicescript 全量（图灵完备、函数、全类型可序列化） | ❌ 不照搬全量 | "可序列化的函数"≈可序列化的代码，风险高；跑团场景用不到 while 循环写脚本。取子集（DiceScript-lite，见 3.1），保留语法习惯与扩展算符思想 |
| 自研协议栈（Lagrange / acidify / go-cqhttp / Milky SDK） | ❌ 不照搬 | 平台接入是 AstrBot 宿主职责；插件只面对适配器抽象，碰协议层必然与宿主打架 |
| 独立 WebUI / OpenAPI / 配置中心 | ❌ 不照搬 | AstrBot 已提供插件配置页与插件 Pages；管理面复用宿主，只做必要的页面（沿用"联动检查"模式） |
| Dice + EndPoint + IMSession 多实例多端点架构 | ❌ 不照搬 | 海豹一个进程要管理多个骰子实例和多个 QQ 账号；AstrBot 中实例与连接由宿主管理。插件内保留 session_key 抽象（group:/private:）即可，不复制三层结构 |
| censor 敏感词审核 | ❌ 不照搬 | 内容审核是宿主/平台层职责，插件不做重复建设 |
| 牌堆 mmap / 磁盘缓存 / 索引池等性能工程 | ❌ 不照搬 | 那是服务海量牌组的海豹核心级优化；插件规模下"文件 + 内存"足够 |
| 重量级帮助系统（全文检索、多级索引） | ⚠️ 简化 | 保留分主题帮助（3.8），不做检索引擎 |
| 染色器服务端（story-painter / log.weizaima） | ⚠️ 只兼容不自建 | 导出格式对齐染色器即可，不在插件里造在线服务 |
| 更新器 / 多平台打包链（sealupd / sealdice-build） | ❌ 不需要 | AstrBot 插件市场负责分发与更新 |
| 团队属性共享（ext_core_team） | ⚠️ 缓行 | 使用频率存疑，放路线图末端视需求再做 |
| **规则即数据、扩展即模块、骰点核心与平台解耦** | ✅ 照收 | 这三条是海豹真正的架构精华，全部落地（3.1/3.2/3.11/engine 独立） |

**一句话总结**：借它的"骨架"（数据驱动、扩展模型、引擎解耦），不借它的"皮"（自建 UI/协议/审核/更新器），能用 LLM 替代的静态机制一律替代。

---

## 7. 架构重构

### 7.1 目标目录结构

```
astrbot_plugin_trpgdice_rerolled/
├── main.py                  # 仅组装与生命周期
├── core/
│   ├── router.py            # 命令解析管线（重构自 handler/router.py）
│   ├── storage.py           # 统一存储层（P5 修复）
│   ├── systems.py           # 游戏系统模板加载器
│   ├── extensions.py        # 扩展(ext)注册与开关
│   └── persona.py           # 人设/LLM prompt 组装
├── engine/                  # 表达式引擎 v2（无 AstrBot 依赖）
├── systems/                 # coc7.py / dnd5e.py（薄逻辑层，模板在 data/systems/）
├── extensions/              # 内置玩法模块（硬编码分发，ExtBase 接口 + .ext 开关）：deck.py / reply.py / team.py / fun.py
├── handlers/                # 命令实现（瘦 Mixin，只做参数校验与调用）
├── llm/                     # 美化 / RP / NPC / 工具注册
├── logservice/              # 日志+小结+绘图+团录（现 component/log.py 等并入）
├── adapters/                # 平台适配器（现 component/platform_adapter 原样迁移）
└── data/                    # 统一数据目录（见 7.2）
```

### 7.2 统一存储层（修 P5）

`core/storage.py` 提供分域 API，底层用**单一 SQLite**（AstrBot 环境自带）：

```python
storage.get("rule", group_id)            # 群规则
storage.get("binding", group_id, user_id) # 群内绑卡
storage.get("initiative", group_id)       # 先攻表
storage.get("switch", group_id)           # bot 开关
storage.put("config_override", key, value)
```

- 迁移：首次启动检测旧 `cocrule.db`/`bot_state.json`/`plugin_overrides.json` 并自动迁入，迁移后旧文件改名为 `*.migrated` 备份不删除；
- 人物卡与日志保留文件存储（单文件可导出/可直接分发，是跑团用户刚需），不进 SQLite；
- 所有写路径沿用现有"tmp + os.replace"原子写模式。

### 7.3 命令解析管线（修 P12、P7）

对齐海豹 `cmd_parse.go` 的思路：

```
raw message → prefix 剥离(. 。 /) → cmd 词解析 → Args tokenizer(引号/空格感知)
→ ext/系统命令解析 → 分发到 handler(带统一解析结果对象)
```

- `Args` 对象提供 `next_str/next_int/next_expr/peek` 等方法，取代现在每个命令各写一套正则；
- 幽灵装饰器全部移除：Mixin 方法不再挂 `@filter.command`，router 是唯一入口（修 P7）；`_fix_handler_module_paths()` 补丁相应简化；
- 命令别名表数据化（`.r`=`.roll`、`.sc`=`.san` 等，兼容海豹习惯写法）。

### 7.4 兼容策略

- 命令面 100% 向后兼容：v2 的全部指令在 v3 保留原语义；
- 人物卡 JSON 格式不变（只增加 binding 存储）；日志文件格式不变；
- LLM 美化/RP/绘图全部默认保守配置，升级后行为与 v2 一致。

---

## 8. 删除清单

### 8.1 遗留文件（已确认零引用）

| 路径 | 删除理由 |
|---|---|
| `data/cmd_config.json` | 无代码引用 |
| `data/t2i_templates/`（2 个 html） | 无代码引用 |
| `V20_char_sheet/setup.sql` | 无代码引用 |
| `.omo/` | 工具会话残留 |
| 空的 `requirements.txt` | 依赖全部来自 AstrBot 环境（aiohttp/yaml/quart 均已随宿主存在），删除或补全二选一，建议补全后保留 |

### 8.2 死代码（全量阅读未发现调用点）

- `dice.roll_coc_bonus_penalty()`（bonus/penalty 逻辑在 parse 与 roll_attribute_* 中各有一份自己的实现）
- `log.halt_session()`（删除会话走 delete_session）
- `output.get_config_int() / has_output_template() / get_override_list()`
- `character.set_nickname()`（handler 层 `filter_set_nickname` 直接改卡数据，未走此函数）
- `dice.py` 中 `FORTUNE_REPLIES` 硬编码文案 → 迁到模板后删除

### 8.3 结构性删除

| 删除对象 | 替代 |
|---|---|
| `rules.py` 整套 SQLite 读写（cocrule.db 每次操作开关连接） | 统一存储层 |
| `save_character()` 内 60+ 行同义词表 | `data/synonyms.yaml`（可配置可增补），且同步策略改为"读时归一化"而非"写时复制全部键"（修 P6，人物卡文件体积降 3~4 倍） |
| 全部幽灵 `@filter.command` 装饰器 | router 唯一入口 |
| 旧正则表达式解析器（v3 稳定一个版本后） | engine/ |

---

## 9. 分期路线图

| 阶段 | 内容 | 特点 |
|---|---|---|
| **P0 地基**（先行） | 统一存储层 + 迁移脚本；命令解析管线；删死代码/遗留文件；修硬编码 | 无新功能，全是还债，风险最低收益最大 |
| **P1 核心对齐** | 表达式引擎 v2（含单测）→ 先攻持久化 v2 → 群内绑卡 → 帮助系统分主题 | 骰点体验质变 |
| **P2 规则体系** | 游戏系统模板 + coc7/dnd5e 迁入 + ext 开关（内置模块，无动态加载）+ setcoc 兼容层 → 牌堆 → 权限体系 → L1 数据包加载器 → OOC 发言括号规则 | 功能面追平海豹常用项 |
| **P3 LLM RP** | persona → LLM 动态回复（替代 reply）→ 检定后剧情描述 → RP 对话模式 → NPC 扮演 → 工具扩充 | 差异化卖点 |
| **P4 总结绘图** | 小结管理 → 人设一致性 → 团录导出 → txt 导出 | 闭环收尾 |

依赖关系：P1 的引擎与绑卡依赖 P0 存储层与解析管线；P2 依赖 P1 引擎（检定模板用表达式求值）；P3/P4 相对独立可穿插。

---

## 10. 风险与注意事项

1. **AstrBot 调度链约束**：v2 发现 `@event_message_type` 与 `@filter.command` 互斥，v3 继续坚持"router 唯一入口"，不要回退到混用装饰器方案；
2. **Mixin 巨类问题**：现 DicePlugin 继承 9 个 Mixin。重构时优先"组合"（各服务对象挂到 self）而非继续加继承层级，否则 `_fix_handler_module_paths` 这类补丁会越来越多；
3. **表达式引擎回退**：v2 引擎上线初期必须保留旧解析 fallback，跑团用户对"骰错了"零容忍；
4. **LLM 成本**：RP 描述/对话/小结全部带独立开关 + 独立 provider/model + 超时回退（沿用现有模式）；
5. **数据迁移**：SQLite 统一存储首次迁移必须可回滚（旧文件改名保留），迁移失败不阻塞启动；
6. **性能**：`add_message` 目前每条消息都全量 persist_group（写所有会话文件），日志量大时是隐患——存储层改造时改为"只写活跃会话 + 节流落盘"。

---

*文档版本：v3 · 2026-12-28 · v3 变更：3.11 扩展机制取舍——取消 L2 动态代码加载，玩法模块改为内置硬编码（统一 ExtBase 接口 + .ext 按群开关保留）；v2 变更：新增 3.11 扩展包兼容机制、第 6 节海豹取舍分析（不照搬清单）、5.1 OOC 发言括号规则；reply 引擎改为 LLM 动态回复；风铃昵称硬编码按测试用途保留*
