"""常量定义。

端口和路径集中在这里，App 端（AlienMAC）对应实现要跟这里的契约保持一致，
任何一方改动都要同步改 API_VERSION。
"""

DOMAIN = "alienware"

# AlienMAC 本地 HTTP 服务默认端口。刻意避开 8899（KVM 在用）和 8123（HA 自己）。
DEFAULT_PORT = 18711

# 默认轮询间隔（秒）。SMC 全表读取不便宜，10 秒是不会把 CPU 拉起来的下限。
DEFAULT_SCAN_INTERVAL = 10
MIN_SCAN_INTERVAL = 5

API_VERSION = 1
API_BASE = f"/api/v1"

CONF_TOKEN = "token"

MANUFACTURER = "Alienware"

# 温度项的中文名。AlienMAC 在某些机型上读不到 GPU / 内存温区，
# 那种情况下字段为 null，实体照样建但显示未知，用户能做自动化判断。
CLIMATE_KEYS = {
    "cpu": "CPU 温度",
    "gpu": "GPU 温度",
    "enclosure": "机身温度",
    "memory": "内存温度",
}
