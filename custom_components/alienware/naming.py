"""设备命名的纯函数契约（不依赖 Home Assistant，测试可直跑）。

背景：外设灯条目里 ``name`` 往往是笼统的「灯」，真正能认人的型号在外设列表里
（``peripherals[].label`` = ``AW558``）。早先直接拿条目的 ``label/name`` 当设备名，
HA 设备列表里就多出一台叫「灯」的设备——看着像机身灯，实际是外设。
"""

from __future__ import annotations

from typing import Any

#: 条目的 name 只说明「这是一盏灯」，不能当设备名用。
GENERIC_NAMES = frozenset({"灯", "灯效", "外设灯", "light", "lights"})

FALLBACK_NAME = "外设"


def _clean(value: Any) -> str:
    return str(value or "").strip()


def peripheral_of(
    item: dict[str, Any] | None, peripherals: list[dict[str, Any]] | None
) -> dict[str, Any]:
    """按灯条目的 device 键（``periph:04ca_00a5``）找回对应的外设条目。"""
    key = _clean((item or {}).get("device"))
    if not key:
        return {}
    for periph in peripherals or []:
        if _clean(periph.get("device")) == key:
            return periph
    return {}


def peripheral_name(
    item: dict[str, Any] | None, peripherals: list[dict[str, Any]] | None
) -> str:
    """外设设备在 HA 里显示的名字：型号短名优先（AW558）。

    顺序：外设列表的 label → 灯条目自己的 label → 外设全名 → 条目 name。
    前两个是「能认人」的短名；外设全名（Alienware Advanced Gaming Mouse AW558）
    只在没有短名时兜底。笼统的「灯」永远不用。
    """
    periph = peripheral_of(item, peripherals)
    item = item or {}
    for candidate in (
        periph.get("label"),
        item.get("label"),
        periph.get("name"),
        item.get("name"),
    ):
        name = _clean(candidate)
        if name and name not in GENERIC_NAMES:
            return name
    return _clean(item.get("device")) or FALLBACK_NAME


def peripheral_model(
    item: dict[str, Any] | None, peripherals: list[dict[str, Any]] | None
) -> str:
    """设备卡片上的 model 行：有全名就写全名，没有就跟设备名一致。"""
    periph = peripheral_of(item, peripherals)
    full = _clean(periph.get("name"))
    return full or peripheral_name(item, peripherals)
