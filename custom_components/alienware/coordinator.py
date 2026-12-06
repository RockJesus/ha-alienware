"""轮询协调器。

选轮询而不是让 App 推送，是因为 HA 侧推送需要长期令牌 + 自己维护实体注册，
收益抵不上复杂度。10 秒一次的本地请求，代价可以忽略。
"""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import AlienwareApi, AlienwareAuthError, AlienwareConnectionError
from .const import DEFAULT_SCAN_INTERVAL, DOMAIN, MANUFACTURER

_LOGGER = logging.getLogger(__name__)


class AlienwareCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    def __init__(
        self, hass: HomeAssistant, entry: ConfigEntry, api: AlienwareApi
    ) -> None:
        interval = entry.options.get("scan_interval", DEFAULT_SCAN_INTERVAL)
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=timedelta(seconds=int(interval)),
        )
        self.entry = entry
        self.api = api

    async def _async_update_data(self) -> dict[str, Any]:
        try:
            return await self.api.async_get_state()
        except AlienwareAuthError as err:
            # 令牌被换掉（App 里重新生成）时直接把用户带到「重新验证」，
            # 填一次新令牌就恢复。不这样做的话，用户只能删条目重建，
            # 而重建会把 entity_id 和已经写好的自动化全弄丢。
            self.entry.async_start_reauth(self.hass)
            raise UpdateFailed(f"令牌被拒绝：{err}") from err
        except AlienwareConnectionError as err:
            raise UpdateFailed(f"连不上 AlienMAC：{err}") from err
        except Exception as err:  # noqa: BLE001 - 兜底，避免 coordinator 直接炸
            raise UpdateFailed(f"读取失败：{err}") from err

    @property
    def device_info(self) -> DeviceInfo:
        data = self.data or {}
        serial = data.get("serial") or self.entry.entry_id
        return DeviceInfo(
            identifiers={(DOMAIN, str(serial))},
            name=data.get("name") or "Alienware",
            manufacturer=MANUFACTURER,
            model=data.get("model") or "Alienware",
            sw_version=data.get("app_version"),
            serial_number=data.get("serial"),
        )
