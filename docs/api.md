# AlienMAC 本地接口契约 v1

集成只依赖这份契约。两边任何一侧改动字段，都要同步把 `API_VERSION` 加一。

## 传输

- 协议：HTTP，明文，仅限内网
- 默认端口：`18711`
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

## 发现（可选，后续加）

AlienMAC 可在局域网广播 mDNS 服务 `_alienmac._tcp`，TXT 里带 `serial` 与 `api_version`，集成侧据此免填 IP。v1 尚未实现，先用固定地址。
