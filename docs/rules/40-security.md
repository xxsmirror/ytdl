# 40 - 安全与隐私红线

## 1. 严格本地监听
- FastAPI / Uvicorn **必须**仅绑定 `127.0.0.1`，严禁绑定 `0.0.0.0` 暴露到局域网。
- CORS 仅允许本机及浏览器扩展来源（`chrome-extension://*`、`edge-extension://*`），禁止在生产配置里随意对公网开放写接口。

## 2. Cookie 生命周期隔离（最高优先级）
- 插件端通过 `chrome.cookies.getAll({ url })` 仅提取**当前目标页面域名**所需的 Cookie，严禁打包导出浏览器全部网站的 Cookie。
- 后端收到 `cookies_txt` 后，仅写入当前任务专属临时文件 `.ytdl_tmp/{task_id}/cookies.txt`。
- **严禁记录日志**：任何日志、报错信息、SQLite 字段、HTTP 响应体中，绝对禁止打印或存储 Cookie 原文。
- **用完即焚**：无论任务成功、失败还是异常退出，在 `downloader.py` 的 `finally` 块中必须立即删除该 `cookies.txt` 文件。

## 3. 防路径穿越与防误删
- `task_id` 仅允许由后端生成安全字符（字母/数字/短横线），校验任何外部传入的 `id` 不得包含 `..`、`/`、`\`。
- `DELETE /tasks/{id}` 只能删除 `{DOWNLOAD_DIR}/.ytdl_tmp/{task_id}/` 下的内容，在执行 `shutil.rmtree` 前必须校验目标路径严格位于 `.ytdl_tmp` 目录之内，严禁误删用户正式下载目录。

## 4. 仓库清洁
- `.env`、`*.db`、`logs/`、`cookies.txt` 及下载的媒体文件绝不允许进入 Git 提交历史。