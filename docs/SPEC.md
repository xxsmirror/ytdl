# ytdl 项目规格说明书 (docs/spec.md)

## 1. 项目定位与硬边界
- **一句话定位**：薄壳浏览器插件 + 本地 Python `yt-dlp` 后台，实现“浏览器一键触发、自动带登录态、自动判代理、大文件可断点续传、失败必显性提醒”的通用视频下载器。
- **支持范围**：`yt-dlp` 原生支持的常规视频网站（优先保障 X/Twitter、YouTube、B站）。
- **明确不做（硬边界）**：
  - 不处理任何 DRM 加密流媒体（如 Netflix、付费加密网课）。
  - 不做复杂的插件扩展框架（仅通过模块拆分把调度层与 `downloader.py` 解耦）。
  - 不做前端打包构建流程（浏览器插件使用原生 Manifest V3 + 纯 HTML/CSS/JS，免 npm 编译）。

## 2. 目录结构
- `AGENT.md`：唯一规则入口文件
- `HANDOFF.md`：切片进度与交接记录
- `docs/spec.md`：本规格书
- `docs/rules/`：5 份拆分规则文件（00~40）
- `backend/`：本地 Python 服务
  - `config.py`：读取 `.env`（服务端口、代理地址、下载目录、最小磁盘空间阈值、并发数）
  - `db.py`：SQLite 任务表初始化与原子状态更新
  - `proxy.py`：毫秒级 TCP 探测本地代理（默认 `127.0.0.1:7897`），支持 `NO_PROXY_DOMAINS` 强制直连
  - `downloader.py`：隔离封装 `yt-dlp`（断点续传、进度回调、错误归类翻译、安全命名、临时目录管理）
  - `worker.py`：后台任务队列（默认单任务顺序执行或最多 2 并发）、磁盘预检、启动时异常任务恢复
  - `notifier.py`：Windows 桌面通知封装（成功静默简报 / 失败显性提醒）
  - `server.py`：FastAPI HTTP 接口（仅绑定 `127.0.0.1`）
- `extension/`：Chrome / Edge 插件（Manifest V3）
  - `manifest.json`：声明 `contextMenus`、`activeTab`、`cookies`、`alarms`、`host_permissions`
  - `background.js`：右键菜单注册、按当前页面域名提取 Netscape 格式 Cookie、定时轮询本地状态更新红标
  - `popup.html` / `popup.css` / `popup.js`：暖纸米色低眩光任务面板（下载进度、失败列表、一键断点续传、放弃并清理、健康状态指示）
- `scripts/`：Windows 运维脚本
  - `start_silent.vbs`：调用 `ytdl` Conda 环境下的 `pythonw.exe` 无黑框静默启动服务
  - `update_ytdlp.bat`：一键 `pip install -U yt-dlp` 并提示重启服务
- `tests/`：后端单元测试与接口测试

## 3. 核心契约与数据模型

### 3.1 SQLite 任务表 (`tasks`)
| 字段 | 类型 | 说明 |
| :--- | :--- | :--- |
| `id` | TEXT (PK) | 短 UUID（8~12位），同时作为 `.ytdl_tmp/{id}` 目录名 |
| `url` | TEXT | 原始视频页面链接 |
| `domain` | TEXT | 提取的主域名（如 `x.com`、`bilibili.com`） |
| `title` | TEXT | 视频标题（解析前可为空，解析后回填） |
| `status` | TEXT | 状态枚举：`queued` / `downloading` / `completed` / `failed` / `cancelled` |
| `progress` | REAL | 下载百分比 `0.0` ~ `100.0` |
| `downloaded_bytes` | INTEGER | 已下载字节数（大文件中断后用于展示已下体积） |
| `total_bytes` | INTEGER | 总字节数（未知时为 0） |
| `speed_text` | TEXT | 当前速度文本（如 `4.2 MiB/s`） |
| `file_path` | TEXT | 成功后最终 `.mp4` 的绝对路径 |
| `error_code` | TEXT | 归类错误码：`NETWORK` / `AUTH_EXPIRED` / `DISK_FULL` / `UNAVAILABLE` / `INTERRUPTED` / `UNKNOWN` |
| `error_message` | TEXT | 面向用户的简明中文报错 + 截断后的原始错误尾行 |
| `created_at` | TEXT | ISO-8601 时间戳 |
| `updated_at` | TEXT | ISO-8601 时间戳 |

### 3.2 本地 HTTP API（默认 `http://127.0.0.1:18923`）
- `GET /health`：返回服务状态、`yt-dlp` 版本号、当前代理探测结果（`proxy_available: bool`）。
- `POST /tasks`：接收 `{ "url": str, "cookies_txt": str | null, "page_title": str | null }`。
  - 若提供了 `cookies_txt`，写入该任务专属的 `.ytdl_tmp/{id}/cookies.txt`（仅本机可读，任务完成或清理时立刻删除）。
  - 返回创建的任务对象（HTTP 201）。
