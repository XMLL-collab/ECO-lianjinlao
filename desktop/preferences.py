"""Non-sensitive per-user recipe parameters. Keep credentials and chat out of this file."""

import json
from functools import lru_cache
import os
from pathlib import Path
import tempfile

import service as api

FIELDS = ("budget", "count", "fee", "sort", "mix", "limit")


def defaults():
    return dict(
        mode="pink",
        budget="2000",
        count="1",
        fee="0",
        sort=next(iter(api.SORT)),
        mix="2",
        limit="0.14999",
        pools={k: v.copy() for k, v in api.DEFAULTS.items()},
    )


@lru_cache(maxsize=2)
def choices(mode):
    return tuple(
        k for k, p in api.engine.catalog(mode).items() if mode == "pink" or p["kind"] == "knife"
    )


def checked(field, value):
    if not isinstance(value, str):
        raise api.UserError("参数格式有误。")
    value = value.strip()
    allowed = {
        "mode": (api.DEFAULTS, "请选择十粉上红或五红刀套。"),
        "sort": (api.SORT, "请选择有效的排序方式。"),
        "mix": (("1", "2", "3"), "最多混池数须在 1 至 3 之间。"),
        "count": (tuple(map(str, range(1, 21))), "炉数须在 1 至 20 之间。"),
    }
    if field in allowed:
        options, message = allowed[field]
        if value not in options:
            raise api.UserError(message)
    else:
        numbers = defaults()
        numbers[field] = value
        api.settings(*(numbers[k] for k in FIELDS))
    return value


def checked_pools(mode, names):
    fixed = list(api.engine.GLOVES) if mode == "gold" else []
    if not isinstance(names, list) or names[: len(fixed)] != fixed:
        raise api.UserError("五红须保留死手、二代、三代。")
    selected = names[len(fixed) :]
    if not 1 <= len(selected) <= (8 if mode == "pink" else 10):
        raise api.UserError("请选择 1 至 8 个收藏品。" if mode == "pink" else "请选择 1 至 10 个刀池。")
    if any(k not in choices(mode) for k in selected) or len(set(selected)) != len(selected):
        raise api.UserError("有重复或未知的收藏品或刀池。")
    return names.copy()


def normalize(raw, fallback=None):
    """Restore valid fields independently. An edit in progress must not discard other changes."""
    values = defaults()
    original = fallback or defaults()
    skipped = False
    for field in ("mode", *FIELDS):
        try:
            values[field] = checked(field, raw.get(field))
        except api.UserError:
            values[field] = original[field]
            skipped = True
    for mode in api.DEFAULTS:
        try:
            pools = raw.get("pools")
            values["pools"][mode] = checked_pools(
                mode, pools.get(mode) if isinstance(pools, dict) else None
            )
        except api.UserError:
            values["pools"][mode] = original["pools"][mode].copy()
            skipped = True
    return values, skipped


class Preferences:
    def __init__(self, path):
        self.path = path
        self.saved = defaults()
        self.note = "参数自动保存"
        self.read_only = False
        if path is None:
            self.note = "参数仅本次有效"
            self.read_only = True
            return
        try:
            with path.open("rb") as f:
                data = f.read(32769)
            if len(data) > 32768:
                raise ValueError
            raw = json.loads(data)
            if not isinstance(raw, dict):
                raise ValueError
            if raw.get("version") != 1:
                self.read_only = True
                self.note = "参数版本不兼容，本次不写入"
                return
            self.saved, skipped = normalize(raw)
            self.note = "已恢复有效参数，部分已重置" if skipped else "已恢复上次参数"
        except FileNotFoundError:
            pass
        except (ValueError, RecursionError):
            self.note = "参数文件损坏，已用默认值"
        except OSError:
            self.note = "参数读取失败，本次不写入"
            self.read_only = True

    def save(self, raw):
        if self.read_only:
            return
        values, skipped = normalize(raw, self.saved)
        if values != self.saved:
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                temp = tempfile.NamedTemporaryFile(
                    mode="w", encoding="utf-8", dir=self.path.parent, delete=False
                )
                try:
                    with temp:
                        json.dump({"version": 1, **values}, temp, ensure_ascii=False, indent=2)
                    os.replace(temp.name, self.path)
                finally:
                    Path(temp.name).unlink(missing_ok=True)
            except OSError:
                self.note = "参数保存失败，请检查目录权限"
                return
            self.saved = values
            self.note = "参数已保存"
        elif self.note.startswith("请检查"):
            self.note = "参数自动保存"
        if skipped:
            self.note = "请检查参数，无效项未保存"
