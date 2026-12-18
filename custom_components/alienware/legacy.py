"""v1.3.0 设备分层之前的机身灯残留判定（纯函数，不依赖 Home Assistant）。

判定只做「该删哪些旧实体」，必须能被单测直接覆盖：删实体不可撤销，一次误删
就是改名、区域、历史全丢。

关键前提是**设备归属**，这也是唯一可靠的区分手段：
- v1.2 及更早只有一个设备，identifiers = ``(domain, serial)``，13 个灯区都挂在它下面；
- v1.3.0 起同一组 identifiers 仍代表宿主电脑，机身灯区改挂 ``(domain, serial_chassis)``。

所以「挂在宿主设备上、且 id 在固定机身灯表里」的实体，必然是分层前的残留；当前
在用的机身灯永远挂在机身设备上，机身只是没插（``lighting.available: false``）时
不会被当成残留删掉。

另外三条保守闸门：
1. 必须有 ``serial``，且这一轮明确报了 ``lighting.available is false``；
2. 只认固定机身灯 id 表（13 个灯区 + 2 个聚合灯，见 docs/api.md）；
3. 这一轮仍在上报的灯（本体 / 效果下拉 / 节奏下拉 / 节奏毫秒）一律不删。
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

# 机身灯：13 个灯区 + 2 个聚合灯（keyboard / chassis）。
# 固定常量：App 的灯区表是稳定协议常量，不随会话变化。
LEGACY_CHASSIS_LIGHT_IDS = frozenset(
    {
        "zone_alien_head",
        "zone_screen_logo",
        "zone_power_button",
        "zone_macro_keys",
        "zone_kb_left",
        "zone_kb_mid_left",
        "zone_kb_mid_right",
        "zone_kb_right",
        "zone_touchpad",
        "zone_tron_left",
        "zone_tron_right",
        "zone_lcd_left",
        "zone_lcd_right",
        "keyboard",
        "chassis",
    }
)


def legacy_unique_ids(serial: str) -> set[str]:
    """某台机器的机身灯可能留下的全部 unique_id 形态。

    - 灯本体：``{serial}_{light_id}``
    - 效果下拉：``{serial}_effect_{light_id}``
    - 节奏下拉 / 节奏毫秒：作用域取 ``device``（机身灯都是 ``chassis``），
      缺 ``device`` 时退回 ``light_id``，两种都列上。
    """
    ids: set[str] = set()
    for light_id in LEGACY_CHASSIS_LIGHT_IDS:
        ids.add(f"{serial}_{light_id}")
        ids.add(f"{serial}_effect_{light_id}")
        ids.add(f"{serial}_tempo_{light_id}")
        ids.add(f"{serial}_tempo_ms_{light_id}")
    return ids


def _present_light_ids(data: Mapping[str, Any]) -> set[str]:
    return {
        str(item.get("id"))
        for item in data.get("lights") or []
        if isinstance(item, Mapping) and item.get("id")
    }


def legacy_entities_to_remove(
    serial: Any,
    host_device_id: str | None,
    data: Mapping[str, Any],
    entities: Iterable[tuple[str, str | None]],
) -> set[str]:
    """从已注册的实体里挑出可以删的旧机身灯残留。

    ``entities`` 是这个条目名下 ``(unique_id, device_id)`` 的序列。返回值只可能是
    ``legacy_unique_ids(serial)`` 的子集，且只会落在宿主设备上——机身设备上的实体
    无论机身是否插着都不会被选中。
    """
    lighting = data.get("lighting")
    if not serial or not host_device_id or not isinstance(lighting, Mapping):
        # 老版 App 没有 lighting 段：判断不了有没有真机身，一条都不删
        return set()
    if lighting.get("available") is not False:
        # 只要不是明确「没接管机身灯控」，就当机身灯还在用
        return set()

    serial = str(serial)
    candidates = legacy_unique_ids(serial)

    present = _present_light_ids(data)
    keep: set[str] = set()
    for light_id in present:
        keep.add(f"{serial}_{light_id}")
        keep.add(f"{serial}_effect_{light_id}")
        keep.add(f"{serial}_tempo_{light_id}")
        keep.add(f"{serial}_tempo_ms_{light_id}")

    return {
        unique_id
        for unique_id, device_id in entities
        if unique_id in candidates
        and device_id == host_device_id
        and unique_id not in keep
    }
