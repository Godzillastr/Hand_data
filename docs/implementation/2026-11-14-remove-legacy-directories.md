# 移除旧工程目录实施计划

用户明确要求完成依赖迁移并删除 HandSDK、hdx_tactile_glove-main、dex-retargeting 三个旧目录。

## 已确定的设计

- 原算法核心迁到 `third_party/dex_retargeting`，mimic 上游迁到 `third_party/mimic_retargeter_lab`，保留许可证和版本信息。
- 协议/SDK 资源迁到 `resources/sdk`，机器人资产迁到 `resources/robots`，MANO 模型迁到 `resources/mano`。
- 真实采集数据迁到 `data/capture/combined`、动捕 fmdata 到 `data/mocap`；原 dex 输入到 `data/retargeting`。
- Notebook 迁到 `notebooks/hand_test.ipynb`；历史输出归到 `output/archive/dex`、`output/archive/hdx`。
- 两个工程内虚拟环境迁到 `.venvs/capture` 和 `.venvs/mimic`；修复激活脚本和入口 shebang，并保留 Python 符号链接。
- 移除业务代码对旧 `example` 命名空间和旧路径的依赖，保留必要渲染/检测实现到统一模块。
- 保留旧源代码、文档和嵌套 Git 工作状态的压缩归档 `archives/legacy_sources_20261114.tar.gz`，不把旧目录简单改名后继续依赖。
- 显式记录迁移映射和 SHA256。先移出三个目录使旧路径不存在，再验证；成功后删除旧目录残余（残余先归档，避免丢失用户文件）。
- 不恢复已删除的 HaWoR/handtest，不执行真实硬件或长 GPU 推理，不提交用户修改。

## Task 1: 资源与公共路径

- [x] 保存清单与迁移哈希；迁移 SDK、数据、资产、依赖、环境和 Notebook。
- [x] 更新 runtime 配置、公共路径常量及历史资源解析，支持旧 metadata 中的路径映射。
- [x] 首先测试新 SDK/模型/环境/输入资源存在且不含旧路径，再修改实现。

## Task 2: 算法脱离旧工程

- [x] 将 renderer/detector 业务实现迁到统一模块，核心库到 third_party。
- [x] 去除 modules/workflow 中旧目录和 `example.*` 导入，使用公共资源常量。
- [x] 数值、路径、CLI、短序列 MANO/Position/mimic 验证。

## Task 3: 采集展示、文档与测试

- [x] 去除采集/回放对旧路径的依赖；默认查找迁移后的采集目录。
- [x] 把旧 SDK 的有效协议、采集、回放、滤波测试迁到统一 tests，更新导入。
- [x] 更新 README、workflow、文献索引与 ignore；保留历史文档清晰标注为归档。

## Task 4: 删除与验收

- [x] 未迁移源文件/嵌套Git快照压缩归档，旧根目录移出工作区后独立验证。
- [x] 所有受保护文件校验一致，依赖/符号链接没有指向旧目录。
- [x] 正式 workflow 帮助、模拟独立/联合录制、真实三种离线预览、MANO/重定向短序列均通过。
- [x] 独立审查后完成旧目录移除，记录新数据可视化命令与限制。

## 完成记录

三个旧根目录及临时残余已移除；资源、数据、Notebook、有效环境独立保留。原源代码与嵌套Git状态归档在 archives/legacy_sources_20261114.tar.gz。当前数据位置与命令见根README。用户要求避免过度工程化，收尾后不再扩展测试体系或额外抽象。
