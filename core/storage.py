"""统一存储层：单一 SQLite（data/dice.db）+ 4 张表。

表结构（对应 OPTIMIZATION_AND_ESTIMATE.md E2「存储层做小」）：
  group_rule(group_id, rule, updated_at)                     群 COC 规则（吃掉 cocrule.db）
  group_binding(group_id, user_id, chara_id, updated_at)    群内绑卡
  initiative(group_id, items(JSON), current_index, updated_at)  先攻表（吃掉内存 dict）
  kv_config(key, value(JSON), updated_at)                   杂项（bot_state / plugin_overrides / 计数）

设计要点：
- 单连接 + RLock + WAL，避免 rules.py 那种「每次操作开关连接」；
- 迁移单向：首次启动把 cocrule.db / bot_state.json / plugin_overrides.json 迁入，
  旧文件改名为 *.migrated 保留（不删除，可人工回查）；
- 每日首次启动打一份 zip 备份（dice.db + chara_data），保留最近 N 份；
- 读接口永不抛异常（失败返回默认值），写接口返回 bool，调用方无需 try/except；
- 人物卡与跑团日志仍保留文件存储（单文件可导出/可分发），不进 SQLite。
"""

from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
import zipfile
from typing import Any, Dict, List, Optional

PLUGIN_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(PLUGIN_DIR, "data")
DB_PATH = os.path.join(DATA_DIR, "dice.db")
CHARA_DIR = os.path.join(PLUGIN_DIR, "chara_data")
BACKUP_DIR = os.path.join(DATA_DIR, "backups")
BACKUP_KEEP = 7

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS group_rule (
    group_id   TEXT PRIMARY KEY,
    rule       INTEGER NOT NULL,
    updated_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS group_binding (
    group_id   TEXT NOT NULL,
    user_id    TEXT NOT NULL,
    chara_id   TEXT NOT NULL,
    updated_at INTEGER NOT NULL,
    PRIMARY KEY (group_id, user_id)
);
CREATE TABLE IF NOT EXISTS initiative (
    group_id      TEXT PRIMARY KEY,
    items         TEXT NOT NULL,
    current_index INTEGER NOT NULL,
    updated_at    INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS kv_config (
    key        TEXT PRIMARY KEY,
    value      TEXT NOT NULL,
    updated_at INTEGER NOT NULL
);
"""

_lock = threading.RLock()
_conn: Optional[sqlite3.Connection] = None
_db_path: str = DB_PATH
_chara_dir: str = CHARA_DIR
_backup_dir: str = BACKUP_DIR


# --------------------------------------------------------------------------- #
# 连接管理
# --------------------------------------------------------------------------- #

def configure(
    db_path: Optional[str] = None,
    chara_dir: Optional[str] = None,
    backup_dir: Optional[str] = None,
) -> None:
    """重定向存储路径并重置连接（测试用；生产环境不要调用）。"""
    global _conn, _db_path, _chara_dir, _backup_dir
    with _lock:
        if _conn is not None:
            try:
                _conn.close()
            except Exception:
                pass
        _conn = None
        if db_path is not None:
            _db_path = db_path
        if chara_dir is not None:
            _chara_dir = chara_dir
        if backup_dir is not None:
            _backup_dir = backup_dir


def db_path() -> str:
    return _db_path


def _connect() -> sqlite3.Connection:
    global _conn
    if _conn is not None:
        return _conn
    folder = os.path.dirname(_db_path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    conn = sqlite3.connect(_db_path, check_same_thread=False, timeout=10)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
    except sqlite3.Error:
        pass
    conn.executescript(_SCHEMA_SQL)
    conn.commit()
    _conn = conn
    return conn


def _now() -> int:
    return int(time.time())


def _dump(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


def _load(raw: Optional[str], default: Any = None) -> Any:
    if raw is None:
        return default
    try:
        return json.loads(raw)
    except (TypeError, ValueError):
        return default


def _warn(where: str, exc: Exception) -> None:
    print(f"[TRPGDice][storage] {where} 失败: {exc}")


# --------------------------------------------------------------------------- #
# 群规则（setcoc）
# --------------------------------------------------------------------------- #

def get_rule(group_id: Any, default: Optional[int] = None) -> Optional[int]:
    """读取群 COC 规则编号；没有记录或读取失败时返回 default。"""
    key = str(group_id)
    with _lock:
        try:
            row = _connect().execute(
                "SELECT rule FROM group_rule WHERE group_id = ?", (key,)
            ).fetchone()
        except sqlite3.Error as exc:
            _warn("get_rule", exc)
            return default
    if row is None:
        return default
    try:
        return int(row["rule"])
    except (TypeError, ValueError):
        return default


def set_rule(group_id: Any, rule: int) -> bool:
    key = str(group_id)
    with _lock:
        try:
            conn = _connect()
            conn.execute(
                "INSERT INTO group_rule(group_id, rule, updated_at) VALUES(?,?,?) "
                "ON CONFLICT(group_id) DO UPDATE SET rule=excluded.rule, updated_at=excluded.updated_at",
                (key, int(rule), _now()),
            )
            conn.commit()
            return True
        except (sqlite3.Error, TypeError, ValueError) as exc:
            _warn("set_rule", exc)
            return False


# --------------------------------------------------------------------------- #
# 群内绑卡
# --------------------------------------------------------------------------- #

def get_binding(group_id: Any, user_id: Any) -> Optional[str]:
    """返回该用户在本群绑定的人物卡 ID；未绑定返回 None。"""
    if group_id in (None, "") or user_id in (None, ""):
        return None
    with _lock:
        try:
            row = _connect().execute(
                "SELECT chara_id FROM group_binding WHERE group_id = ? AND user_id = ?",
                (str(group_id), str(user_id)),
            ).fetchone()
        except sqlite3.Error as exc:
            _warn("get_binding", exc)
            return None
    return str(row["chara_id"]) if row is not None else None


def set_binding(group_id: Any, user_id: Any, chara_id: Any) -> bool:
    if group_id in (None, "") or user_id in (None, "") or not chara_id:
        return False
    with _lock:
        try:
            conn = _connect()
            conn.execute(
                "INSERT INTO group_binding(group_id, user_id, chara_id, updated_at) VALUES(?,?,?,?) "
                "ON CONFLICT(group_id, user_id) DO UPDATE SET chara_id=excluded.chara_id, "
                "updated_at=excluded.updated_at",
                (str(group_id), str(user_id), str(chara_id), _now()),
            )
            conn.commit()
            return True
        except sqlite3.Error as exc:
            _warn("set_binding", exc)
            return False


def delete_binding(group_id: Any, user_id: Any) -> bool:
    if group_id in (None, "") or user_id in (None, ""):
        return False
    with _lock:
        try:
            conn = _connect()
            conn.execute(
                "DELETE FROM group_binding WHERE group_id = ? AND user_id = ?",
                (str(group_id), str(user_id)),
            )
            conn.commit()
            return True
        except sqlite3.Error as exc:
            _warn("delete_binding", exc)
            return False


def list_bindings(group_id: Any) -> Dict[str, str]:
    """返回本群全部绑定 {user_id: chara_id}。"""
    result: Dict[str, str] = {}
    if group_id in (None, ""):
        return result
    with _lock:
        try:
            rows = _connect().execute(
                "SELECT user_id, chara_id FROM group_binding WHERE group_id = ?",
                (str(group_id),),
            ).fetchall()
        except sqlite3.Error as exc:
            _warn("list_bindings", exc)
            return result
    for row in rows:
        result[str(row["user_id"])] = str(row["chara_id"])
    return result


def clear_group(group_id: Any) -> bool:
    """清理某个群的全部绑定与先攻（成员退群等场景使用）。"""
    if group_id in (None, ""):
        return False
    with _lock:
        try:
            conn = _connect()
            conn.execute("DELETE FROM group_binding WHERE group_id = ?", (str(group_id),))
            conn.execute("DELETE FROM initiative WHERE group_id = ?", (str(group_id),))
            conn.commit()
            return True
        except sqlite3.Error as exc:
            _warn("clear_group", exc)
            return False


# --------------------------------------------------------------------------- #
# 先攻表
# --------------------------------------------------------------------------- #

def get_initiative(group_id: Any) -> Dict[str, Any]:
    """返回 {"items": [{"name","init_value","player_id"}], "current_index": int}。

    没有记录时返回空表（current_index = -1，与 v2「清空后」语义一致）。
    """
    empty: Dict[str, Any] = {"items": [], "current_index": -1}
    if group_id in (None, ""):
        return empty
    with _lock:
        try:
            row = _connect().execute(
                "SELECT items, current_index FROM initiative WHERE group_id = ?",
                (str(group_id),),
            ).fetchone()
        except sqlite3.Error as exc:
            _warn("get_initiative", exc)
            return empty
    if row is None:
        return empty

    items = _load(row["items"], [])
    if not isinstance(items, list):
        items = []
    clean: List[Dict[str, Any]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        try:
            clean.append(
                {
                    "name": str(item.get("name") or ""),
                    "init_value": int(item.get("init_value") or 0),
                    "player_id": str(item.get("player_id") or ""),
                }
            )
        except (TypeError, ValueError):
            continue
    try:
        current_index = int(row["current_index"])
    except (TypeError, ValueError):
        current_index = -1
    return {"items": clean, "current_index": current_index}


def set_initiative(group_id: Any, items: List[Dict[str, Any]], current_index: int) -> bool:
    if group_id in (None, ""):
        return False
    payload: List[Dict[str, Any]] = []
    for item in items or []:
        if not isinstance(item, dict):
            continue
        try:
            payload.append(
                {
                    "name": str(item.get("name") or ""),
                    "init_value": int(item.get("init_value") or 0),
                    "player_id": str(item.get("player_id") or ""),
                }
            )
        except (TypeError, ValueError):
            continue
    with _lock:
        try:
            conn = _connect()
            conn.execute(
                "INSERT INTO initiative(group_id, items, current_index, updated_at) VALUES(?,?,?,?) "
                "ON CONFLICT(group_id) DO UPDATE SET items=excluded.items, "
                "current_index=excluded.current_index, updated_at=excluded.updated_at",
                (str(group_id), _dump(payload), int(current_index), _now()),
            )
            conn.commit()
            return True
        except (sqlite3.Error, TypeError, ValueError) as exc:
            _warn("set_initiative", exc)
            return False


def clear_initiative(group_id: Any) -> bool:
    return set_initiative(group_id, [], -1)


# --------------------------------------------------------------------------- #
# KV 配置
# --------------------------------------------------------------------------- #

def kv_get(key: str, default: Any = None) -> Any:
    with _lock:
        try:
            row = _connect().execute(
                "SELECT value FROM kv_config WHERE key = ?", (str(key),)
            ).fetchone()
        except sqlite3.Error as exc:
            _warn(f"kv_get({key})", exc)
            return default
    if row is None:
        return default
    return _load(row["value"], default)


def kv_set(key: str, value: Any) -> bool:
    with _lock:
        try:
            conn = _connect()
            conn.execute(
                "INSERT INTO kv_config(key, value, updated_at) VALUES(?,?,?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at",
                (str(key), _dump(value), _now()),
            )
            conn.commit()
            return True
        except (sqlite3.Error, TypeError, ValueError) as exc:
            _warn(f"kv_set({key})", exc)
            return False


def kv_delete(key: str) -> bool:
    with _lock:
        try:
            conn = _connect()
            conn.execute("DELETE FROM kv_config WHERE key = ?", (str(key),))
            conn.commit()
            return True
        except sqlite3.Error as exc:
            _warn(f"kv_delete({key})", exc)
            return False


def kv_increment(key: str, delta: int = 1) -> int:
    """原子自增并返回新值；失败返回 0（调用方应容忍）。"""
    with _lock:
        try:
            conn = _connect()
            row = conn.execute(
                "SELECT value FROM kv_config WHERE key = ?", (str(key),)
            ).fetchone()
            current = _load(row["value"], 0) if row is not None else 0
            try:
                current = int(current)
            except (TypeError, ValueError):
                current = 0
            new_value = current + int(delta)
            conn.execute(
                "INSERT INTO kv_config(key, value, updated_at) VALUES(?,?,?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at",
                (str(key), _dump(new_value), _now()),
            )
            conn.commit()
            return new_value
        except (sqlite3.Error, TypeError, ValueError) as exc:
            _warn(f"kv_increment({key})", exc)
            return 0


# --------------------------------------------------------------------------- #
# 迁移与备份
# --------------------------------------------------------------------------- #

def _rename_migrated(path: str) -> None:
    """把旧存储文件改名为 *.migrated（保留内容，不再被读取）。"""
    target = path + ".migrated"
    try:
        os.replace(path, target)
    except OSError as exc:
        _warn(f"rename {os.path.basename(path)}", exc)


def _read_legacy_rules(path: str) -> List[tuple]:
    rows: List[tuple] = []
    conn = None
    try:
        conn = sqlite3.connect(path)
        cursor = conn.execute("SELECT GroupID, Rule FROM GroupRule")
        for group_id, rule in cursor.fetchall():
            try:
                rows.append((str(group_id), int(rule)))
            except (TypeError, ValueError):
                continue
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass
    return rows


def _read_json_file(path: str) -> Any:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def migrate_legacy() -> List[str]:
    """把旧存储单向迁入统一存储，返回迁移记录（用于启动日志）。

    幂等：旧文件一旦改名为 *.migrated 就不会再被处理。
    """
    notes: List[str] = []
    data_dir = os.path.dirname(_db_path) or DATA_DIR

    legacy_db = os.path.join(data_dir, "cocrule.db")
    if os.path.isfile(legacy_db):
        try:
            rows = _read_legacy_rules(legacy_db)
            moved = 0
            for group_id, rule in rows:
                if set_rule(group_id, rule):
                    moved += 1
            _rename_migrated(legacy_db)
            notes.append(f"cocrule.db → group_rule（{moved}/{len(rows)} 条）")
        except Exception as exc:  # 迁移失败不阻塞启动
            notes.append(f"cocrule.db 迁移失败: {exc}")

    legacy_bot_state = os.path.join(data_dir, "bot_state.json")
    if os.path.isfile(legacy_bot_state) and kv_get("bot_state") is None:
        try:
            payload = _read_json_file(legacy_bot_state)
            if isinstance(payload, dict):
                kv_set("bot_state", payload)
                _rename_migrated(legacy_bot_state)
                notes.append("bot_state.json → kv_config(bot_state)")
        except Exception as exc:
            notes.append(f"bot_state.json 迁移失败: {exc}")

    legacy_overrides = os.path.join(data_dir, "plugin_overrides.json")
    if os.path.isfile(legacy_overrides) and kv_get("plugin_overrides") is None:
        try:
            payload = _read_json_file(legacy_overrides)
            if isinstance(payload, dict):
                kv_set("plugin_overrides", payload)
                _rename_migrated(legacy_overrides)
                notes.append("plugin_overrides.json → kv_config(plugin_overrides)")
        except Exception as exc:
            notes.append(f"plugin_overrides.json 迁移失败: {exc}")

    return notes


def _prune_backups(keep: int) -> None:
    try:
        names = sorted(
            name
            for name in os.listdir(_backup_dir)
            if name.startswith("backup-") and name.endswith(".zip")
        )
    except OSError:
        return
    for name in names[:-max(1, int(keep))]:
        try:
            os.remove(os.path.join(_backup_dir, name))
        except OSError:
            continue


def backup_daily(keep: int = BACKUP_KEEP) -> Optional[str]:
    """每日首次启动备份一次 dice.db + chara_data，返回备份路径；当天已备份返回 None。"""
    today = time.strftime("%Y-%m-%d")
    if kv_get("backup.last_date") == today:
        return None

    os.makedirs(_backup_dir, exist_ok=True)
    path = os.path.join(_backup_dir, f"backup-{today}.zip")
    tmp_path = path + ".tmp"

    with zipfile.ZipFile(tmp_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for suffix in ("", "-wal", "-shm"):
            candidate = _db_path + suffix
            if os.path.isfile(candidate):
                zf.write(candidate, arcname=os.path.basename(candidate))
        if os.path.isdir(_chara_dir):
            for root, _dirs, files in os.walk(_chara_dir):
                for name in files:
                    full = os.path.join(root, name)
                    rel = os.path.relpath(full, _chara_dir).replace(os.sep, "/")
                    try:
                        zf.write(full, arcname=f"chara_data/{rel}")
                    except OSError:
                        continue

    os.replace(tmp_path, path)
    kv_set("backup.last_date", today)
    _prune_backups(keep)
    return path


def init() -> List[str]:
    """插件启动时调用：建表 → 迁移 → 每日备份。任何异常都不抛出。"""
    notes: List[str] = []
    try:
        _connect()
    except Exception as exc:
        _warn("init", exc)
        return [f"存储初始化失败: {exc}"]

    try:
        notes.extend(migrate_legacy())
    except Exception as exc:
        notes.append(f"迁移异常: {exc}")

    try:
        path = backup_daily()
        if path:
            notes.append(f"已备份: {os.path.basename(path)}")
    except Exception as exc:
        notes.append(f"备份失败: {exc}")

    return notes
