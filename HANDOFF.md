# HANDOFF.md — ytdl 开发交接记录

## 当前阶段
- **状态**：全部切片（Stage 2 / Slice 1 / Slice 2 / Slice 3）已完成代码交付。
  `pytest -v` 58 passed / 0 failed（ytdl Conda 环境）。
- **Slice 3（Windows 静默常驻 + 多站点实机兼容修复）已完成**：
  - `scripts/start_silent.vbs`、`scripts/stop_ytdl.bat`、`scripts/update_ytdlp.bat`、`README.md` 落地。
  - 多站点 Cookie 别名映射 + Netscape 格式对齐（extension/）。
  - `yt-dlp` 多站点防坑参数（noplaylist / format_sort）、多视频搬运、速度格式化、报错归类（backend/downloader.py）。
  - 失败后清理 0 字节空临时目录、保留 `.part`（backend/worker.py）。
- **Conda 环境**：`ytdl`（Python 3.11）。注意：本会话开始时该环境实际为空，
  已补装 `pytest fastapi uvicorn pydantic-settings httpx yt-dlp winotify`。
  后续会话若报 `No module named pytest`，先执行此安装步骤。
  **注意**：终端默认激活的是 base 环境，跑测试必须显式使用
  `E:\PythonEnvironment\conda\envs\ytdl\python.exe -m pytest -v`。

## 切片进度总览
- [x] **Stage 2**：初始化项目骨架（目录、`.env` 模板、`.gitignore`），完成初始 Git commit
- [x] **Slice 1**：本地后端核心（`backend/` + `tests/`），通过全套 `pytest`
- [x] **Slice 2**：Manifest V3 浏览器插件（`extension/`），代码交付完成，待实机验收
- [x] **Slice 3**：Windows 静默常驻脚本（`scripts/`）与多站点兼容修复，全部完成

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

## Slice 2 交付物（extension/，纯原生 MV3，无构建链）
- `manifest.json`：MV3，权限 `contextMenus/activeTab/cookies/alarms`，
  host_permissions 含本地 API 与全 http/https（按页面 URL 读 Cookie）。
- `icons/icon16/48/128.png`：Python `struct`+`zlib` 手写 PNG（蓝色底白色下载箭头），零依赖。
- `background.js`（Service Worker）：
  - `onInstalled` 注册右键菜单「使用 ytdl 下载此视频」（contexts: page/link/video），
    URL 取值 `info.linkUrl || info.pageUrl || tab.url`。
  - Cookie 提取仅 `chrome.cookies.getAll({ url })` → Netscape 格式（7 列 Tab 分隔，
    session cookie 过期填 0），不持久化、不打印。
  - `chrome.alarms` 每 0.5 分钟轮询 `/tasks`；启动/提交/重试/删除后立即刷新角标
    （Popup 通过 `runtime.sendMessage({type:"refresh-badge"})` 触发）。
  - 角标优先级：后端不可达→灰 `OFF`；`failed_count>0`→砖红 `#C84B31` 常驻；
    `active_count>0`→蓝 `#3A6EA5`；空闲→清空。
- `popup.html/css/js`：暖纸米色低眩光面板（严格按规则 20 色板）。
  - 顶部栏：`/health` 展示后端在线状态、yt-dlp 版本、代理已连接/直连模式 +「下载当前页面」。
  - 任务列表：打开期间每 1.5s 轮询 `/tasks`（关闭即停），进度条 + MB/GB 体积 + 速度；
    排序 failed 置顶 → downloading/queued → completed。
  - 失败卡片：错误码 + 中文原因 + 已下体积/进度 +「断点续传」（自动重拉该 URL 最新 Cookie
    后调 `POST /tasks/{id}/retry`）+「放弃并清理」（`DELETE /tasks/{id}`）；
    进行中/排队中支持「取消并清理」。

## Slice 2 验证
- `node --check` 两个 JS 文件语法零错误；`manifest.json` JSON 解析通过；三枚 PNG 头校验合法。
- Node 桩冒烟（临时脚本，用后即删）：Netscape 首行/7 列/session=0、角标 OFF 灰 /
  失败红 / 进行中蓝 / 空闲清空，共 11 项全 PASS。
- `pytest -v`（ytdl 环境）45 passed / 0 failed，后端零改动。

## Slice 3 交付物
- `scripts/start_silent.vbs`：相对定位项目根，用
  `E:\PythonEnvironment\conda\envs\ytdl\pythonw.exe` 无黑框启动
  `uvicorn backend.server:app --host 127.0.0.1 --port 18923`；启动前探测端口，已运行则退出。
- `scripts/stop_ytdl.bat`：PowerShell 精准结束命令行含 `backend.server:app` 的
  `pythonw.exe`/`python.exe`，不误杀其他 Python 进程。
- `scripts/update_ytdlp.bat`：`python.exe -m pip install -U yt-dlp` 后提示重启服务。
- `README.md`：插件加载、`shell:startup` 开机常驻、停止与升级说明。
- `extension/`：`cookiesToNetscape` 严格按 `!hostOnly` 对齐 domain/includeSubdomains，
  `expirationDate` 取整；新增短链别名映射（x/twitter/t.co、youtu.be、b23.tv、redd.it、
  tiktok 短链）与 X 的 auth_token/ct0 镜像；右键/Popup/断点续传统一共用导出函数。
- `backend/downloader.py`：`noplaylist`、`format_sort=["res","ext:mp4:m4a"]`；
  多视频成品全部安全搬运（`file_path` 记首个）；`format_speed` 人类可读速度；
  `Sign in to confirm`/`not a bot` 归类 `AUTH_EXPIRED`；`error_message` 统一
  中文提示 + 截断尾行（≤180 字符）。
- `backend/worker.py`：失败后 `_prune_empty_tmp` 清理 0 字节空临时目录，保留 `.part`；
  修复 `_write_cookies` 返回已落盘 cookies 路径，确保 downloader 用完即焚。
- `tests/test_slice3.py`：13 项离线用例覆盖上述全部后端改动。

## 下一步行动
1. 人工实机验收：Chrome/Edge 加载 `extension/` 零报错；X/YouTube/B站真实下载；
   断代理模拟失败后红标 + Popup 中文原因；「断点续传」续完；「放弃并清理」彻底删除。
2. 双击 `start_silent.vbs` 验证无黑框常驻；`stop_ytdl.bat` 精准停止；`update_ytdlp.bat` 升级。
3. 注意 `backend/server.py` 模块级 `app = create_app()` 在导入时会创建 `data/ytdl.db`，
   该文件已被 `.gitignore`（`*.db`）忽略，不入库。
