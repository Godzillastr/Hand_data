# 工程整理实施计划

后续变更：用户已删除 Hawor-project 与 handtest；原 HaWoR 视频提取入口和运行路径依赖同步移除。下文保留最初实施方案的历史记录。

用户已确认：统一业务模块；保留 SDK/第三方/环境/权重/历史数据；workflow 包含可运行脚本和说明；三个展示只读离线数据；联合展示沿用小球与触觉；MANO 仅整理现有流程；Hand/reference 集中已有十篇论文并逐篇说明。

## Global Constraints

- 工程根目录 `/home/dx/文档/Hand_Motion/Hand_data`，统一 Python 命名空间 `modules`、运行入口 `workflow`。
- 旧入口保留兼容包装，不覆盖已有未提交修改；数据不改写。
- `modules/common/paths.py` 提供 `ROOT`、`HDX_ROOT`、`DEX_ROOT`、`HAWOR_ROOT`、`OUTPUT_ROOT`、`load_runtime()`、`runtime_python(name)`；路径以根目录为基准，解释器不解析符号链接。
- 独立采集不启动另一路设备。保留原 JSONL/CSV/NPZ 格式和原时间戳。
- 三个正式展示无实时连接；新入口 `--input`，支持播放暂停、定位、倍速和静态预览。
- workflow 可直接执行及 `python -m` 执行；帮助不要求加载 GPU 或硬件依赖。
- 不新增 MANO 格式转换，不修改重定向算法目标函数。

## Task 1: 算法与 MANO

迁移自写 retargeting 适配、MANO 处理和轨迹 I/O 到对应 modules；底层库留原位。旧脚本兼容。创建 workflow/mano、workflow/retargeting 入口和 README。使用公共路径层，从独立环境调用原 HaWoR 流程。测迁移数值/导入和旧 CLI；不执行硬件命令。

## Task 2: 采集与离线展示

将 BLE 协议/接收、FZMotion 接收、通用会话录制/配对拆入 modules；独立动捕、独立手套、联合采集 workflow。迁移 fmdata 读取/滤波和离线图表，增加仅触觉和仅动捕 JSONL 展示。保留旧入口。先写独立采集与离线读取/图表测试并观察缺失功能失败，再实现。回归原 46 项测试。

## Task 3: 参考文献

将已有十篇 PDF 移到根 reference，按 MANO与动作数据集、重定向算法分类，校验 SHA256 不变；旧位置保留迁移索引与兼容链接，修复工程文档引用。README 每篇列标题年份、问题、方法、输入输出、工程关联/接入状态、本地和来源链接。核对本地原文，不下载新文献。

## Task 4: 集成与验收

根 README、workflow 分组使用说明、模块依赖说明和迁移映射表；runtime 配置区分现有环境，输出分组到 output。真实历史数据只读验证与 PNG 布局检查；所有新旧入口帮助、针对性算法回归、已有 46 项测试、数据与论文哈希、独立审查。记录无真实硬件/GPU长推理验证的限制。

## 执行记录

- 原目录无顶层提交且子工程脏，按用户已授权的当前工作区原地实施；不创建不含现有文件的空 worktree，不提交/推送用户历史变更。
- 基线清单：`/tmp/hand-engineering-reorganization/baseline.json`。
- 全部四项任务完成。原手套46项测试通过；根业务层与原dex受支持全库202项通过、10项跳过、3个缺Gaia左手资产的节点显式排除。最终独立审查通过，27个历史数据/论文文件哈希一致。详细命令与限制见 `docs/validation.md`。
