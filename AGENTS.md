# AGENT.md — ytdl 开发总入口

本项目遵循“规格驱动 + 单窗口切片推进”的人机协作工作流。开始任何任务前，必须先按顺序读取以下文件：

1. 项目规格书：`docs/spec.md`
2. 当前进度交接：`HANDOFF.md`
3. 工程规则（全部位于 `docs/rules/`）：
   - `docs/rules/00-project-context.md`（项目定位、环境与硬边界）
   - `docs/rules/10-architecture.md`（目录归属、模块解耦与状态机铁律）
   - `docs/rules/20-coding-standards.md`（Python / JS 编码与报错规范）
   - `docs/rules/30-testing.md`（测试基准与验收门禁）
   - `docs/rules/40-security.md`（本地监听、Cookie 隔离与防误删红线）

## 执行铁律
- **严格按切片施工**：每次只做当前指令指定的 Slice，禁止跨目录提前修改未授权模块。
- **变更先过测试**：每完成一个切片，必须运行 `pytest` 并确保全绿，再更新 `HANDOFF.md` 准备原子化 Git 提交。
- **绝不静默吞错**：任何下载中断、代理异常、磁盘不足或进程崩溃，必须落库记录错误码并显性暴露给用户。