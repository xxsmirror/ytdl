# 30 - 测试规范与切片验收门禁

## 测试运行方式
- 在 `ytdl` Conda 环境下执行：`pytest -v`
- 测试必须 100% 离线可运行：使用 `tmp_path` 隔离临时下载目录和临时 SQLite 数据库，通过 `monkeypatch` / `unittest.mock` 模拟 `yt_dlp.YoutubeDL`、代理端口探测、磁盘空间和系统通知。

## 必测核心用例（缺一不可）
1. **代理探测测试**：
   - 本地端口连通时返回代理 URL；
   - 端口未监听时返回 `None` 且不抛异常；
   - 命中 `NO_PROXY_DOMAINS`（如 `bilibili.com`）时即使代理开启也强制返回 `None`。
2. **磁盘预检测试**：
   - 模拟剩余空间低于 `MIN_FREE_DISK_GB` 时，不启动 `yt-dlp`，直接标记 `DISK_FULL` 并触发失败通知。
3. **大文件中断与断点续传测试**：
   - 模拟下载写出一半 `.part` 文件后抛出网络超时异常：验证任务变为 `failed (NETWORK)`、已下字节数被记录、`.part` 文件仍保留在 `.ytdl_tmp/{id}/`、临时 `cookies.txt` 已被销毁、触发失败通知。
   - 调用 `POST /tasks/{id}/retry`：验证状态回到 `queued` 且 `.part` 文件未被误删。
4. **放弃并清理测试**：
   - 调用 `DELETE /tasks/{id}`：验证 `.ytdl_tmp/{id}/` 整个目录被彻底删除，且不影响正式下载目录里已完成的 `.mp4`。
5. **启动崩溃恢复测试**：
   - 预置一条 `downloading` 状态记录后触发启动恢复逻辑：验证自动转为 `failed (INTERRUPTED)`。
6. **文件名清洗与防重名测试**：
   - 含非法字符和超长标题能正确截断清洗；目标目录已存在同名文件时自动生成 `_1` 后缀。

## 验收门禁
- 每个 Slice 结束前，必须达到：`pytest -v` 0 失败 + 人工完成该 Slice 在 `docs/spec.md` 中列出的实机验收步骤。