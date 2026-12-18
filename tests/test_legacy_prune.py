"""机身灯残留清理的判定契约。

钉死的是「机身只是没插时，绝不能删正在用的机身灯实体」：删实体不可撤销，删掉再
回来就是新实体，改名、区域、历史全丢。判定函数不依赖 Home Assistant，这里能直跑。

两个设备 id：
- ``HOST``：宿主电脑，identifiers = (domain, serial)，v1.2 起没变过，旧的 13 个灯区挂这儿
- ``CHASSIS``：Alienware 机身，identifiers = (domain, serial_chassis)，当前机身灯挂这儿
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

_LEGACY_PATH = (
    Path(__file__).parents[1] / "custom_components" / "alienware" / "legacy.py"
)
_spec = importlib.util.spec_from_file_location("alienware_legacy", _LEGACY_PATH)
assert _spec and _spec.loader
legacy = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(legacy)

LEGACY_CHASSIS_LIGHT_IDS = legacy.LEGACY_CHASSIS_LIGHT_IDS
legacy_entities_to_remove = legacy.legacy_entities_to_remove
legacy_unique_ids = legacy.legacy_unique_ids

SERIAL = "SN1234"
HOST = "dev_host"
CHASSIS = "dev_chassis"
ALL_LEGACY = legacy_unique_ids(SERIAL)


def _data(lights: list[dict], available: bool | None = None) -> dict:
    data: dict = {"serial": SERIAL, "host": {"name": "iMac"}}
    if available is not None:
        data["lighting"] = {"available": available, "zones": 0 if not available else 13}
    data["lights"] = lights
    return data


def _on_host(unique_ids: set[str]) -> list[tuple[str, str | None]]:
    return [(uid, HOST) for uid in unique_ids]


def test_chassis_device_entities_never_removed() -> None:
    """机身没插时，挂在机身设备上的当前灯区实体必须原样保留。"""
    data = _data([], available=False)
    entities = [(uid, CHASSIS) for uid in ALL_LEGACY]
    assert legacy_entities_to_remove(SERIAL, HOST, data, entities) == set()


def test_host_leftovers_removed_when_chassis_unplugged() -> None:
    """真残留：宿主设备上的旧机身灯实体，机身没接管时才清。"""
    data = _data([], available=False)
    assert (
        legacy_entities_to_remove(SERIAL, HOST, data, _on_host(ALL_LEGACY)) == ALL_LEGACY
    )


def test_without_lighting_section_removes_nothing() -> None:
    """老版 App 没有 lighting 段：判断不了有没有真机身，一条都不删。"""
    data = _data([], available=None)
    assert legacy_entities_to_remove(SERIAL, HOST, data, _on_host(ALL_LEGACY)) == set()


def test_lighting_available_removes_nothing() -> None:
    """明确接管了机身灯控时，旧实体也可能正被刷新，不动它们。"""
    data = _data([], available=True)
    assert legacy_entities_to_remove(SERIAL, HOST, data, _on_host(ALL_LEGACY)) == set()


def test_missing_peripheral_or_sensor_never_deleted() -> None:
    """外设拔掉、温度键读不到这类「合理少报」不得触发删除。"""
    existing = {
        f"{SERIAL}_periph_0x0b05_0x1856",
        f"{SERIAL}_temp_cpu",
        f"{SERIAL}_temp_cpu_note",
        f"{SERIAL}_fan_0",
        f"{SERIAL}_light_control",
    }
    data = _data([], available=False)
    entities = [(uid, HOST) for uid in existing]
    assert legacy_entities_to_remove(SERIAL, HOST, data, entities) == set()


def test_present_light_is_kept_even_if_available_false() -> None:
    """这一轮还在报的灯（老 App 没有 device 段、灯落在宿主上），也要留着。"""
    data = _data([{"id": "zone_kb_left"}], available=False)
    removable = legacy_entities_to_remove(SERIAL, HOST, data, _on_host(ALL_LEGACY))
    assert f"{SERIAL}_zone_kb_left" not in removable
    assert f"{SERIAL}_effect_zone_kb_left" not in removable
    assert f"{SERIAL}_keyboard" in removable


def test_tempo_scope_on_device_is_covered() -> None:
    """节奏下拉的唯一键用 device（机身=chassis），旧残留也要能清到。"""
    data = _data([], available=False)
    removable = legacy_entities_to_remove(SERIAL, HOST, data, _on_host(ALL_LEGACY))
    assert f"{SERIAL}_tempo_chassis" in removable
    assert f"{SERIAL}_tempo_ms_chassis" in removable


def test_other_entries_untouched() -> None:
    """别的机器的实体、或本机非灯区实体都不在候选集合里。"""
    existing = {f"OTHER_{light_id}" for light_id in LEGACY_CHASSIS_LIGHT_IDS}
    existing |= {f"{SERIAL}_temp_gpu", f"{SERIAL}_fan_1"}
    data = _data([], available=False)
    entities = [(uid, HOST) for uid in existing]
    assert legacy_entities_to_remove(SERIAL, HOST, data, entities) == set()


def test_missing_serial_or_host_device_removes_nothing() -> None:
    data = _data([], available=False)
    assert (
        legacy_entities_to_remove(None, HOST, data, _on_host(ALL_LEGACY)) == set()
    )
    assert (
        legacy_entities_to_remove(SERIAL, None, data, _on_host(ALL_LEGACY)) == set()
    )


def test_entity_without_device_removed_nothing() -> None:
    """device_id 为空（还没落库）时按「不确定」处理，不删。"""
    data = _data([], available=False)
    entities = [(uid, None) for uid in ALL_LEGACY]
    assert legacy_entities_to_remove(SERIAL, HOST, data, entities) == set()
