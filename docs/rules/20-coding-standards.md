# 20 - 编码规范与交互约束

## Python 后端规范
- 使用 Python 3.11 类型注解（`str | None`、`list[str]` 等现代写法）。
- 路径操作统一使用 `pathlib.Path`，严禁手动拼接反斜杠字符串。
- SQLite 查询全部使用参数化占位符（`?`），严禁字符串拼接 SQL。
- 日志使用标准库 `logging` + `RotatingFileHandler`（单文件上限 5MB，保留 2 个备份），写入 `logs/ytdl.log`。

## 显性报错规范（杜绝静默失败）
- 严禁出现空的 `except Exception: pass`。
- `downloader.py` 必须把常见异常映射为明确的 `error_code` 与人话中文提示：
  - `AUTH_EXPIRED`：401 / 403 / login required / Sign in -> “登录态已过期或需要登录，请刷新原网页后点击断点续传”
  - `NETWORK`：timeout / connection / proxy / reset -> “网络连接或代理中断，请检查网络/代理后点击断点续传”
  - `DISK_FULL`：磁盘预检不足或 No space left -> “目标磁盘剩余空间不足，请清理空间后重试”
  - `UNAVAILABLE`：Private / Deleted / 404 / Unsupported URL -> “视频已删除、私密或暂不支持该链接”
  - `INTERRUPTED`：服务重启恢复的残留任务 -> “后台异常中断，已保留下载进度，可断点续传”
  - `UNKNOWN`：其他异常 -> “下载失败，请查看错误详情” + 截断后的原始报错尾行（不超过 200 字符）

## Windows 文件名安全规范
- 剔除 Windows 非法字符（`\ / : * ? " < > |`）及控制字符、换行符。
- 文件名主干长度上限 100 字符，避免触发 Windows 260 字符路径限制。

## 插件 UI 视觉规范
- 保持暖纸米色低眩光风格：背景 `#F8F5F0`，卡片 `#FFFFFF`，主文字 `#2C2A29`，次要文字 `#6E6A66`，边框 `#E6E0D6`。
- 失败状态使用低饱和度砖红（`#C84B31`），进行中使用沉稳蓝（`#3A6EA5`），成功使用橄榄绿（`#4A7C59`）。
- Popup 打开后优先置顶展示 `failed` 任务，明确标出已下体积/进度与「断点续传」「放弃并清理」按钮。