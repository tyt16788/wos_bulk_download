# WoS 批量下载工具（wos_bulk_download）

> 从 **[MicosLiang/wos_agent](https://github.com/MicosLiang/wos_agent)**（作者 JH Liang）二次改造、专门抽离出来的 **Web of Science 批量下载** 子集。
>
> 原项目是「文献检索 → 批量下载 → LLM 智能筛选 → PDF 获取 → MinerU 版面解析」一体化工具；本目录只保留并强化其中的 **检索与批量导出** 部分，不含 LLM 筛选、PDF 下载、MinerU 解析等模块，也不含任何已下载的数据。

---

## 一、来源与致谢

- **原项目**：WOS Agent — <https://github.com/MicosLiang/wos_agent>（Gitee 镜像：<https://gitee.com/micosliang/wos_agent>）
- **原作者**：JH Liang &lt;missyou@ljh.ac.cn&gt;
- **原项目许可**：保留所有权利，禁止未授权的商业使用。本目录只是在其基础上的个人研究用途改造，**版权归原作者所有**，请遵守原项目许可，不要用于商业目的或未经许可的二次分发。
- 本项目的导出接口调用方式（`parentQid` / `markFrom` / `markTo` / `saveToFile` 等）及会话捕获思路参考了原项目的 `wos_agent/downloader.py`、`wos_agent/session_capture.py` 等实现。

### 在原作者基础上的改动

| 能力 | 原项目 | 本项目 |
|---|---|---|
| 检索 → `parentQid` | 手动粘贴检索式，逐项目配置 | `wos_capture.py`：接管已登录浏览器（CDP），自动检索并抓取 `parentQid` / `SID` / `Cookie` / 命中数 |
| 批量导出 | 按 1,000 条/批 | 按 **500 条/批**（平台单批上限），多 `parentQid` 顺序导出 |
| 分片策略 | 单项目固定 | 按年份/时间片拆检索式，保证每片 **< 5,000 条**（单个 `parentQid` 导出上限） |
| 断点续采 | 有 | 保留并强化：已存在批次自动跳过；**配额耗尽立即停止，不重试** |
| 监控 | 终端输出 | 终端输出 + `progress.json` / `progress_data.js` + `wos_progress.html` 实时进度面板 |
| 合并输出 | 另写脚本 | `wos_merge.py`：合并 `.xls` → CSV，按 UT 去重 |
| 其它模块 | LLM 筛选 / PDF / MinerU | 已移除，不在本目录 |

---

## 二、工作原理（必读）

WoS 的下载分两步：

1. **检索**：在高级检索页执行检索式，结果页 URL 形如 `/wos/woscc/summary/<parentQid>/...`，其中 `parentQid` 就是结果集 ID。
2. **导出**：向 `POST https://webofscience.clarivate.cn/api/wosnx/indic/export/saveToFile` 发请求，带上 `parentQid`、`markFrom` / `markTo`（第几条到第几条）以及会话头（`x-1p-wos-sid`、`Cookie`），返回一个 `.xls` 文件。

### 平台限制（实测）

| 限制 | 现象 | 应对 |
|---|---|---|
| 单个 `parentQid` 导出上限 **5000 条** | 第 11 批（5001–5500）开始报 HTTP 500 | 把检索式按时间/年份分片，**每片命中必须 < 5000** |
| 单批最多 **500 条** | — | `BATCH_SIZE = 500` |
| 机构账号导出配额（实测 `limit=10`，滚动窗口） | `Server.passiveVerificationRequired: Verifiable request limit exceeded [limit=10 used=…]`，且**失败请求也计入 used** | 检测到后**立即停止、不重试**；等配额窗口重置后重跑，已下载批次自动跳过 |
| `SID` / `Cookie` 会过期 | 导不出或 403/500 | 重新登录后重跑 `wos_capture.py` |
| 人机验证（图形验证码） | 页面提示 “unusual activity … verify you are human” | 在浏览器里**手动完成**，完成后 `SID` 会变，需重新 capture |
| 账号无文献库权限 | 检索页跳 `/wos/error`，`DOCUMENTS` 标签禁用，页面显示 Free View | 换成有机构订阅权限的账号 |

---

## 三、目录结构

```
wos_bulk_download/
├── config.example.py         # 配置模板（复制为 config.py 后修改）
├── wos_capture.py            # 检索并捕获 parentQid / SID / Cookie / 命中数
├── wos_download.py           # 批量导出（断点续采 + 进度 + 配额保护）
├── wos_merge.py              # 合并 .xls 为 CSV（按 UT 去重）
├── batch_download_by_qid.py  # 已有 parentQid 列表时的最简批量下载器
├── wos_progress.html         # 进度面板（浏览器打开，每 5 秒自动刷新）
├── requirements.txt
├── .gitignore
└── examples/
    ├── session_params.example.json   # 捕获产物结构示例
    └── queries.example.json          # parentQid 列表配置示例
```

运行后生成的数据目录（已加入 `.gitignore`，不会进版本库）：

```
wos_data/
├── session_params.json       # wos_capture.py 产出（含 SID/Cookie，敏感，勿上传）
├── downloads/                # 分批 .xls：wos_<label>_<from:05d>-<to:05d>.xls
├── progress.json             # 进度状态
├── progress_data.js          # 进度面板数据（window.PROGRESS）
└── merged_wos.csv            # wos_merge.py 产出
```

---

## 四、环境准备

- Windows 10/11，Python 3.8+（实测 Anaconda Python 3.x），Chrome 浏览器
- 安装依赖：

```bash
pip install -r requirements.txt
```

> 只连接已启动的 Chrome（CDP），不需要额外下载 Playwright 浏览器内核。

- 以**调试模式**启动 Chrome（关闭所有 Chrome 窗口后再执行；`chrome_profile` 可换成任意空目录）：

```bat
"C:\Program Files\Google\Chrome\Application\chrome.exe" ^
  --remote-debugging-port=9222 ^
  --user-data-dir="%CD%\chrome_profile" ^
  --no-first-run --no-default-browser-check ^
  "https://webofscience.clarivate.cn/wos/woscc/advanced-search"
```

- 在弹出的 Chrome 窗口中登录 WoS（需机构网络/有权限的账号），确认能看到 **Advanced Search** 检索框。

---

## 五、快速开始

### 第 1 步：配置检索式

```bash
cp config.example.py config.py
```

编辑 `config.py`：

```python
BASE_QUERY = (
    'TS=("Large Language Model" OR "LLM" OR "Diffusion" OR ... ) '
    'AND WC=("Computer Science, Artificial Intelligence" OR ...)'
)

# 每一片是一个独立检索；每片命中必须 < 5000
SEARCHES = [
    {"label": "2018", "suffix": "AND PY=2018", "expected": 2568},
    {"label": "2019", "suffix": "AND PY=2019", "expected": 2905},
]
```

### 第 2 步：捕获会话参数

```bash
python wos_capture.py
```

输出示例：

```
[1/2] 检索 2018 …
  2018: 命中 2568 条 | parentQid=7ad1f02e-... | SID=USW2EC0...
[2/2] 检索 2019 …
  2019: 命中 2905 条 | parentQid=... | SID=USW2EC0...

会话参数已写入: .../wos_data/session_params.json
```

### 第 3 步：批量下载并合并

```bash
python wos_download.py --dry-run   # 可选：先看批次计划
python wos_download.py             # 开始/继续下载（中断后重跑即续采）
python wos_merge.py                # 合并为 CSV
```

下载时可用浏览器打开 `wos_progress.html` 查看实时进度（每 5 秒自动刷新）。

---

## 六、案例：WoS 2018–2019 历史数据补采

**背景**：已有语料覆盖 2020–2026（56,267 条），缺 2018、2019 两年。检索式为 AI 主题 10 词 + 3 个 WoS 类别（`BASE_QUERY` 见 `config.example.py`）。

**为什么按年分片而不是按月**：按月要检索 60 次，请求频繁极易触发人机验证；按年只检索 2 次，且命中都在 5,000 以内：

| 分片 | 检索式后缀 | 预期命中 | 批数（500/批） |
|---|---|---|---|
| 2018 | `AND PY=2018` | 2,568 | 6 |
| 2019 | `AND PY=2019` | 2,905 | 6 |

**配置**：

```python
SEARCHES = [
    {"label": "2018", "suffix": "AND PY=2018", "expected": 2568},
    {"label": "2019", "suffix": "AND PY=2019", "expected": 2905},
]
```

**执行过程**：

```bash
python wos_capture.py     # 2 次检索，分别命中 2568 / 2905
python wos_download.py    # 12 批：wos_2018_00001-00500.xls … wos_2019_02501-02905.xls
python wos_merge.py       # 合并去重
```

**结果**：

| 项 | 值 |
|---|---|
| 检索次数 | 2 |
| 下载批次 | 12（500 条/批） |
| 命中 / 导出 | 2,568 + 2,905 = **5,473** 条（命中=导出，零欠收） |
| 字段数 | 72（`Publication Type` … `Web of Science Record`） |
| 重复 | 0（按 `UT (Unique WOS ID)` 去重） |
| 输出 | `wos_data/merged_wos.csv`（UTF-8-SIG，可直接 pandas / Excel 打开） |

**过程中遇到的真实情况（可作排查参考）**：

- 下载到第 11 批后出现 `passiveVerificationRequired [limit=10 used=19]`（旧账号单次窗口配额耗尽）。**不要重试**；等窗口重置后重新 `python wos_download.py`，自动跳过已有的 10 批，只补剩余的 2 批（批次间可临时加大间隔）。
- 中途触发过图形验证码：在 Chrome 里手动完成，然后**重跑 `wos_capture.py`**（验证后 SID 会更新）。
- 换账号时踩坑：换到过一个只有 Researcher / Free View 权限的账号，检索页直接跳 `/wos/error`、`DOCUMENTS` 标签禁用；换回有机构订阅的账号后恢复正常。

---

## 七、已经有 parentQid 时（最简用法）

如果 `parentQid` 已经拿到（比如从结果页 URL `/summary/<parentQid>/`），只想像清单一样批量下载，可以用 `batch_download_by_qid.py`：

新建 `wos_data/queries.json`（参考 `examples/queries.example.json`）：

```json
{
  "x_sid": "USW2EC0XXXXXXXXXXXX",
  "cookie": "dotmatics.elementalKey=...; sessionid=...; SID=...",
  "query_list": [
    ["<parentQid-1>", 2568, "2018"],
    ["<parentQid-2>", 2905, "2019"]
  ]
}
```

```bash
python batch_download_by_qid.py
```

> `x_sid` 是请求头 `x-1p-wos-sid`，`cookie` 是请求头 `cookie` 的整串；可在浏览器 F12 → Network → 任一次 `saveToFile` 请求中复制，或直接用 `wos_capture.py` 自动抓取。

---

## 八、注意事项与常见问题

1. **单 `parentQid` 超过 5,000 条一定会失败**（第 11 批起 500）。检索式必须按时间/年份拆到每片 < 5,000；命中数可以用 `wos_capture.py` 的 `expected` 校验。
2. **配额耗尽不要重试**：`passiveVerificationRequired` 的失败请求同样计入 `used`，重试只会让情况更糟。脚本已设计为检测到即停（状态记为 `paused_quota`），等窗口重置后重跑即可续采。
3. **`.xls` 是 OLE2 二进制**（不是 HTML 表格），必须用 `xlrd` 读取；不要在 Excel 里「另存为」后再交回脚本，会破坏格式。
4. **会话凭据勿入库**：`SID`、`Cookie`、`parentQid` 都在 `wos_data/` 或 `config.py` 中，已被 `.gitignore` 排除；不要把它们贴到公开渠道。
5. **合规使用**：遵守 Web of Science / Clarivate 的使用条款，控制请求频率（默认批次间隔 4 秒、检索间隔 15 秒）；仅用于个人学术研究，不要用于批量分发或商业用途。
6. **账号权限**：Researcher / Free View 账号没有文献库检索权限，会出现检索页跳错误页；请使用有机构订阅的账号。
7. **断点续采**：任何时刻 Ctrl+C 或断电，重跑 `python wos_download.py` 会自动跳过已有且非空的批次文件。

---

## 九、文件来源对照（本次整理自 `wos_agent-main` 改造版）

| 本目录文件 | 来源 |
|---|---|
| `wos_capture.py` | 由 `wos_harvest_2018_2019.py` 的 `capture_all` 与 `wos_capture_via_cdp.py` 整理合并（修复检索按钮/命中数解析） |
| `wos_download.py` | 由 `wos_harvest_2018_2019.py` 的 `download_batch` / `run` 整理，增加配额耗尽立即停止 |
| `wos_merge.py` | 由 `wos_merge_2018_2019.py` 改为命令行参数 + UT 去重 |
| `batch_download_by_qid.py` | 由 `0 copy.py` 脱敏（去掉硬编码 SID/Cookie/parentQid）并外置 JSON 配置 |
| `wos_progress.html` | 由 `wos_progress.html` 调整数据路径与状态文案 |
| `config.example.py` | 新增（原脚本常量外置） |

未收录的过程脚本（已被上述文件替代或属于一次性排查）：`wos_harvest_2018_2022.py`（全年段单 parentQid 方案，超 5k 上限）、`wos_resume_2019.py` / `wos_resume_newaccount.py`（配额受限时的一次性续采）、`wos_harvest_runner.py`（读取 `0 copy.py` 的 tqdm 版编排）、`combined_excel.py`。所有下载数据（`wos_history/`、`wos_downloads/`、`*.csv`、`*.xls`、`.debug_profile/`）均**未包含**在本目录。

---

## 十、许可

- 上游 **WOS Agent**：© JH Liang，保留所有权利，禁止未授权的商业使用。
- 本目录仅为个人学术研究用途的裁剪整理，沿用上游许可约束；使用前请自行确认符合 Web of Science / Clarivate 的服务条款。
