# 00 - 项目背景与硬边界

## 项目定位
- 名称：`ytdl`
- 形态：薄壳浏览器插件（Chrome/Edge Manifest V3）+ 本地 Python 后台服务（FastAPI + SQLite + `yt-dlp`）。
- 目标：一键将当前页面视频链接和登录态交给本地 `yt-dlp` 静默下载，支持代理自动探测、大文件断点续传与失败显性提醒。

## 运行环境（Windows）
- 操作系统：Windows 10/11（PowerShell 终端）
- Python 环境：独立 Conda 环境 `ytdl`（Python 3.11），已内置 `ffmpeg`
- 常用本地代理：`127.0.0.1:7897`（支持运行前自动探测，未开启时自动回退直连）

## 硬边界（严禁越界）
1. **不碰 DRM**：不实现任何解密、录屏或绕过 DRM 版权保护的功能。
2. **不过度抽象**：不设计复杂的插件注册框架或抽象工厂；仅通过把下载执行逻辑收口到 `backend/downloader.py` 保持自然解耦。
3. **无前端构建链**：`extension/` 必须使用原生 HTML/CSS/JS（Manifest V3），严禁引入 Webpack、Vite、React 或 `package.json`。
4. **单机本地工具**：不引入用户账号体系、云端同步或外部数据库（仅用本地 SQLite）。