"""配置流程。

只问三样东西：地址、端口、可选令牌。端口给了默认值，用户直接回车就行，
所以同一个网段里多台机器只要改地址就能一台一条配置。
"""

from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlow, OptionsFlow
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.core import callback
from homeassistant.data_entry_flow import FlowResult
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import (
    AlienwareApi,
    AlienwareAuthError,
    AlienwareConnectionError,
    AlienwareError,
)
from .const import (
    CONF_TOKEN,
    DEFAULT_PORT,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    MIN_SCAN_INTERVAL,
)

_LOGGER = logging.getLogger(__name__)

STEP_USER_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_HOST): str,
        vol.Optional(CONF_PORT, default=DEFAULT_PORT): vol.All(
            vol.Coerce(int), vol.Range(min=1, max=65535)
        ),
        vol.Optional(CONF_TOKEN, default=""): str,
    }
)


async def _probe(hass, host: str, port: int, token: str) -> dict[str, Any] | str:
    """探一次；成功返回状态字典，失败返回错误键给 UI 显示。"""
    api = AlienwareApi(
        async_get_clientsession(hass), host=host, port=port, token=token
    )
    try:
        return await api.async_get_state()
    except AlienwareAuthError:
        return "invalid_auth"
    except AlienwareConnectionError:
        return "cannot_connect"
    except AlienwareError:
        return "invalid_response"
    except Exception:  # noqa: BLE001
        _LOGGER.exception("探测 AlienMAC 时出现未预期错误")
        return "unknown"


class AlienwareConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        errors: dict[str, str] = {}

        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            port = user_input[CONF_PORT]
            token = (user_input.get(CONF_TOKEN) or "").strip()

            result = await _probe(self.hass, host, port, token)
            if isinstance(result, str):
                errors["base"] = result
            else:
                serial = str(result.get("serial") or f"{host}:{port}")
                await self.async_set_unique_id(serial)
                self._abort_if_unique_id_configured()

                title = result.get("name") or result.get("model") or host
                return self.async_create_entry(
                    title=str(title),
                    data={CONF_HOST: host, CONF_PORT: port, CONF_TOKEN: token},
                )

        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(
                STEP_USER_SCHEMA, user_input or {}
            ),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return AlienwareOptionsFlow(config_entry)


class AlienwareOptionsFlow(OptionsFlow):
    def __init__(self, config_entry: ConfigEntry) -> None:
        self._entry = config_entry

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        errors: dict[str, str] = {}

        if user_input is not None:
            token = (user_input.get(CONF_TOKEN) or "").strip()
            result = await _probe(
                self.hass,
                self._entry.data[CONF_HOST],
                self._entry.data.get(CONF_PORT, DEFAULT_PORT),
                token,
            )
            if isinstance(result, str):
                errors["base"] = result
            else:
                self.hass.config_entries.async_update_entry(
                    self._entry, data={**self._entry.data, CONF_TOKEN: token}
                )
                return self.async_create_entry(
                    data={"scan_interval": user_input["scan_interval"]}
                )

        schema = vol.Schema(
            {
                vol.Optional(
                    CONF_TOKEN, default=self._entry.data.get(CONF_TOKEN, "")
                ): str,
                vol.Optional(
                    "scan_interval",
                    default=self._entry.options.get(
                        "scan_interval", DEFAULT_SCAN_INTERVAL
                    ),
                ): vol.All(
                    vol.Coerce(int),
                    vol.Range(min=MIN_SCAN_INTERVAL, max=3600),
                ),
            }
        )
        return self.async_show_form(
            step_id="init", data_schema=schema, errors=errors
        )
