# AlienMAC 本地接口契约 v1

集成只依赖这份契约。两边任何一侧改动字段，都要同步把 `API_VERSION` 加一。

## 传输

- 协议：HTTP，明文，仅限内网
- 默认端口：`8899`（被占用时 AlienMAC 依次退到 `8900` / `8901` / `8890`，发现流程从 SRV 记录读实际端口）
- 认证：`Authorization: Bearer <token>`，AlienMAC 未设置令牌时不校验
- 编码：JSON，`Content-Type: application/json; charset=utf-8`
- 超时约定：集成侧 8 秒；AlienMAC 侧任何请求都应在 5 秒内返回

## GET /api/v1/state

一次拿全量状态。集成按 10 秒默认间隔轮询。

```json
{
  "name": "Alienware 17 R4",
  "model": "Alienware 17 R4",
  "serial": "ABC1234",
  "app": "AlienMAC",
  "app_version": "2.27.0",
  "api_version": 1,
  "host": {
    "name": "iMac",
    "model": "iMac20,1",
    "vendor": "Apple",
    "os": "macOS 15.3"
  },
  "lighting": {
    "available": false,
    "model": "Alienware 17 R4",
    "firmware": "",
    "zones": 0,
    "protocol": ""
  },
  "lights": [
    {
      "id": "zone_kb_left",
      "name": "键盘左",
      "zone": 8,
      "kind": "rgb",
      "on": true,
      "brightness": 80,
      "rgb": [0, 240, 255],
      "effect": "常亮",
      "effects": ["常亮", "呼吸", "脉冲", "光谱", "光波", "扫描", "渐变"],
      "tempo": 2500,
      "tempo_title": "中",
      "tempos": ["慢", "中", "快"],
      "device": "chassis"
    },
    {
      "id": "zone_macro_keys",
      "name": "宏键（仅亮度）",
      "zone": 16384,
      "kind": "brightness",
      "on": true,
      "brightness": 80,
      "rgb": [0, 240, 255],
      "device": "chassis"
    },
    {
      "id": "keyboard",
      "name": "键盘灯",
      "kind": "group",
      "on": true,
      "brightness": 80,
      "rgb": [0, 240, 255],
      "effect": "常亮",
      "effects": ["常亮", "呼吸", "脉冲", "光谱", "光波", "扫描", "渐变"],
      "device": "chassis"
    },
    {
      "id": "periph_aw558",
      "name": "AW558 鼠标",
      "kind": "group",
      "on": true,
      "brightness": 60,
      "rgb": [0, 240, 255],
      "effect": "呼吸 Breathing",
      "effects": ["Morph", "Pulse", "Color", "Breathing", "Spectrum"],
      "tempo": 1,
      "tempo_title": "中",
      "tempos": ["慢", "中", "快"],
      "device": "periph:04ca_00a5"
    }
  ],
  "climate": {
    "cpu": 62.1,
    "enclosure": 39.5
  },
  "climate_source": {
    "cpu": "TC0C"
  },
  "climate_missing": {
    "gpu": "SMC 里没有 TG* 系列键，IOAccelerator 也没暴露温度（核显机型常见）",
    "memory": "SMC 未暴露内存邻近温度键（多数 iMac 都这样）"
  },
  "fans": [
    { "index": 1, "rpm": 2410, "max_rpm": 5000 },
    { "index": 2, "rpm": 2380, "max_rpm": 5000 }
  ],
  "peripherals": [
    {
      "id": "aw558",
      "name": "AW558 鼠标",
      "connected": true,
      "category": "鼠标",
      "vid_pid": "04CA:00A5",
      "label": "AW558",
      "device": "periph:04ca_00a5",
      "dpi_stages": [800, 1600, 3200],
      "report_rate_ms": 1
    }
  ]
}
```

字段说明：

- `host` 描述跑 AlienMAC 的这台 Mac。集成据此建**宿主设备**（`identifiers = (domain, serial)`），
  温度、风扇转速这些实体都挂在它下面。`host` 缺失时（老版 App）集成退回 v1.2 的单设备行为
