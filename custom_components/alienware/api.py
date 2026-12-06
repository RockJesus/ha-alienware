"""AlienMAC 本地 HTTP API 客户端。

只依赖 aiohttp，不引入任何第三方库，这样不需要在 manifest 里挂 requirements。
所有请求都带超时：macOS 侧如果卡在 SMC 读取上，不能让 HA 的 coordinator 一起挂住。
"""

from __future__ import annotations

import asyncio
from typing import Any

import aiohttp

from .const import API_BASE


class AlienwareError(Exception):
    """基类。"""


class AlienwareConnectionError(AlienwareError):
    """连不上：端口没开、被防火墙拦、机器没开机。"""


class AlienwareAuthError(AlienwareError):
    """令牌不对。"""


class AlienwareProtocolError(AlienwareError):
    """能连上但返回的不是我们认识的 JSON。"""


class AlienwareApi:
    def __init__(
        self,
        session: aiohttp.ClientSession,
        host: str,
        port: int,
        token: str | None = None,
    ) -> None:
        self._session = session
        self._base = f"http://{host}:{port}{API_BASE}"
        self._token = token or None
        self._timeout = aiohttp.ClientTimeout(total=8, connect=4)

    @property
    def _headers(self) -> dict[str, str]:
        headers = {"Accept": "application/json"}
        if self._token:
            headers["Authorization"] = f"Bearer {self._token}"
        return headers

    async def async_get_info(self) -> dict[str, Any]:
        """拉 /info。轻量，只在启动时调一次拿 capabilities；拉不到就当老版 App，
        能力全未知，而不是把整条流程拦在门外。"""
        url = f"{self._base}/info"
        try:
            async with self._session.get(
                url, headers=self._headers, timeout=self._timeout
            ) as resp:
                if resp.status != 200:
                    return {}
                data = await resp.json(content_type=None)
        except (asyncio.TimeoutError, aiohttp.ClientError):
            return {}
        return data if isinstance(data, dict) else {}

    async def async_get_state(self) -> dict[str, Any]:
        """拉一次完整状态：灯、温度、风扇、外设。"""
        url = f"{self._base}/state"
        try:
            async with self._session.get(
                url, headers=self._headers, timeout=self._timeout
            ) as resp:
                if resp.status in (401, 403):
                    raise AlienwareAuthError("令牌被拒绝")
                if resp.status != 200:
                    raise AlienwareProtocolError(f"HTTP {resp.status}")
                data = await resp.json(content_type=None)
        except asyncio.TimeoutError as err:
            raise AlienwareConnectionError("请求超时") from err
        except aiohttp.ClientError as err:
            raise AlienwareConnectionError(str(err)) from err

        if not isinstance(data, dict) or "lights" not in data:
            raise AlienwareProtocolError("返回内容缺少 lights 字段")
        return data

    async def async_set_light(
        self, light_id: str, payload: dict[str, Any]
    ) -> None:
        """下发灯控制。只发变化的字段，App 端按字段合并。"""
        url = f"{self._base}/lights/{light_id}"
        try:
            async with self._session.post(
                url, headers=self._headers, json=payload, timeout=self._timeout
            ) as resp:
                if resp.status in (401, 403):
                    raise AlienwareAuthError("令牌被拒绝")
                if resp.status >= 400:
                    body = await resp.text()
                    raise AlienwareProtocolError(f"HTTP {resp.status}: {body[:120]}")
        except asyncio.TimeoutError as err:
            raise AlienwareConnectionError("下发超时") from err
        except aiohttp.ClientError as err:
            raise AlienwareConnectionError(str(err)) from err
