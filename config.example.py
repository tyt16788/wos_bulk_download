# -*- coding: utf-8 -*-
"""WoS 批量下载配置模板。

使用方法：复制本文件为 config.py，再按需修改。
config.py 属于个人配置，已在 .gitignore 中排除。
"""

# ---------------------------------------------------------------------------
# 检索式：主题词 + WoS 学科分类（论文中使用的检索策略）
# ---------------------------------------------------------------------------
BASE_QUERY = (
    'TS=("Large Language Model" OR "LLM" OR "Diffusion" OR "Multimodal" OR "Transformer" '
    'OR "Reinforcement Learning" OR "Generative AI" OR "Embodied" OR "Foundation Model" OR "Agent") '
    'AND WC=("Computer Science, Artificial Intelligence" '
    'OR "Computer Science, Interdisciplinary Applications" '
    'OR "Automation & Control Systems")'
)

# 检索分片：每一条是一个独立检索（各自拿一个 parentQid）。
# 关键限制：单个 parentQid 的导出上限是 5000 条，所以每片命中数必须 < 5000；
# 预计超过 5000 时，请把时间窗切小（例如按半年 / 按季度）。
#   label    : 用作文件名标签与进度显示（如 "2018"）
#   suffix   : 拼在 BASE_QUERY 之后的检索条件（如 "AND PY=2018"）
#   expected : 预期命中数，用于校验检索是否正确；不确定时写 None 跳过校验
SEARCHES = [
    {"label": "2018", "suffix": "AND PY=2018", "expected": 2568},
    {"label": "2019", "suffix": "AND PY=2019", "expected": 2905},
]

# ---------------------------------------------------------------------------
# 下载参数
# ---------------------------------------------------------------------------
BATCH_SIZE = 500             # 每批导出条数（平台单批上限 500）
PAUSE_BETWEEN_BATCHES = 4    # 批次间间隔（秒）
PAUSE_BETWEEN_QUERIES = 15   # 不同检索之间间隔（秒）
MAX_RETRIES = 4              # 普通错误重试次数（配额类错误不重试，见 README）

# ---------------------------------------------------------------------------
# 浏览器 / 接口
# ---------------------------------------------------------------------------
CDP_URL = "http://127.0.0.1:9222"
ADV_URL = "https://webofscience.clarivate.cn/wos/woscc/advanced-search"
EXPORT_URL = "https://webofscience.clarivate.cn/api/wosnx/indic/export/saveToFile"

# 数据目录（相对本目录；已在 .gitignore 中排除，不会进入版本库）
DATA_DIR = "wos_data"
