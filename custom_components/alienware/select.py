"""灯的下拉选择实体：效果 + 节奏。

light 实体本身带 LightEntityFeature.EFFECT，但 HA 的灯卡片不一定把效果列表摊
出来，自动化里也没有「选效果」这种动作（只有 light.turn_on 的 effect 参数，
写自动化时要背 effect 字符串）。所以每盏灯单独配两个 select：

- 「效果」：渐变 / 脉冲 / 呼吸 …，只要 App 报了 effects 就建
- 「节奏」：慢 / 中 / 快，按「设备」去重，一台设备只有一个

为什么要按设备去重：机身 AlienFX 的节奏是一个全局寄存器，改任意一区等于改全场。
如果每个灯区都挂一个节奏下拉，十三个下拉会互相打脸——动了 A 区，B 区也跟着变，
看起来像 bug。所以机身只留一个「机身 节奏」，外设各留各的。

这样仪表盘上直接挑，自动化里 select.select_option 就行，不用记字符串。
宏键只吃亮度、电源键是开关，App 不给它们报这两个字段，自然不会建。
"""

from __future__ import annotations

import logging
from typing import Any, ClassVar

from homeassistant.components.select import SelectEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .api import AlienwareError
from .const import DOMAIN
from .coordinator import AlienwareCoordinator

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator: AlienwareCoordinator = hass.data[DOMAIN][entry.entry_id]
    known: dict[str, set[str]] = {"effect": set(), "tempo": set()}

    @callback
    def _add_missing() -> None:
        new_entities = []
        for item in (coordinator.data or {}).get("lights", []):
            for cls in (AlienwareEffectSelect, AlienwareTempoSelect):
                scope = cls.scope_of(item)
                if not scope or scope in known[cls.kind]:
                    continue
                # 没有对应数组就不建（老版 App 不报这些字段，宏键/电源键也不报）
                if not item.get(cls.options_key):
                    continue
                known[cls.kind].add(scope)
                new_entities.append(cls(coordinator, scope))
        if new_entities:
            async_add_entities(new_entities)

    _add_missing()
    entry.async_on_unload(coordinator.async_add_listener(_add_missing))


