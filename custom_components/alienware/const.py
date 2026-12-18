"""常量定义。

端口和路径集中在这里，App 端（AlienMAC）对应实现要跟这里的契约保持一致，
任何一方改动都要同步改 API_VERSION。
"""

DOMAIN = "alienware"

# AlienMAC 内置 HTTP 服务的首选端口。被占用时 App 自己会退到 8900 / 8901 / 8890，
# 所以这个值只用于手动添加时的默认值和拿不到 SRV 端口的兜底；
# 自动发现走 zeroconf，端口从 SRV 记录里读，App 换端口不影响。
DEFAULT_PORT = 8899

# 默认轮询间隔（秒）。SMC 全表读取不便宜，10 秒是不会把 CPU 拉起来的下限。
DEFAULT_SCAN_INTERVAL = 10
MIN_SCAN_INTERVAL = 5

API_VERSION = 1
API_BASE = "/api/v1"

CONF_TOKEN = "token"

# mDNS 服务类型。AlienMAC 用系统 Bonjour 广播 _alienmac._tcp，
# HA 侧只要在 manifest 里声明这个类型，同一网段一开 App 就会弹出发现卡片，
# 用户不必再去查 IP。服务名用 "AlienMAC-<序列号>" 保证同一网段多台不重名。
ZEROCONF_TYPE = "_alienmac._tcp.local."

# TXT 记录键名。这几个键是集成判断「这台是不是能用的 AlienMAC」的全部依据，
# 少一个就退化成手动填写，所以 App 侧广播时必须带齐 name / serial / api。
TXT_NAME = "name"
TXT_HOST = "host"
TXT_MODEL = "model"
TXT_SERIAL = "serial"
TXT_API = "api"
TXT_AUTH = "auth"

MANUFACTURER = "Alienware"

# 温度项的中文名。AlienMAC 在某些机型上读不到 GPU / 内存温区，
# 那时 climate 里干脆没有这个键，集成也就不建实体（建一只永远未知的更难解释）；
# 缺失原因由 App 的 climate_missing 带过来，落成一个诊断实体。
CLIMATE_KEYS = {
    "cpu": "CPU 温度",
    "gpu": "GPU 温度",
    "enclosure": "机身温度",
    "memory": "内存温度",
}
