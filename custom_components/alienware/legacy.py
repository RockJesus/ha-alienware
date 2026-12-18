"""v1.3.0 设备分层之前的机身灯残留判定（纯函数，不依赖 Home Assistant）。

为什么单独拆出来：这段判定只做「该删哪些旧实体」，必须能被单测直接覆盖。
判定一旦放宽，一次轮询少报就会把用户实体删掉，改名/区域/历史全丢，属于不可撤销
的破坏，所以要拿测试钉死。

规则只有三条，且都是白名单：
1. 必须有 ``serial``，且这一轮明确报了 ``lighting.available is false``；
2. 只认固定机身灯 id 表（13 个灯区 + 2 个聚合灯，见 docs/api.md）；
3. 这一轮仍在上报的灯（本体 / 效果下拉 / 节奏下拉 / 节奏毫秒）一律不删。
"""

from __future__ import annotations

from collections.abc import Mapping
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
    serial: Any, data: Mapping[str, Any], existing: set[str]
) -> set[str]:
    """从已注册的 unique_id 里挑出可以删的旧机身灯实体。

    ``existing`` 是这个条目在实体注册表里的全部 unique_id。返回值只可能是
    ``legacy_unique_ids(serial)`` 的子集——本函数永远不碰别的实体。
    """
    lighting = data.get("lighting")
    if not serial or not isinstance(lighting, Mapping):
        # 老版 App 没有 lighting 段：判断不了有没有真机身，一条都不删
        return set()
    if lighting.get("available") is not False:
        # 只要不是明确「没接管机身灯控」，就当机身灯还存在
        return set()

    serial = str(serial)
    candidates = legacy_unique_ids(serial) & existing
    present = _present_light_ids(data)

    keep: set[str] = set()
    for light_id in present:
        keep.add(f"{serial}_{light_id}")
        keep.add(f"{serial}_effect_{light_id}")
        keep.add(f"{serial}_tempo_{light_id}")
        keep.add(f"{serial}_tempo_ms_{light_id}")

    return candidates - keep
