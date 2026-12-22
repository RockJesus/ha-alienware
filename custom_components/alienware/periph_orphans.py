"""外设孤儿判定的纯函数契约（不依赖 Home Assistant，测试可直跑）。

背景：一台外设会暴露多个 HID 接口，插拔或换口后 VID:PID 枚举顺序可能变，
App 下一轮就不再上报旧的那个 `periph:` 键；注册表里对应的设备和实体却会
一直挂着、永远 unavailable。这里只算「哪些外设键是当前数据里已经没有的」，
注册表读写在 prune.py。
"""

from __future__ import annotations

from typing import Any


def active_periph_keys(peripherals: list[dict[str, Any]] | None) -> set[str]:
    """当前 App 还在上报的外设 `device` 键（`periph:xxxx`）。"""
    return {
        str(item.get("device") or "")
        for item in peripherals or []
        if str(item.get("device") or "").startswith("periph:")
    }


def orphan_periph_keys(
    active: set[str], identifiers: Any, serial: str
) -> set[str]:
    """从一台设备的 identifiers 里拆出「已经不在 active 里的外设键」。

    注册表里外设设备的 identifier 形如 `(domain, f"{serial}_periph:xx_yy")`；
    宿主是 `(domain, serial)`，机身是 `(domain, f"{serial}_chassis")`，
    后两者不参与外设清理。
    """
    prefix = f"{serial}_"
    orphans: set[str] = set()
    for ident in identifiers or []:
        if not isinstance(ident, (tuple, list)) or len(ident) != 2:
            continue
        ident_key = str(ident[1] or "")
        if not ident_key.startswith(prefix):
            continue
        key = ident_key[len(prefix) :]
        if key.startswith("periph:") and key not in active:
            orphans.add(key)
    return orphans
