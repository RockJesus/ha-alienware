"""配置流程。

两条入口：zeroconf 自动发现（首选）和手动填写地址。
发现这条路的目的是「App 一开，HA 就弹出卡片」，用户只需要决定要不要填令牌；
手动那条留给 App 广播被交换机/防火墙挡掉的网络。
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry, ConfigFlow, OptionsFlow
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.core import callback
from homeassistant.data_entry_flow import FlowResult
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)
from homeassistant.helpers.service_info.zeroconf import ZeroconfServiceInfo

from .api import (
    AlienwareApi,
    AlienwareAuthError,
    AlienwareConnectionError,
    AlienwareError,
)
from .const import (
    API_VERSION,
    CONF_TOKEN,
    DEFAULT_PORT,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    MIN_SCAN_INTERVAL,
    TXT_API,
    TXT_AUTH,
    TXT_HOST,
    TXT_MODEL,
    TXT_NAME,
    TXT_SERIAL,
)

_LOGGER = logging.getLogger(__name__)

# 令牌是明文显示会被截图带走的凭据：一律用 password 输入框，打字时打码，
# 四个入口（手动、zeroconf 确认、重新验证、选项）共用同一个选择器。
TOKEN_SELECTOR = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))

STEP_USER_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_HOST): str,
        vol.Optional(CONF_PORT, default=DEFAULT_PORT): vol.All(
            vol.Coerce(int), vol.Range(min=1, max=65535)
        ),
        vol.Optional(CONF_TOKEN, default=""): TOKEN_SELECTOR,
    }
)


def _txt(properties: dict[str, Any], key: str) -> str:
    """读一条 TXT 记录。zeroconf 会把无值的键给成 None、把非 ASCII 给成 bytes。"""
    raw = properties.get(key)
    if raw is None:
        return ""
    if isinstance(raw, (bytes, bytearray)):
        raw = raw.decode("utf-8", "ignore")
    return str(raw).strip()


def _pick_host(info: ZeroconfServiceInfo) -> str | None:
    """优先用 IPv4 地址。

    HA 给的是地址列表，双栈网络里如果先用 IPv6，碰到 HA 容器只映射了 IPv4
    就会连不上，而用户完全看不出原因。IPv4 拿不到才退回 IPv6 / 主机名。
    """
    for ip in info.ip_addresses or []:
        if ip.version == 4:
            return str(ip)
    if info.ip_addresses:
        return str(info.ip_addresses[0])
    return info.host or None


def _host_label(info: ZeroconfServiceInfo, txt_host: str) -> str:
    """「哪台机器」的短名，用来把同名发现卡分开。

    两台机器都跑 AlienMAC 时，TXT 里的 name 只写了机型；iMac 上没有 Alienware
    机身、17 R4 起机那一刻模型也还没握上手，两边都是「Alienware」，
    HA 的「已发现」就变成两张一模一样的卡，用户根本不知道该点哪张。
    优先用 TXT 里新增的 host，老版 App 没有这条就退回 SRV 主机名，最后才是 IP。
    """
    if txt_host:
        return txt_host
    host = (info.host or "").strip()
    for suffix in (".local.", ".local"):
        if host.endswith(suffix):
            host = host[: -len(suffix)]
            break
    if host:
        return host
    for ip in info.ip_addresses or []:
        if ip.version == 4:
            return str(ip)
    if info.ip_addresses:
        return str(info.ip_addresses[0])
    return ""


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

    def __init__(self) -> None:
        """保存发现到的信息，供确认步骤使用。"""
        self._discovered: dict[str, Any] = {}
        # 名字不能叫 _reauth_entry_id：HA 2026.12 的 ConfigFlow 基类把它改成了
        # 只读 property（由 flow manager 自己写），子类再赋值会直接抛
        # AttributeError: property '_reauth_entry_id' has no setter。
        # 而它是在 __init__ 里抛的，所以每一次 zeroconf 发现都建不起 flow，
        # 表现就是「装好了却永远不弹发现卡片」，日志里只有一条
        # "Error doing job: Task exception was never retrieved"。
        self._reauth_target: str | None = None

    async def async_step_zeroconf(
        self, discovery_info: ZeroconfServiceInfo
    ) -> FlowResult:
        """AlienMAC 广播 _alienmac._tcp 时走到这里。

        TXT 里带了 serial 才能唯一识别一台机器；没有 serial 说明对面是旧版
        App，这时不设 unique_id，等确认步骤真正探到序列号再设，
        否则会先占用一个 host:port 型的假 ID，后续手动添加就会撞车。
        """
        host = _pick_host(discovery_info)
        if not host:
            return self.async_abort(reason="cannot_connect")

        port = discovery_info.port or DEFAULT_PORT
        props = discovery_info.properties or {}

        api_raw = _txt(props, TXT_API)
        if api_raw:
            try:
                api_ver = int(api_raw)
            except ValueError:
                api_ver = None
            if api_ver is not None and api_ver != API_VERSION:
                # 宁可拒绝也不要连上去之后字段对不上，症状会更难查
                return self.async_abort(reason="incompatible_api")

        name = _txt(props, TXT_NAME) or discovery_info.name.split(".")[0]
        model = _txt(props, TXT_MODEL)
        serial = _txt(props, TXT_SERIAL)
        needs_auth = _txt(props, TXT_AUTH).lower() in {"1", "true", "yes", "on"}

        # 「已发现」卡片上只写机型的话，同一网段两台 Alienware 长得一模一样；
        # 补一个机器名尾巴，两张卡才分得出来该点哪张。
        host_label = _host_label(discovery_info, _txt(props, TXT_HOST))
        display = name
        # 用「是否已经以 · 机器名 结尾」判断，而不是子串：17 R4 的机型名本身就
        # 含 Alienware，子串判断会把机器名当成已经写过，两台同型号又撞回一起。
        if host_label and f" · {host_label}".lower() not in name.lower():
            display = f"{name} · {host_label}"

        self._discovered = {
            "host": host,
            "port": port,
            "name": name,
            "display": display,
            "host_label": host_label,
            "model": model,
            "serial": serial,
            "needs_auth": needs_auth,
        }
        self.context["title_placeholders"] = {"name": display}

        if serial:
            # raise_on_progress=True：同一台机器有线和无线两个网卡会各广播一次
            # （Bonjour 是「每个接口一条记录」），HA 会收到两条 discovery。
            # 序列号相同，所以第二条直接丢掉，只留一张「已发现」卡片；
            # 关掉这个开关就会出现两张一模一样的卡，用户不知道该点哪个。
            await self.async_set_unique_id(serial, raise_on_progress=True)
            # 已配置过就不再打扰用户，只把地址/端口悄悄改到新值——
            # 换 DHCP 租约、换网段后靠这一步自愈，不用删了重建。
            self._abort_if_unique_id_configured(
                updates={CONF_HOST: host, CONF_PORT: port}
            )

        return await self.async_step_zeroconf_confirm()

    async def async_step_zeroconf_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """发现卡片点「配置」后的确认页：只问令牌。"""
        if not self._discovered:
            return self.async_abort(reason="cannot_connect")

        errors: dict[str, str] = {}
        info = self._discovered

        if user_input is not None:
            token = (user_input.get(CONF_TOKEN) or "").strip()
            result = await _probe(self.hass, info["host"], info["port"], token)
            if isinstance(result, str):
                errors["base"] = result
            else:
                serial = str(result.get("serial") or "")
                if serial and not info["serial"]:
                    await self.async_set_unique_id(serial)
                    self._abort_if_unique_id_configured(
                        updates={CONF_HOST: info["host"], CONF_PORT: info["port"]}
                    )

                title = (
                    str(result.get("name") or "")
                    or info["model"]
                    or info["name"]
                    or info["host"]
                )
                # 已经加进来的那台如果也叫这个名，「设备与服务」列表里同样会撞车，
                # 这时带上机器名区分；机器名对不上才退回地址。
                title = self._unique_title(
                    title,
                    info.get("host_label") or "",
                    info["host"],
                    info["port"],
                )
                return self.async_create_entry(
                    title=title,
                    data={
                        CONF_HOST: info["host"],
                        CONF_PORT: info["port"],
                        CONF_TOKEN: token,
                    },
                )

        schema = vol.Schema(
            {vol.Optional(CONF_TOKEN, default=""): TOKEN_SELECTOR},
        )
        return self.async_show_form(
            step_id="zeroconf_confirm",
            data_schema=schema,
            errors=errors,
            description_placeholders={
                # 确认页标题也用带机器名的显示名，两张卡点进来之后仍然分得清
                "name": info.get("display") or info["name"],
                "host": info["host"],
                "port": str(info["port"]),
            },
        )

    def _unique_title(
        self,
        title: str,
        host_label: str,
        host: str = "",
        port: int = DEFAULT_PORT,
    ) -> str:
        """给配置条目起一个不重名的标题。

        App 早期版本上报的 name 只有机型，两台机器会得到同一个标题；
        重名时依次追加机器名、地址，保证列表里能分开。
        """
        taken = {
            entry.title
            for entry in self.hass.config_entries.async_entries(DOMAIN)
            if entry.entry_id != self.context.get("entry_id")
        }
        if title not in taken:
            return title
        if host_label and f" · {host_label}".lower() not in title.lower():
            candidate = f"{title} · {host_label}"
            if candidate not in taken:
                return candidate
        candidate = f"{title}（{host}:{port}）"
        return candidate if candidate not in taken else title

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
                # 手动添加也可能撞上已经加过的那台，同样按机器名/地址分开
                title = self._unique_title(str(title), "", host, port)
                return self.async_create_entry(
                    title=title,
                    data={CONF_HOST: host, CONF_PORT: port, CONF_TOKEN: token},
                )

        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(
                STEP_USER_SCHEMA, user_input or {}
            ),
            errors=errors,
        )

    # ---- 重新验证（令牌被换掉时） ----

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> FlowResult:
        """coordinator 撞上 401 时 HA 会把用户送到这里。

        这里只做一件事：让用户填新令牌并验证通过。地址和端口不动——
        要改地址请走「配置 → 选项」，那是另一种意图。
        """
        self._reauth_target = self.context.get("entry_id")
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        entry = self._entry()
        if entry is None:
            return self.async_abort(reason="cannot_connect")

        errors: dict[str, str] = {}
        host = entry.data[CONF_HOST]
        port = entry.data.get(CONF_PORT, DEFAULT_PORT)

        if user_input is not None:
            token = (user_input.get(CONF_TOKEN) or "").strip()
            result = await _probe(self.hass, host, port, token)
            if isinstance(result, str):
                errors["base"] = result
            else:
                # 只改令牌，条目 id / 实体都保留；保存后自动重载
                return self.async_update_reload_and_abort(
                    entry, data_updates={CONF_TOKEN: token}
                )

        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema(
                {vol.Optional(CONF_TOKEN, default=""): TOKEN_SELECTOR}
            ),
            errors=errors,
            description_placeholders={
                "host": host,
                "port": str(port),
                "name": entry.title,
            },
        )

    def _entry(self) -> ConfigEntry | None:
        entry_id = self._reauth_target or self.context.get("entry_id")
        if not entry_id:
            return None
        return self.hass.config_entries.async_get_entry(entry_id)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return AlienwareOptionsFlow()


class AlienwareOptionsFlow(OptionsFlow):
    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """改地址 / 端口 / 令牌 / 轮询间隔，四样都在这里，不用删条目重建。"""
        errors: dict[str, str] = {}

        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            port = user_input[CONF_PORT]
            token = (user_input.get(CONF_TOKEN) or "").strip()
            old = self.config_entry.data

            # 连接三要素一个都没动就别探活了：AlienMAC 关着机（睡前改间隔）时
            # 也能保存成功，这比为了省一次请求把用户卡在「连不上」里强。
            changed = (
                host != old.get(CONF_HOST)
                or port != old.get(CONF_PORT, DEFAULT_PORT)
                or token != old.get(CONF_TOKEN, "")
            )
            if changed:
                result = await _probe(self.hass, host, port, token)
                if isinstance(result, str):
                    errors["base"] = result

            if not errors:
                self.hass.config_entries.async_update_entry(
                    self.config_entry,
                    data={
                        **old,
                        CONF_HOST: host,
                        CONF_PORT: port,
                        CONF_TOKEN: token,
                    },
                )
                return self.async_create_entry(
                    data={"scan_interval": user_input["scan_interval"]}
                )

        schema = vol.Schema(
            {
                vol.Optional(
                    CONF_HOST, default=self.config_entry.data.get(CONF_HOST, "")
                ): str,
                vol.Optional(
                    CONF_PORT,
                    default=self.config_entry.data.get(CONF_PORT, DEFAULT_PORT),
                ): vol.All(vol.Coerce(int), vol.Range(min=1, max=65535)),
                vol.Optional(
                    CONF_TOKEN, default=self.config_entry.data.get(CONF_TOKEN, "")
                ): TOKEN_SELECTOR,
                vol.Optional(
                    "scan_interval",
                    default=self.config_entry.options.get(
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
