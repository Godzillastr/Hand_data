# 工程整理验证记录

当前验证日期：2026-11-14。

## 独立布局收尾结果

三个旧工程根目录已删除，运行依赖已迁到 third_party、resources、data 与 .venvs。验证在旧目录不可访问的条件下完成：

- 正式九个 workflow 帮助正常；手套独立/联合模拟录制成功。
- 历史真实触觉、动捕和联合记录均成功导出离线预览。
- 现有 MANO 动作几何处理、3帧 Gaia 重定向、2帧 mimic 比较命令成功。
- 迁移后的分环境回归结果：主业务/算法162通过、12跳过；原采集/回放46通过；现有稀疏Gaia10通过；mimic环境22通过。不同环境包含部分重复场景，不累加为独立测试总数。
- 1198个迁移文件校验通过；旧源码归档2013个文件校验通过，Notebook和真实采集记录已保留。工作区没有指向旧目录的失效符号链接。
- 独立审查发现的历史轨迹配置路径问题已修复：只解析内存中的元数据，不改写原始数据。

未连接实际硬件，未执行长时间GPU推理。依用户最新要求，后续不扩展测试体系，维护时只做必要运行检查。

以下为先前目录整理的历史记录，不代表当前操作要求。

以下为工程整理完成时的历史验证记录。随后用户删除了 HaWoR 和 handtest 目录，当前已移除视频提取入口，并将 MANO 文件处理环境改为 dex_retarget；历史十个入口现剩九个。

删除后的针对性验证：算法/路径 8 项、采集/离线展示 7 项通过；当前 9 个 workflow 的外部目录帮助通过。
使用新默认环境实际处理 MANO 动作并导出几何 NPZ 成功，当前代码和配置没有 HaWoR 路径依赖。

## 历史已验证的功能

- 原手套工程 46 项测试通过，涵盖 A5 分包校验、模拟 BLE/SDK 回环通信、退出刷新、时间配对、fmdata、滤波和回放。
- 新 workflow 与离线/算法相关回归 102 项通过、8 项跳过；其中包含本机已有 MANO 模型的 CPU 几何和 Position 求解路径。
- 十个正式 workflow 的帮助均可通过系统 Python 从工程外目录运行，不需要初始化 GPU 或连接设备。
- 以真实旧录制导出三种展示预览并检查布局：触觉/联合为 8838 帧、48.46 秒；fmdata 动捕为 2143 帧、17.85 秒。
- 独立手套模拟录制实际运行，保存 24 帧，动捕与联合配对均为 0；该会话随后成功从触觉离线 workflow 导出 PNG。
- MANO process 使用配置中的 HaWoR 环境处理现有动作 NPZ，成功导出几何 NPZ。
- 重定向 run 实际完成 3 帧 MANO → Gaia 轨迹；compare 实际完成 2 帧 mimic Joint Angle，求解失败状态数为 0。
- 27 个受保护的历史录制/论文文件 SHA256 未变；十篇论文在新目录、旧兼容路径均可读取，文献链接已检查。
- 独立代码审查和修复后的复审通过。

## 历史全库检查边界

扩大到原 dex 全库时，202 项通过、10 项跳过，另有 3 项 Gaia 左手优化器测试失败：工程没有
`offline/gaia_hand_left.yml`、`teleop/gaia_hand_left.yml` 和 `teleop/gaia_hand_left_dexpilot.yml`。
这些原配置/模型目录未在本次迁移中修改。本次没有创建缺失的左手模型或优化配置，相关测试单独列为不支持的资产组合。

显式排除这三个节点后的最终完整受支持测试集：**202 通过、10 跳过、3 排除，另有 2 个子测试通过**，退出码 0。
加上独立的手套工程 46 项，合计 248 项通过。跳过项为可选运行环境或 GPU 渲染等未满足启用条件的测试。

旧 `vector_retargeting` 路径的四个命令包装已补齐。使用真实目录而非目录符号链接，以保留旧资源迁移查询键；
历史视频路径解析及源文件覆盖保护的回归测试已经通过。

当时使用的检查命令（旧路径已归档，不能作为当前命令直接执行）：

```bash
MPLCONFIGDIR=/tmp/hand-matplotlib \
  hdx_tactile_glove-main/.venv-linux/bin/python -m unittest discover \
  -s hdx_tactile_glove-main/tests -v

MANO_MODEL_PATH="$PWD/dex-retargeting/output/mano_demo/MANO_RIGHT.npz" \
MPLCONFIGDIR=/tmp/hand-matplotlib PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 \
PYTHONPATH=.:dex-retargeting \
  /home/dx/anaconda3/envs/dex_retarget/bin/python -m pytest \
  tests dex-retargeting/tests -q
```

首条测试中的 ZeroMQ 回环端口需要允许本机网络。第二条为完整检查，会包含上述三个资产缺失失败；
若只检查现有受支持配置，可显式排除以下 pytest 节点（原 dex 配置将 rootdir 设置在子工程，节点从 `tests/core/` 开始）：

```text
tests/core/test_optimizer.py::TestOptimizer::test_position_optimizer[HandType.left-RobotName.gaia]
tests/core/test_optimizer.py::TestOptimizer::test_vector_optimizer[HandType.left-RobotName.gaia]
tests/core/test_optimizer.py::TestOptimizer::test_dexpilot_optimizer[HandType.left-RobotName.gaia]
```

## 输出与未验证范围

真实录制预览位于根 `output/previews/{mocap,tactile,combined}/`；模拟录制和 CPU 验证结果位于 `output/validation/`。
模拟记录明确标记 `mode=demo`，不与真实记录混淆。

没有连接真实蓝牙手套或 FZMotion 采集设备，没有执行 HaWoR 视频的长时间 GPU 推理，也没有运行机械手。
HaWoR 原生输出到标准 MANO 动作的转换不属于本次实现。
