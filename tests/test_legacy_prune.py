"""机身灯残留清理的判定契约。

这几条用例钉死的是「一次轮询少报，绝不许删用户实体」：删实体是不可撤销的，
删掉再回来就是新实体，改名、区域、历史全丢。判定函数不依赖 Home Assistant，
所以这里能直接跑。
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
ALL_LEGACY = legacy_unique_ids(SERIAL)


def _data(lights: list[dict], available: bool | None = None) -> dict:
    data: dict = {"serial": SERIAL, "host": {"name": "iMac"}}
    if available is not None:
        data["lighting"] = {"available": available, "zones": 0 if not available else 13}
    data["lights"] = lights
    return data


def test_without_lighting_section_removes_nothing() -> None:
    """老版 App 没有 lighting 段：判断不了有没有真机身，一条都不删。"""
    data = _data([], available=None)
    assert legacy_entities_to_remove(SERIAL, data, ALL_LEGACY) == set()


def test_lighting_available_removes_nothing() -> None:
    """明确接管了机身灯控时，旧的机身灯实体变成真灯，不动它们。"""
    data = _data([], available=True)
    assert legacy_entities_to_remove(SERIAL, data, ALL_LEGACY) == set()


def test_unavailable_lighting_removes_only_legacy_chassis_ids() -> None:
    data = _data([], available=False)
    removable = legacy_entities_to_remove(SERIAL, data, ALL_LEGACY)
    assert removable == ALL_LEGACY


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
    assert legacy_entities_to_remove(SERIAL, data, existing) == set()


def test_present_light_is_kept_even_if_available_false() -> None:
    """这一轮还在报的灯，不管 available 怎么说都留着（防误删）。"""
    data = _data([{"id": "zone_kb_left"}], available=False)
    removable = legacy_entities_to_remove(SERIAL, data, ALL_LEGACY)
    assert f"{SERIAL}_zone_kb_left" not in removable
    assert f"{SERIAL}_effect_zone_kb_left" not in removable
    assert f"{SERIAL}_keyboard" in removable


def test_tempo_scope_on_device_is_covered() -> None:
    """节奏下拉的唯一键用 device（机身=chassis），旧残留也要能清到。"""
    data = _data([], available=False)
    removable = legacy_entities_to_remove(SERIAL, data, ALL_LEGACY)
    assert f"{SERIAL}_tempo_chassis" in removable
    assert f"{SERIAL}_tempo_ms_chassis" in removable


def test_other_entries_untouched() -> None:
    """别的机器的实体、或本机非灯区实体都不在候选集合里。"""
    existing = {f"OTHER_{light_id}" for light_id in LEGACY_CHASSIS_LIGHT_IDS}
    existing |= {f"{SERIAL}_temp_gpu", f"{SERIAL}_fan_1"}
    data = _data([], available=False)
    assert legacy_entities_to_remove(SERIAL, data, existing) == set()


def test_no_serial_removes_nothing() -> None:
    data = _data([], available=False)
    data["serial"] = None
    assert legacy_entities_to_remove(None, data, ALL_LEGACY) == set()
