# 工作流导航

从 Hand_data 根目录执行 `python3 workflow/<分组>/<入口>.py --help` 查看参数。每个入口也支持绝对路径运行；
已有环境通过 [runtime 配置](../config/runtime.json) 选择，入口 `--python` 可临时覆盖。

| 流程 | 使用说明 | 输入 → 输出 |
| --- | --- | --- |
| 数据采集 | [capture](capture/README.md) | 设备流 → 原始 JSONL、metadata；联合采集另有 paired JSONL/CSV |
| MANO 动作处理 | [mano](mano/README.md) | 已有的动作 NPZ → 几何 NPZ |
| 重定向算法 | [retargeting](retargeting/README.md) | 已有 MANO 或关键点 → 机器人轨迹/算法比较结果 |
| 离线展示 | [display](display/README.md) | 已录制文件 → 交互回放窗口或 PNG |
| 图片身体关键点标注 | [vision](vision/README.md) | 单张图片 → 带 33 点骨架的图片 |

两条数据链分别是：

```text
动捕/手套 → 单独或联合采集 → 原始/配对记录 → 三种离线展示
已有标准 MANO 动作或人手关键点 → 重定向 → 机器人轨迹/可选离线渲染
```

HaWoR 后端与原视频提取入口已移除，现有 MANO 文件处理不受影响。图片标注只处理单张静态图片，
是独立工具，不恢复已删除的视频动作提取链路。参考文献与工程实际接入情况见
[文献索引](../reference/README.md)，文件迁移见 [对照表](../docs/migration.md)。
