# HANDOFF.md — ytdl 开发交接记录

## 当前阶段
- **状态**：Stage 1（规格与规则定稿）已完成，准备进入 Stage 2（初始化目录骨架并首次提交）。
- **Conda 环境**：`ytdl`（Python 3.11，已安装 `ffmpeg`、`yt-dlp`、`fastapi`、`uvicorn`、`pydantic-settings`、`winotify`、`pytest`、`httpx`）。

## 切片进度总览
- [ ] **Stage 2**：初始化项目骨架（空模块占位、配置模板、目录结构）并完成初始 Git commit
- [ ] **Slice 1**：本地后端核心（`backend/` + `tests/`），通过全套 `pytest` 与实机 X/B 站下载验收
- [ ] **Slice 2**：Manifest V3 浏览器插件（`extension/`），验证自动带 Cookie、红标常驻与断点续传面板
- [ ] **Slice 3**：Windows 静默常驻脚本（`scripts/`）与强杀恢复端到端收尾

## 下一步行动
1. 按 `docs/spec.md` 建立基础目录骨架与配置文件，完成首次原子提交 `chore: init ytdl project skeleton and rules`。
2. 开启新对话窗口，启动 **Slice 1** 开发。