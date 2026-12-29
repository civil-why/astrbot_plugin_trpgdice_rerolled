"""核心基础设施包（与 AstrBot 运行时解耦，便于单测）。

- storage  : 统一存储层（单一 SQLite + 迁移 + 备份）
- args     : 命令解析工具（前缀剥离 / 分词 / Args）
- synonyms : 人物卡属性同义词（读时归一化）
- speak    : 统一发言出口（OOC 括号规则）
"""
