"""诊断信息导出。

走 HA「下载诊断」拿到的就是这份内容：配置、能力表、一次状态快照。
访问令牌一律打码——诊断文件经常被直接贴进 issue。
"""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.core import HomeAssistant

from .const import CONF_TOKEN
from .coordinator import AlienwareConfigEntry

TO_REDACT = {CONF_TOKEN}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: AlienwareConfigEntry
) -> dict[str, Any]:
    """给 issue 用的配置 + 状态快照，令牌已打码。"""
    coordinator = entry.runtime_data
    return {
        "entry": {
            "data": async_redact_data(dict(entry.data), TO_REDACT),
            "options": dict(entry.options),
        },
        "capabilities": coordinator.capabilities,
        "last_update_success": coordinator.last_update_success,
        "state": coordinator.data or {},
    }