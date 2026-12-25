# HANDOFF.md — ytdl 开发交接记录

## 当前阶段
- **状态**：Slice 1（本地后端核心 + 离线测试）已完成，`pytest -v` 45 passed / 0 failed。
  实机验收反馈的 3 个问题已修复（见下方「实机验收修复」）。
- **Conda 环境**：`ytdl`（Python 3.11）。注意：本会话开始时该环境实际为空，
  已补装 `pytest fastapi uvicorn pydantic-settings httpx yt-dlp winotify`。
  后续会话若报 `No module named pytest`，先执行此安装步骤。

## 切片进度总览
- [x] **Stage 2**：初始化项目骨架（目录、`.env` 模板、`.gitignore`），完成初始 Git commit
- [x] **Slice 1**：本地后端核心（`backend/` + `tests/`），通过全套 `pytest`
- [ ] **Slice 2**：Manifest V3 浏览器插件（`extension/`），验证自动带 Cookie、红标常驻与断点续传面板
- [ ] **Slice 3**：Windows 静默常驻脚本（`scripts/`）与强杀恢复端到端收尾

## Slice 1 交付物
- `backend/config.py`：pydantic-settings 读取 `.env`，相对路径按项目根解析。
- `backend/db.py`：SQLite `tasks` 表 + CRUD（参数化查询）、启动恢复 `recover_stale`。
- `backend/proxy.py`：200ms TCP 探测 + `NO_PROXY_DOMAINS` 域名强制直连。
- `backend/downloader.py`：唯一 `import yt_dlp` 的模块；参数组装、进度回调、错误归类翻译、
  文件名清洗与防重名、成品移动、`finally` 中烧毁 `cookies.txt`。
- `backend/worker.py`：线程池调度、磁盘预检、启动异常任务恢复、编排（成功清理 tmp / 失败保留 `.part`）。
- `backend/notifier.py`：winotify 封装，通知失败仅记日志不阻断下载。
- `backend/server.py`：FastAPI 仅绑定 `127.0.0.1`，`/health`、`/tasks`、`/retry`、`DELETE`，CORS 限本机扩展。

## 测试覆盖（tests/，100% 离线）
1. 代理探测通/不通/`NO_PROXY_DOMAINS` 强制直连 —— `test_proxy.py`
2. 磁盘空间不足拦截 `DISK_FULL` —— `test_worker.py::test_disk_full_blocks_download`
3. 大文件中断保留 `.part`、状态 `failed(NETWORK)`、Cookie 用完即焚 —— `test_downloader.py` + `test_worker.py`
4. `POST /retry` 复原入队且不误删 `.part` —— `test_worker.py::test_retry_requeues_and_completes`
5. `DELETE` 彻底清理 `.ytdl_tmp/{id}` 且不动正式文件 —— `test_server.py` + `test_worker.py`
6. 启动崩溃恢复 `INTERRUPTED` —— `test_db.py` + `test_worker.py::test_startup_recovery`
7. 文件名清洗与防重名 `_1` 后缀 —— `test_downloader.py`

## 实机验收修复（3 项，仅 backend/ + tests/）
1. **ANSI 控制字符清洗**：
   - `backend/downloader.py`：yt-dlp 参数加 `"no_color": True`；新增
     `strip_control_chars()`（正则剔除 ANSI 转义序列 `\x1b[...m` 及不可见控制字符），
     在 `translate_error` 生成 `error_message` 前应用（含 stderr 分支）。
   - `backend/notifier.py`：发送 winotify 前对 title/message 同样清洗，
     防止非法字符导致 Windows Toast XML 渲染失败。
2. **日志自动初始化**：`backend/server.py` 新增 `setup_logging()`——
   RotatingFileHandler 写 `logs/ytdl.log`（上限 5MB、保留 2 份、UTF-8），
   模块导入即执行（`uvicorn backend.server:app` 启动即自动建文件），
   幂等防重复；任务失败（`ytdl.downloader`/`ytdl.worker` ERROR）与通知异常
   （`ytdl.notifier` WARNING）均落盘。新增测试 `tests/test_slice1_fixes.py`。
3. **错误归类**：`"no video could be found"`（及其变体 `no video formats found`）
   归类为 `UNAVAILABLE`，不再落入 `UNKNOWN`。

## 下一步行动
1. 开启新对话窗口，启动 **Slice 2**：`extension/`（Manifest V3 薄壳插件）。
   复用 Slice 1 的 HTTP API（Cookie 随 `/tasks` 发送、角标红/蓝/灰、Popup 暖纸米色面板）。
2. 注意 `backend/server.py` 模块级 `app = create_app()` 在导入时会创建 `data/ytdl.db`，
   该文件已被 `.gitignore`（`*.db`）忽略，不入库。