class _LightOptionSelect(CoordinatorEntity[AlienwareCoordinator], SelectEntity):
    """灯的一个「选项型」参数（效果 / 节奏）的通用下拉。

    继承 CoordinatorEntity 的原因同 light：灯那边改了参数，这里要跟着回显。
    """

    kind: ClassVar[str]
    options_key: ClassVar[str]      # App 报的可选值数组，如 "effects"
    current_key: ClassVar[str]      # App 报的当前值，如 "effect" / "tempo_title"
    payload_key: ClassVar[str]      # 回写给 App 的键名
    suffix: ClassVar[str]           # 实体名后缀，如「效果」
    # None=每盏灯一个实体；"device"=同一设备只建一个（节奏这种全局参数用）
    scope_key: ClassVar[str | None] = None
    _attr_has_entity_name = True

    def __init__(self, coordinator: AlienwareCoordinator, scope: str) -> None:
        super().__init__(coordinator)
        self._scope = scope
        serial = (coordinator.data or {}).get("serial") or coordinator.entry.entry_id
        self._attr_unique_id = f"{serial}_{self.kind}_{scope}"

    @classmethod
    def scope_of(cls, item: dict[str, Any]) -> str | None:
        """这条灯属于哪个作用域。没有 id 的条目直接跳过。"""
        light_id = item.get("id")
        if not light_id:
            return None
        if cls.scope_key is None:
            return str(light_id)
        value = item.get(cls.scope_key)
        return str(value) if value else str(light_id)

    @property
    def _members(self) -> list[dict[str, Any]]:
        return [
            item
            for item in (self.coordinator.data or {}).get("lights", [])
            if self.scope_of(item) == self._scope
        ]

    @property
    def _item(self) -> dict[str, Any]:
        members = self._members
        return members[0] if members else {}

    @property
    def _payload_light_id(self) -> str:
        """指令发给谁。分组作用域下优先挑聚合灯（整机灯），没有再退第一个成员。"""
        members = self._members
        for item in members:
            if item.get("kind") == "group":
                return str(item.get("id"))
        return str(members[0].get("id")) if members else self._scope

    @property
    def name(self) -> str:
        # 灯实体叫「灯」，这里叫「灯 效果」；外设的灯名带了设备短名前缀时剥掉，
        # 否则会变成「AW558 AW558 灯 效果」
        item = self._item
        if self.scope_key == "device" and len(self._members) > 1:
            # 机身十几个灯区共用一个节奏，名字里带区名没意义，就叫「机身 节奏」
            base = "机身"
        else:
            raw = str(item.get("name") or self._scope)
            label = item.get("label")
            if label and raw.startswith(str(label)):
                raw = raw[len(str(label)):].strip() or raw
            base = raw
        return f"{base} {self.suffix}"

    @property
    def device_info(self):
        return self.coordinator.device_info_for(self._item)

    @property
    def available(self) -> bool:
        return self.coordinator.last_update_success and bool(self._item)

    @property
    def options(self) -> list[str]:
        return list(self._item.get(self.options_key) or [])

    @property
    def current_option(self) -> str | None:
        value = self._item.get(self.current_key)
        # App 报了个不在列表里的值（旧版 App / 官方动画名）时返回 None，
        # 让 HA 显示「未知」而不是硬塞一个下拉里没有的选项
        return value if value in self.options else None

    def patch_for(self, option: str) -> dict[str, Any]:
        """乐观更新要写的字段。默认只有当前值，节奏会额外带毫秒。

        为什么不在基类里统一带：效果没有配套数值，硬塞会让本地数据多出一堆
        空键，下次轮询校准又要清掉。
        """
        return {self.current_key: option}

    async def async_select_option(self, option: str) -> None:
        try:
            await self.coordinator.api.async_set_light(
                self._payload_light_id, {self.payload_key: option}
            )
        except AlienwareError as err:
            raise HomeAssistantError(f"设置{self.suffix}失败：{err}") from err
        # 不等回读：App 要跟硬件握手，先把目标值写进本地数据，界面立刻跟手
        # 分组参数（机身节奏）改的是全场，本地数据也要跟着全场改，否则同设备的
        # 其它灯区回读时还是旧档位，下一次轮询前界面会闪一下
        patch = self.patch_for(option)
        for member in self._members or [{}]:
            light_id = member.get("id")
            if light_id:
                self.coordinator.async_apply_light_patch(str(light_id), patch)


class AlienwareEffectSelect(_LightOptionSelect):
    """效果：渐变 / 脉冲 / 常亮 / 呼吸 …"""

    kind = "effect"
    options_key = "effects"
    current_key = "effect"
    payload_key = "effect"
    suffix = "效果"
    _attr_icon = "mdi:animation-play"


class AlienwareTempoSelect(_LightOptionSelect):
    """节奏快慢：慢 / 中 / 快。

    AW558 是官方 BacklitTempo 三档；机身灯区在 App 里是毫秒值，上报时折成档位。
    """

    kind = "tempo"
    options_key = "tempos"
    current_key = "tempo_title"
    payload_key = "tempo"
    suffix = "节奏"
    scope_key = "device"
    _attr_icon = "mdi:speedometer"

    # 档位对应的毫秒值，只用于乐观更新时的临时显示；真值由 2.5 秒后的
    # 校准读回来覆盖（机身的毫秒是连续可调的，4000/2500/1200 只是三个代表值）
    _TEMPO_MS = {"慢": 4000, "中": 2500, "快": 1200}

    def patch_for(self, option: str) -> dict[str, Any]:
        return {self.current_key: option, "tempo_ms": self._TEMPO_MS.get(option)}

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """把毫秒值摊出来，自动化里要的是数不是中文档位。"""
        item = self._item
        attrs: dict[str, Any] = {
            "tempo_ms": item.get("tempo_ms"),
            "applies_to": f"{len(self._members)} 个灯区（改一个等于改全部）"
            if len(self._members) > 1
            else str(item.get("name") or ""),
        }
        return attrs
