# 10 - 架构边界与状态机规范

## 目录职责与写入边界
- `backend/`：本地服务核心
  - `config.py`：仅负责从 `.env` 加载配置，禁止硬编码本机绝对路径。
  - `db.py`：仅负责 SQLite 建表与任务 CRUD，禁止包含下载或网络逻辑。
  - `proxy.py`：仅负责 200ms TCP 探测代理端口及 `NO_PROXY_DOMAINS` 域名分流。
  - `downloader.py`：唯一允许 `import yt_dlp` 的文件，负责参数组装、进度回调、错误归类、文件名清洗与成品移动。
  - `worker.py`：后台任务调度、磁盘剩余空间预检、启动时遗留任务恢复。
  - `notifier.py`：封装 Windows 系统通知，通知失败时仅记日志，不得反向搞崩下载流程。
  - `server.py`：FastAPI 路由层，只做参数校验、调用 `db`/`worker` 和返回 JSON，禁止在路由函数里同步阻塞下载。
- `extension/`：纯薄壳前端，禁止任何视频流解析逻辑，只负责提取 URL/Cookie、调用本地 HTTP API、渲染角标与 Popup。
- `scripts/`：Windows 运维脚本（无黑框启动与一键更新 `yt-dlp`）。
- `tests/`：所有自动化测试，严禁向真实外部网站发起网络下载请求。

## 文件落盘与大文件断点续传铁律
1. **临时目录强隔离**：下载过程产生的所有中间文件（`.part`、分片、临时 `cookies.txt`）必须放在 `{DOWNLOAD_DIR}/.ytdl_tmp/{task_id}/`。
2. **成品原子交付**：只有下载并合并为完整 `.mp4` 后，才移动到 `{DOWNLOAD_DIR}`；重名时自动追加 `_1`、`_2` 后缀，绝不覆盖已有文件。
3. **失败保留现场**：任务进入 `failed` 状态时，必须立刻删除临时 `cookies.txt`，但**必须保留** `.part` 等视频分片文件，供用户点击「断点续传」复用。
4. **崩溃自愈**：服务启动时，自动扫描数据库，将所有残留的 `downloading` 任务置为 `failed`（`error_code="INTERRUPTED"`），绝不允许任务永久卡死在下载中。

## 任务状态流转（唯一合法路径）
- 新建 -> `queued`
- 工人拾取 -> `downloading`
- `downloading` -> `completed`（成功移动成品并清理临时目录）
- `downloading` -> `failed`（记录 `error_code`、中文原因、已下字节数，发失败通知）
- `failed` -> `queued`（仅通过 `POST /tasks/{id}/retry` 触发）
- `queued` / `failed` -> `cancelled` 或物理删除（通过 `DELETE /tasks/{id}` 触发并整目录删除 `.ytdl_tmp/{task_id}/`）