- `GET /tasks`：返回最近 50 条任务列表 + 汇总计数 `{ "active_count": int, "failed_count": int }`（供插件更新角标）。
- `POST /tasks/{id}/retry`：仅允许 `failed` 状态调用。可选择性接收新的 `cookies_txt`（应对 Cookie 过期后刷新页面重试的场景）；保留 `.ytdl_tmp/{id}/` 内的 `.part` 文件，状态重置为 `queued` 重新入队。
- `DELETE /tasks/{id}`：取消或删除记录，并**彻底删除** `.ytdl_tmp/{id}/` 临时目录及残余 `.part` 文件（不影响已完成的正式文件）。

### 3.3 代理与下载规则
- **代理自动探测**：`proxy.py` 在每次任务执行前对配置的 `PROXY_HOST:PROXY_PORT`（默认 `127.0.0.1:7897`）做 200ms TCP socket 探测。
  - 命中 `NO_PROXY_DOMAINS` -> 强制直连。
  - 探测连通 -> 传入 `proxy: http://127.0.0.1:7897`。
  - 探测不通 -> 自动回退直连，不报错。
- **格式与命名**：
  - 默认格式：`bv*+ba/b`，`merge_output_format: mp4`。
  - 临时输出路径：`{DOWNLOAD_DIR}/.ytdl_tmp/{task_id}/%(uploader_id,channel,extractor)s_%(id)s.%(ext)s`。
  - 文件名清洗：强制 `restrictfilenames` 或自定义正则剔除 Windows 非法字符，长度截断在 100 字符内；移入正式目录时若重名自动追加 `_1`、`_2`。
- **大文件容错与显性报错**：
  - 磁盘预检：目标盘可用空间小于 `MIN_FREE_DISK_GB`（默认 `2.0`）时，直接标为 `failed`（`DISK_FULL`）并弹通知。
  - `yt-dlp` 参数：`continuedl=True`, `retries=5`, `fragment_retries=10`, `socket_timeout=30`, `nopart=False`。
  - 错误翻译：将常见异常关键字（如 401/403/login、timeout/connection/proxy、No space left、Private/Deleted）映射为对应 `error_code` 和中文提示。
  - 启动自检：服务启动时扫描 DB，将上次遗留的 `downloading` 任务全部转为 `failed`（`INTERRUPTED`），保留 `.part` 文件等待用户续传。

### 3.4 浏览器插件交互（Manifest V3）
- **触发方式**：
  1. 页面/视频链接右键菜单：「使用 ytdl 下载此视频」。
  2. 点击工具栏图标打开 Popup，顶部提供「下载当前页面」一键按钮。
- **Cookie 自动提取**：调用 `chrome.cookies.getAll({ url })`，转换为标准 Netscape cookies.txt 文本随 `/tasks` 发送（不持久化在插件端）。
- **显性状态反馈**：
  - 后台断开连接：角标显示灰色 `OFF`。
  - 存在失败任务（`failed_count > 0`）：角标显示**红色**数字（最高优先级，不自动消失）。
  - 无失败但有进行中任务（`active_count > 0`）：角标显示蓝色数字。
  - 全部正常空闲：清空角标。
- **Popup 视觉风格**：暖纸米色背景（`#F8F5F0`）、深炭灰文字（`#2C2A29`）、低饱和度状态色，失败卡片顶部高亮并附带「断点续传」与「清理残余」按钮。

## 4. 开发切片规划（单窗口逐片推进）

### Slice 1：本地后端核心、断点续传与状态机
- **范围**：`backend/` 全部模块 + `tests/` 全部测试。
- **验收基准**：
  1. `pytest` 全绿（覆盖代理探测通/不通、磁盘空间不足拦截、状态机流转、模拟下载中断保留 `.part` 且状态变为 `failed`、调用 `/retry` 复原入队、`DELETE` 彻底清理 `.ytdl_tmp/{id}`）。
  2. 手工启动 `uvicorn`，用真实 X 或 B 站短链实测下载并生成规范命名的 `.mp4`。
  3. 实测关闭代理或传无效链接，确认触发 Windows 失败桌面通知且 DB 准确记录 `error_code`。

### Slice 2：薄壳浏览器插件与显性提醒面板
- **范围**：`extension/` 全部文件。
- **验收基准**：
  1. Chrome/Edge 开发者模式无报错加载 `extension/`。
  2. 在 X（含需登录视频）和 B 站右键点击下载，自动携带 Cookie 成功下回高清 MP4。
  3. 下载大视频途中人为断开代理/模拟失败：插件图标立即变红标、系统弹失败通知、Popup 显示已下进度与中文原因；恢复代理后点「断点续传」从进度处继续下完；另测「清理残余」确认 `.ytdl_tmp/{id}` 被彻底删除。

### Slice 3：Windows 静默常驻脚本与端到端收尾
- **范围**：`scripts/start_silent.vbs`、`scripts/update_ytdlp.bat`、开机自启说明、日志轮转（保留最近 5MB 防日志无限膨胀）。
- **验收基准**：
  1. 双击 `start_silent.vbs` 无黑框启动，插件 Popup 显示后端在线。
  2. 强杀 `pythonw.exe` 模拟崩溃后重新启动，验证中断的大文件任务自动变为 `failed (INTERRUPTED)` 并亮红标，且可一键续传。