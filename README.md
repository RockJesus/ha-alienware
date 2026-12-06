# HA Alienware

Home Assistant 自定义集成：把 Alienware 笔记本的灯效、温度、风扇转速和外设状态接进 HA。

数据由 [AlienMAC](https://github.com/RockJesus/AlienMAC)（macOS 端的 Alienware 灯控 App）通过本地 HTTP 接口提供，集成只做翻译，不直接碰硬件。

## 前置条件

- AlienMAC **2.26.0 及以上**，在「设置 → 接入 Home Assistant → 本地接口」里打开服务
- Home Assistant 与 AlienMAC 在同一网段，能直连那个端口（默认 `8899`）
- 不需要 MQTT broker
- 局域网能通 mDNS（组播 5353/udp）：靠它自动发现，走不了也能手动填 IP

## 安装

### HACS

1. HACS → 集成 → 右上角菜单 → 自定义存储库
2. 填 `https://github.com/RockJesus/ha-alienware`，类别选「集成」
3. 搜索 **Alienware Lighting** 安装，重启 Home Assistant

### 手动

把 `custom_components/alienware` 整个目录拷到 HA 配置目录的 `custom_components/` 下，重启。

## 添加

AlienMAC 运行时会在局域网广播自己，装好集成后 **设置 → 设备与服务** 会直接出现「发现 AlienMAC」的卡片，点一下就进确认页——只需要决定要不要填令牌。

手动添加也留着：设置 → 设备与服务 → 添加集成 → **Alienware Lighting**，填主机地址和端口。

如果 AlienMAC 里设了访问令牌，一并填入；留空表示不校验，只建议在可信内网这么用。

同一网段有多台 Alienware 时，每台加一条配置即可，实体靠设备序列号区分，不会互相覆盖。

换 IP 之后不用删了重建：AlienMAC 再被广播到时，集成会把配置里的地址悄悄改到新值。

## 会生成哪些实体

| 类型 | 说明 |
|---|---|
| 灯 | 键盘、机身灯带、触控板、AW558 鼠标。支持 RGB 调色、0–100 亮度、灯效 |
| 传感器 | CPU / GPU / 机身 / 内存温度，每台风扇转速（带 `max_rpm` 和负载百分比属性） |
| 二进制传感器 | 每个外设的连接状态 |

读不到的温区（例如 Intel 机型通常没有 GPU 和内存温区）不会建成实体，避免出现一堆永远显示未知的传感器。

## 灯效能做什么

灯效列表由 AlienMAC 按设备实际支持的能力上报。键盘、机身灯带的灯效集合和 AW558 鼠标不同，在 HA 里看到的就是该设备真实支持的那些。

亮度设到 0 等同于关灯；从关到开时如果没给亮度，会按 100% 处理。

## 轮询间隔

默认 10 秒，可在集成选项里改（最小 5 秒）。间隔越小越实时，但每次轮询都会读一遍 SMC，不建议低于 5 秒。

## 错误排查

| 现象 | 原因 |
|---|---|
| 添加时报「连不上」 | AlienMAC 没运行 / 本地接口没开 / 端口被防火墙拦 / IP 变了 |
| 添加时报「令牌不对」 | AlienMAC 里生成过令牌，这里没填或填错 |
| 实体可用但一直「未知」 | 该项硬件读不到（如 Intel 机型的 GPU 温度） |
| 实体变灰 | AlienMAC 退出了或机器休眠，这是预期行为 |

## 接口约定

集成与 AlienMAC 之间的 HTTP 契约见 [docs/api.md](docs/api.md)。

## 许可

MIT
