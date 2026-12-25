# ytdl — 浏览器一键触发本地 yt-dlp 静默下载

薄壳浏览器插件（Chrome/Edge Manifest V3）+ 本地 Python 后台（`yt-dlp` + FastAPI + SQLite）：
一页右键即可自动携带登录态下载视频，代理自动探测、大文件可断点续传、失败必显性提醒。

## 目录结构
- `extension/` 浏览器插件（原生 MV3，无构建链）
- `backend/` 本地 Python 服务（仅绑定 `127.0.0.1`）
- `scripts/` Windows 运维脚本（静默启动 / 停止 / 升级）
- `tests/` 离线单元测试

## 一、加载浏览器插件
1. 打开 Chrome / Edge，地址栏输入 `chrome://extensions`（Edge 为 `edge://extensions`）。
2. 打开右上角「开发者模式」。
3. 点击「加载已解压的扩展程序」，选择本项目的 `extension/` 文件夹。
4. 工具栏出现 ytdl 图标即加载成功（无报错即正确）。

## 二、启动本地后台服务（静默常驻）
- 直接双击 `scripts/start_silent.vbs`：无黑框后台启动，插件 Popup 顶部显示「后端在线」。
- 开机无感常驻：把 `start_silent.vbs` 的快捷方式放进 Windows 启动文件夹
  （`Win+R` 输入 `shell:startup` 打开该目录，把快捷方式拖进去即可）。
- 服务仅监听 `127.0.0.1:18923`，不暴露到局域网。

## 三、停止与升级
- 停止服务：双击 `scripts/stop_ytdl.bat`（仅结束命令行含 `backend.server:app` 的进程）。
- 升级 yt-dlp：双击 `scripts/update_ytdlp.bat`，完成后重新双击 `start_silent.vbs` 重启生效。

## 四、日常使用
- 在视频页面（X/Twitter、YouTube、B站等）右键「使用 ytdl 下载此视频」。
- 或点击工具栏图标打开 Popup，顶部「下载当前页面」一键提交。
- 失败任务会亮红标并在 Popup 显示中文原因；点「断点续传」可从断点继续，点「放弃并清理」彻底删除临时文件。
