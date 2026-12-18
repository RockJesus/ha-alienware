<p align="center">
  <img src="docs/images/logo.png" alt="Alienware" width="140">
</p>

<h1 align="center">Alienware for Home Assistant</h1>

<p align="center">
  Alienware 笔记本的灯效、温度、风扇与外设，接进 Home Assistant。
</p>

<p align="center">
  <a href="https://github.com/RockJesus/ha-alienware/releases"><img src="https://img.shields.io/github/v/release/RockJesus/ha-alienware?style=flat-square" alt="release"></a>
  <img src="https://img.shields.io/badge/HACS-Default-41BDF5?style=flat-square" alt="HACS">
  <img src="https://img.shields.io/badge/HA-2024.6%2B-18BCF2?style=flat-square" alt="Home Assistant">
  <img src="https://img.shields.io/badge/license-MIT-3DA639?style=flat-square" alt="MIT">
</p>

<p align="center">
  <a href="https://my.home-assistant.io/redirect/hacs_repository/?owner=RockJesus&repository=ha-alienware&category=integration">
    <img src="https://my.home-assistant.io/badges/hacs_repository.svg" alt="在 HACS 中打开">
  </a>
</p>

![AlienMAC 主界面：13 个灯区实时同步](docs/images/alienmac-lighting.jpg)

数据由 [AlienMAC](https://github.com/RockJesus/AlienMAC)（macOS 端的 Alienware 灯控 App）通过局域网 HTTP 接口提供，集成只做翻译，不碰硬件。无需 MQTT、无需云端，`iot_class` 为 `local_polling`。

---

## 前置条件

- **AlienMAC 2.28.0+**：设置里打开「接入 Home Assistant → 本地接口」（默认端口 `8899`）
- HA 与 AlienMAC 同一网段；mDNS（5353/udp）能通就自动发现，不能通也能手填 IP

## 安装

已在 HACS 默认源里，**不需要添加自定义存储库**：

1. HACS → 集成 → 搜索 **Alienware** → 安装
2. 重启 Home Assistant

手动装则把 `custom_components/alienware` 整个目录放进 HA 配置目录的 `custom_components/`，重启。

## 添加

AlienMAC 运行时会在局域网广播 `_alienmac._tcp`，装好集成后 **设置 → 设备与服务** 会直接弹出发现卡片，点开只需决定要不要填令牌（App 里生成过就填，留空表示不校验）。

手动添加：设置 → 设备与服务 → 添加集成 → **Alienware**，填地址与端口。多台 Alienware 各加一条即可，实体按序列号区分；IP 变了会自动跟到新地址，不用删条目重建。

## 能做什么

| 能力 | 实体 |
|---|---|
| 灯区 | 13 个灯区各一个 `light`：顶盖头像、屏幕 Logo、电源按钮、宏键、键盘四段、触摸板、左右灯带、屏下两条灯条 |
| 灯效 | 每个 RGB 灯区一个「效果」下拉（常亮 / 呼吸 / 光谱…），外加「节奏」下拉与节奏毫秒 `number` |
| 聚合灯 | `keyboard`、`chassis` 两盏整片灯，方便一次改一整片或保持旧自动化 |
| 温度 | CPU / GPU / 机身 / 内存，读不到的温区改建一条「不可用原因」诊断实体 |
| 风扇 | 每台风扇转速，带 `max_rpm` 与负载百分比属性 |
| 外设 | AW558 等外设的灯、DPI 档位、回报率，以及连接状态 `binary_sensor` |
| 设备卡 | 宿主电脑 → Alienware 机身 / 各外设三层，实体各归其位 |

<p align="center">
  <img src="docs/images/alienmac-thermal.jpg" alt="温度与传感器" width="640">
</p>

亮度是硬件全局寄存器：调任一灯区亮度，所有灯一起变。颜色与灯效按灯区独立下发，改键盘左不会动顶盖。

GPU 温度在 SMC 无 `TG*` 键的机型上改从显卡驱动读（`IOAccelerator` 的 `Temperature(C)`），实体属性 `source` 标明数据来源。

<p align="center">
  <img src="docs/images/alienmac-peripheral.jpg" alt="外设控制台" width="640">
</p>

## 用法要点

- **点灯**：`light.turn_on` 可带 `rgb_color` / `brightness` / `effect`，效果按灯区独立记忆
- **选效果**：仪表盘上直接用「效果」下拉，自动化里 `select.select_option`
- **关灯**：亮度设为 0 等同关灯；从关到开没给亮度按 100%
- **效果集合**：由 AlienMAC 按设备真实能力上报，键盘、机身灯带、鼠标各不相同

## 配置

「配置 → 选项」里可改主机、端口、令牌与轮询间隔（默认 10 秒，最小 5 秒）。只改间隔时不会去测连通，AlienMAC 关着机也能保存。

换了令牌，HA 会在设备与服务页面标出「重新验证」，点进去填新的即可——实体 ID 与自动化都不受影响。

## 排查

| 现象 | 原因 |
|---|---|
| 添加时报「连不上」 | AlienMAC 未运行 / 本地接口没开 / 端口被防火墙拦 / IP 变了 |
| 添加时报「令牌不对」 | App 里生成过令牌，这里没填或填错 |
| 实体一直「未知」 | 该项硬件读不到（如 Intel 机型的 GPU 温度） |
| 实体变灰 | AlienMAC 退出或机器休眠，属预期 |
| 出现「重新验证」 | 令牌换过了，点进去重新填 |

## 诊断

设置 → 设备与服务 → Alienware → **下载诊断**。导出包含配置、App 上报的能力表与状态快照，令牌自动打码，可直接贴进 issue。

## 移除

设置 → 设备与服务 → Alienware → 删除条目；HACS 装的再从 HACS 卸载并重启。已引用这些实体的自动化只会报「实体不存在」，不会被连带删除。

## 相关

- [AlienMAC](https://github.com/RockJesus/AlienMAC) — macOS 端 App
- [docs/api.md](docs/api.md) — 集成与 App 的 HTTP 契约
- [Issues](https://github.com/RockJesus/ha-alienware/issues)

## 许可

MIT
