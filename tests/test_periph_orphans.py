"""外设孤儿判定的契约测试。

钉死的是：只有 ``{serial}_periph:xxxx`` 这种外设设备才参与清理，宿主和机身设备
永远不能被误删；正在上报的外设键不算孤儿。
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

_PATH = (
    Path(__file__).parents[1]
    / "custom_components"
    / "alienware"
    / "periph_orphans.py"
)
_spec = importlib.util.spec_from_file_location("alienware_periph_orphans", _PATH)
assert _spec and _spec.loader
mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mod)

active_periph_keys = mod.active_periph_keys
orphan_periph_keys = mod.orphan_periph_keys

SERIAL = "SN1234"
ACTIVE = {"periph:04ca_00a5"}


def test_active_keys_only_take_periph_entries():
    peripherals = [
        {"device": "periph:04ca_00a5", "label": "AW558"},
        {"device": "chassis"},
        {"device": ""},
    ]
    assert active_periph_keys(peripherals) == ACTIVE


def test_active_peripheral_is_not_orphan():
    identifiers = [("alienware", f"{SERIAL}_periph:04ca_00a5")]
    assert orphan_periph_keys(ACTIVE, identifiers, SERIAL) == set()


def test_gone_peripheral_is_orphan():
    identifiers = [("alienware", f"{SERIAL}_periph:1234_5678")]
    assert orphan_periph_keys(ACTIVE, identifiers, SERIAL) == {"periph:1234_5678"}


def test_host_and_chassis_are_never_orphans():
    identifiers = [
        ("alienware", SERIAL),
        ("alienware", f"{SERIAL}_chassis"),
    ]
    assert orphan_periph_keys(ACTIVE, identifiers, SERIAL) == set()


def test_other_serial_is_not_orphan():
    identifiers = [("alienware", "OTHER_periph:1234_5678")]
    assert orphan_periph_keys(ACTIVE, identifiers, SERIAL) == set()


def test_malformed_identifiers_are_ignored():
    identifiers = [None, ("alienware",), ("alienware", "x", "y"), [SERIAL]]
    assert orphan_periph_keys(ACTIVE, identifiers, SERIAL) == set()
