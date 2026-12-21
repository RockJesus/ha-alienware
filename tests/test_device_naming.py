"""外设设备命名的判定契约。

曾经外设灯条目只带 ``name="灯"``，设备就被命名成「灯」，HA 设备列表里和机身灯
混在一起分不清。命名逻辑不依赖 Home Assistant，这里能直跑。
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

_PATH = Path(__file__).parents[1] / "custom_components" / "alienware" / "naming.py"
_spec = importlib.util.spec_from_file_location("alienware_naming", _PATH)
assert _spec and _spec.loader
naming = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(naming)

peripheral_name = naming.peripheral_name
peripheral_model = naming.peripheral_model

PERIPH_KEY = "periph:04ca_00a5"
PERIPHERALS = [
    {
        "id": "04CA:00A5",
        "name": "Alienware Advanced Gaming Mouse AW558",
        "label": "AW558",
        "device": PERIPH_KEY,
        "category": "鼠标",
        "connected": True,
    }
]


def test_generic_light_name_is_replaced_by_model():
    """条目只报「灯」时，设备名用外设列表里的型号短名。"""
    item = {"id": "periph_aw558", "name": "灯", "device": PERIPH_KEY, "kind": "group"}
    assert peripheral_name(item, PERIPHERALS) == "AW558"
    assert peripheral_model(item, PERIPHERALS) == "Alienware Advanced Gaming Mouse AW558"


def test_item_label_wins_when_peripheral_missing():
    """外设列表没这条（老 App）时，退回条目自己的 label。"""
    item = {"name": "呼吸灯", "label": "AW558", "device": "periph:ffff_ffff"}
    assert peripheral_name(item, PERIPHERALS) == "AW558"


def test_full_name_used_when_no_short_label():
    """外设只有全名时也不能显示「灯」。"""
    peripherals = [{"device": PERIPH_KEY, "name": "Alienware Mechanical Keyboard"}]
    item = {"name": "灯", "device": PERIPH_KEY}
    assert peripheral_name(item, peripherals) == "Alienware Mechanical Keyboard"


def test_no_data_falls_back_to_device_key_not_generic_name():
    """全都没有型号时，用 device 键兜底，绝不把「灯」当设备名。"""
    item = {"name": "灯", "device": "periph:1234_5678"}
    assert peripheral_name(item, []) == "periph:1234_5678"
    assert peripheral_name({"name": "灯"}, []) == "外设"