- `lighting.available` 表示 AlienMAC 是否真的接管了 Alienware 机身灯控。为 `false` 时
  `lights` 里**不出现** 13 个灯区和两个聚合灯——那些灯只活在 App 的 3D 模型里，推上去
  HA 里就是一排点了没反应的实体。为 `true` 时集成另建一台「机身」设备，`via_device` 指向宿主
- `lights[].device` / `peripherals[].device` 决定实体挂哪台设备：缺省 = 宿主，`chassis` = 机身，
  `periph:<vid>_<pid>` = 对应外设。外设设备同样 `via_device` 指向宿主
- `peripherals[].label` 是设备卡片的短名（`AW558 鼠标` → `AW558`），缺省时用 `name`
- `lighting.zones` 是当前真正能下发的灯区数，没接管时为 `0`——集成据此判断「没插本体」还是「插了但没认全」
- `lighting.protocol` 是 AlienFX 协议世代（`APIv4` / `APIv8` …），没接管时为空串
- `peripherals[].dpi_stages` 是启用的 DPI 档位（AW558 三档），`report_rate_ms` 是回报间隔毫秒（`1000 / ms` 即 Hz）。不接 AW558 的外设不报这两个键，集成也就不建对应传感器

- `lights[].id` 全局唯一且稳定，用作实体 `unique_id` 的一部分，**不要随会话变化**
- `lights[].kind` 决定这个灯能做什么，集成按它选色域：

  | kind | 含义 | HA 色域 |
  | --- | --- | --- |
  | `rgb` | 真能下发颜色的硬件灯区 | `rgb` + 灯效列表 |
  | `brightness` | 宏键，官方只支持亮度 | `brightness` |
  | `switch` | 电源键，映射 App 里的灯效开关 | `onoff` |
  | `group` | 聚合灯（整机 / 键盘 / 外设），向下兼容旧实体 | `rgb` |

- 13 个灯区的固定 id（顺序即物理位置：顶盖 → 电源/宏键 → 键盘 → 触摸板 → 灯带）：

  | id | 名称 | kind |
  | --- | --- | --- |
  | `zone_alien_head` | 顶盖头像 | rgb |
  | `zone_screen_logo` | 屏幕 Logo | rgb |
  | `zone_power_button` | 电源按钮 | switch |
  | `zone_macro_keys` | 宏键（仅亮度） | brightness |
  | `zone_kb_left` | 键盘左 | rgb |
  | `zone_kb_mid_left` | 键盘中左 | rgb |
  | `zone_kb_mid_right` | 键盘中右 | rgb |
  | `zone_kb_right` | 键盘右 | rgb |
  | `zone_touchpad` | 触摸板 | rgb |
  | `zone_tron_left` | 左侧灯带 | rgb |
  | `zone_tron_right` | 右侧灯带 | rgb |
  | `zone_lcd_left` | 屏下左灯条 | rgb |
  | `zone_lcd_right` | 屏下右灯条 | rgb |

- `lights[].brightness` 为 0–100 整数，0 视为关灯。**亮度是硬件全局寄存器**（AlienFX 没有分区亮度），调任何一个灯区的亮度，所有灯区会一起变
- `lights[].rgb` 为 0–255 三元组
- `lights[].effect` 必须是 `effects` 里的某个值，且**按灯区独立**：给顶盖设呼吸，键盘那几区的 `effect` 仍是它们自己的值
- `lights[].effects` 是设备真实支持的灯效，可为空数组（不支持灯效的设备）；集成按它生成每个灯区的效果下拉
- `lights[].tempo` 是节奏原始值：机身灯区为毫秒（100–20000，AlienFX 全局寄存器），外设灯为官方 BacklitTempo 档位（0=慢 1=中 2=快）
- `lights[].tempo_title` 是把 `tempo` 折成 `tempos` 里的档位后的当前值，集成用它显示节奏下拉
- `lights[].tempo_ms` 是统一到毫秒的节奏值：机身原样，外设按 4000/2500/1200 折算，自动化里直接读这个
- `lights[].tempos` 是可选的节奏档位（当前恒为 `["慢","中","快"]`），没这个键就不生成节奏实体
- `climate` 按「键存在才建实体」：某机型读不到的温区**不要出现这个键**，集成就不会建那个实体。GPU 温度在 SMC 没 `TG*` 键的机型上改从显卡驱动（`IOAccelerator.PerformanceStatistics["Temperature(C)"]`）读，读到才有 `gpu`
- `climate_source` 每格温度实际读的键名（SMC 键或 `NVAccel·Temperature`），集成挂在温度实体的属性里
- `climate_missing` 缺失温区的原因，集成落成诊断实体（`*_不可用原因`）。只解释、不假装有值：读不到就仍然不建温度实体
- `fans[].index` 从 1 开始；`max_rpm` 用于算负载百分比，没有就给 `null`
- `peripherals` 只用于连接状态，不产生可控实体

