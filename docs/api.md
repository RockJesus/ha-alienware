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
  "app_version": "2.26.0",
  "api_version": 1,
  "lights": [
    {
      "id": "keyboard",
      "name": "键盘",
      "on": true,
      "brightness": 80,
      "rgb": [0, 240, 255],
      "effect": "static",
      "effects": ["static", "breathing", "pulse", "spectrum"]
    },
    {
      "id": "periph_aw558",
      "name": "AW558 鼠标",
      "on": true,
      "brightness": 60,
      "rgb": [0, 240, 255],
      "effect": "breathing",
      "effects": ["morph", "pulse", "color", "breathing", "spectrum", "fireworks", "defaultBlue", "rotary"]
    }
  ],
  "climate": {
    "cpu": 62.1,
    "gpu": null,
    "enclosure": 39.5,
    "memory": null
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
      "vid_pid": "04CA:00A5"
    }
  ]
}
```

字段说明：

- `lights[].id` 全局唯一且稳定，用作实体 `unique_id` 的一部分，**不要随会话变化**
- `lights[].brightness` 为 0–100 整数，0 视为关灯
- `lights[].rgb` 为 0–255 三元组
- `lights[].effect` 必须是 `effects` 里的某个值
- `lights[].effects` 是设备真实支持的灯效，可为空数组（不支持灯效的设备）
- `climate` 里读不到的温区给 `null`，**不要省略键**以外的语义；集成按「键存在才建实体」，所以某机型没有的温区直接不要出现这个键
- `fans[].index` 从 1 开始；`max_rpm` 用于算负载百分比，没有就给 `null`
- `peripherals` 只用于连接状态，不产生可控实体

## POST /api/v1/lights/{id}

只发要改的字段，App 端按字段合并后下发硬件。

```json
{ "on": true, "brightness": 60, "rgb": [255, 0, 128], "effect": "breathing" }
```

- 全部字段可选
- `on: false` 表示关灯，其余字段可省略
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
| `name` | 否 | 显示名，缺失时用服务名 |
| `model` | 否 | 机型，用作设备卡片的 model |
| `auth` | 否 | `1` 表示需要 Bearer 令牌，`0`/缺省表示不校验 |
| `path` | 否 | 接口前缀，当前为 `/api/v1` |

发现后的行为：

1. TXT 里有 `serial` 且已配置过 → 不打扰用户，只把配置里的 host/port 更新到新值（换 IP、换 DHCP 租约自愈）
2. TXT 里没有 `serial`（旧版 App）→ 先不设 `unique_id`，等确认页探到真序列号再设，避免占住一个 `host:port` 型假 ID
3. `api` 与集成不一致 → `abort: incompatible_api`
