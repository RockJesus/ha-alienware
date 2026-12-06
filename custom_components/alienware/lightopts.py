"""灯条目的「作用域」与「节奏口径」，select / number 两个平台共用。

为什么单独抽出来：效果是每盏灯一个（按 light_id），节奏是整机一个（按 device），
两个平台都要按同一套规则分组。各写一份的结果是「下拉去重了、毫秒没去重」这种
一半对一半错的状态，而这种错在界面上看起来只是「怎么多出来 13 个控件」。
"""

from __future__ import annotations

from typing import Any

# 三档的代表毫秒值。外设协议（AW558 BacklitTempo）只有三档，机身是连续值，
# 4000/2500/1200 是两边都能表达的共同口径。
TEMPO_MS: dict[str, int] = {"慢": 4000, "中": 2500, "快": 1200}
TEMPO_TITLES: list[str] = ["慢", "中", "快"]


def tempo_title(ms: float | int | None) -> str | None:
    """毫秒折成档位：≥3500 慢，≤1500 快，其余中。"""
    if ms is None:
        return None
    value = float(ms)
    if value >= 3500:
        return "慢"
    if value <= 1500:
        return "快"
    return "中"


def tempo_ms_of(item: dict[str, Any]) -> int | None:
    """取一条灯当前节奏的毫秒值。

    tempo_ms 是 v2.28.7 之后 App 加的字段；老版 App 只有 tempo（机身为毫秒、
    外设为 0/1/2 档位索引），所以只有明显是毫秒（≥100）时才拿来用，
    否则宁可返回 None 让实体显示「未知」，也不要把档位索引 2 当成 2 毫秒。
    """
    value = item.get("tempo_ms")
    if isinstance(value, (int, float)):
        return int(value)
    raw = item.get("tempo")
    if isinstance(raw, (int, float)) and raw >= 100:
        return int(raw)
    return None


def scope_of(item: dict[str, Any], scope_key: str | None) -> str | None:
    """这条灯属于哪个作用域。没有 id 的条目直接跳过。"""
    light_id = item.get("id")
    if not light_id:
        return None
    if scope_key is None:
        return str(light_id)
    value = item.get(scope_key)
    return str(value) if value else str(light_id)


def members_of(
    data: dict[str, Any], scope: str, scope_key: str | None
) -> list[dict[str, Any]]:
    """同一作用域下的所有灯条目。"""
    return [
        item
        for item in (data or {}).get("lights", [])
        if scope_of(item, scope_key) == scope
    ]


def payload_light_id(members: list[dict[str, Any]], scope: str) -> str:
    """指令发给谁。分组作用域下优先挑聚合灯（整机灯），没有再退第一个成员。"""
    for item in members:
        if item.get("kind") == "group":
            return str(item.get("id"))
    return str(members[0].get("id")) if members else scope


def base_name(
    item: dict[str, Any], members: list[dict[str, Any]], scope: str, scope_key: str | None
) -> str:
    """实体名的主语部分。

    外设的灯名可能带着设备短名前缀，剥掉，否则会拼成「AW558 AW558 灯 效果」。
    机身十几个灯区共用一个节奏，名字里带区名没意义，统一叫「机身」。
    """
    if scope_key == "device" and len(members) > 1:
        return "机身"
    raw = str(item.get("name") or scope)
    label = item.get("label")
    if label and raw.startswith(str(label)):
        raw = raw[len(str(label)):].strip() or raw
    return raw