## POST /api/v1/lights/{id}

只发要改的字段，App 端按字段合并后下发硬件。

```json
{ "on": true, "brightness": 60, "rgb": [255, 0, 128], "effect": "breathing", "tempo": "快" }
```

- 全部字段可选
- `on: false` 表示关灯，其余字段可省略
- 对 `zone_*` 下发颜色/灯效**只刷这一个灯区**；下发给 `keyboard` / `chassis` 才是整片刷新
- `brightness` 无论发给哪个灯区，都是全局亮度（硬件只有一条亮度寄存器）
- `tempo` 接受 `"慢"` / `"中"` / `"快"`，也可直接给毫秒（100–20000）。机身灯区按毫秒换算（慢 4000 / 中 2500 / 快 1200），外设灯按官方 BacklitTempo 档位下发；机身节奏同样是全局寄存器，改一区等于改全场
- `tempo_ms` 是毫秒专用入口（v2.28.8 起，推荐给 HA 的 `number.*_节奏毫秒` 用）：机身原样写入，外设存原值、下发时按 4000/2500/1200 就近取档，回读仍是写入的那个毫秒数。同时给 `tempo` 与 `tempo_ms` 时以 `tempo_ms` 为准
- `zone_power_button` 只接受 `on`，控制的是 App 里「灯效跟随灯区」开关；17 R4 官方灯表里没有它的可寻址灯
- `zone_macro_keys` 只认 `brightness` 和 `on`，颜色字段会被忽略
- 返回 `200` 与最新状态片段；字段非法返回 `400`，令牌错误返回 `401`
- 下发失败（硬件忙、外设已拔）返回 `409`，错误体 `{"error": "..."}`

## mDNS 自动发现

AlienMAC 用系统 Bonjour 广播一个服务，集成在 `manifest.json` 里声明同一类型即可自动弹发现卡片。

- 服务类型：`_alienmac._tcp.local.`
- 服务名：`AlienMAC-<serial>`，同一网段多台不重名
- 端口：SRV 记录里的实际监听端口（**不要用默认端口去猜**，App 换端口时 SRV 才是真相）

TXT 记录：

| 键 | 必填 | 含义 |
| --- | --- | --- |
| `serial` | 是 | 机器序列号，集成拿它当 `unique_id`；缺了就只能退化成手动添加 |
| `api` | 是 | 接口版本，当前为 `1`；与集成不一致时集成直接拒绝，不去猜字段 |
| `name` | 否 | 显示名，格式「机型 · 机器名」，缺失时用服务名 |
| `host` | 否 | 机器名（Bonjour 里的那台 Mac，如 `iMac`）。集成拿它把同名发现卡片分开；老版 App 没有这条时退回 SRV 主机名 |
| `model` | 否 | 机型，用作设备卡片的 model |
| `auth` | 否 | `1` 表示需要 Bearer 令牌，`0`/缺省表示不校验 |
| `path` | 否 | 接口前缀，当前为 `/api/v1` |

发现后的行为：

0. 两台机器型号相同（或都没接机身，机型都退化成 `Alienware`）时，`name` 靠 `host` 区分：集成在发现卡片上拼成「机型 · 机器名」，条目重名时同样追加机器名
1. TXT 里有 `serial` 且已配置过 → 不打扰用户，只把配置里的 host/port 更新到新值（换 IP、换 DHCP 租约自愈）
2. TXT 里没有 `serial`（旧版 App）→ 先不设 `unique_id`，等确认页探到真序列号再设，避免占住一个 `host:port` 型假 ID
3. `api` 与集成不一致 → `abort: incompatible_api`
