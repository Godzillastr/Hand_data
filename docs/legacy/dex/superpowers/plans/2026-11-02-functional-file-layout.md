# 按功能整理文件与文件夹

用户澄清：希望实际按功能整理文件和文件夹。该要求取代前一轮关于暂不迁移实验与遥操作文件位置的范围限制；此次只调整这些脚本的组织、导入与路径，不改变控制算法。

- [x] 迁移前记录 93 个文件的旧/新路径及 SHA-256，备份 Python 和 Markdown 原文到 `/tmp/dex-functional-reorg-backup`。
- [x] 为新功能目录中的 CLI 写跨工作目录运行测试，并确认旧布局下因文件缺失失败。
- [x] 按 video、offline、rendering、teleoperation、analysis、diagnostics、visualization、experiments、common 迁移脚本，修正 position/video 文件名拼写。
- [x] 将输入视频、历史轨迹和压缩包归入 data，将历史生成结果归入 output。
- [x] 按功能分组 tests；保留四个常用旧视频/渲染路径作为薄兼容入口。
- [x] 更新所有脚本导入和跨目录资源路径，用稳定的 common.paths 定位资源。
- [x] 更新根 README、示例导航、离线指南和迁移清单。
- [x] 逐一核对数据文件哈希，运行回归、跨目录 CLI 和实际视频检查，审查迁移结果。

当前工程含有此前已存在的未提交用户成果，改动继续保留在当前工作区，不切换分支、不自动提交。data 文件按迁移清单移动，内容逐文件校验；不会重建 pickle 或替换视频内容。


## 验证结果

- 93 个文件已迁移到目标位置，45 个数据/媒体文件的 SHA-256 全部与迁移前一致。
- `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python -m pytest tests --ignore=tests/core/test_optimizer.py -q`：104 passed、1 skipped；包括 14 个跨工作目录的 CLI 检查、旧源视频保护与两项参数解析兼容检查。
- `ruff check example tests` 通过；移动的 Python 文件完成格式检查，`git diff --check` 通过。
- 新入口实际检测 6 帧，生成 Gaia `(6,20)` 轨迹与 6 帧、30 FPS 调试 MP4，再以同一份人手关键点生成 OmniHand `(6,16)` 轨迹。
- 分析入口接受旧 pickle 路径并输出 297 帧拇指 TXT/PNG。
- 只读审查确认导入目标、目录深度与数据哈希；三处提前检查旧输入路径的问题已修正并验证。
- 完整优化器矩阵和真实机械手控制未运行；SAPIEN 的 Vulkan 环境限制沿用前一轮已记录的问题。
