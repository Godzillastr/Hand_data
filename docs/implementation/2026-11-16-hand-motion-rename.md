# 工程迁移到 Hand_Motion

> 本文记录第一次目录改名。随后业务工程移入 `Hand_data/`；当前结构和验证结果见 [Hand_data 路径修正](2026-11-16-hand-data-paths.md)。

2026-11-16 按用户要求，将原 `Hand` 工程内容迁入 `/home/dx/文档/Hand_Motion`。目标目录原有独立的 `hand_embodiment/` 仓库，保留其内容和 Git 状态；根 Git 忽略该独立仓库。

## 路径更新

- 根 README 的目录名、`cd` 命令与工作流文档更新为新根目录。
- 活跃及历史文档中的工程绝对路径前缀已更新。
- `.venvs/capture`、`.venvs/mimic` 的激活脚本、命令行入口和环境配置更新到新路径；Python 解释器符号链接保留原语义。
- 当次迁移时 VS Code 的 CMake 源目录改为 `${workspaceFolder}/resources/robots/hands/gaia_hand`（后续随 Hand_data 调整，见上方链接），对应现有 CMake 工程。
- 资源读取器兼容历史结果中原工程根目录的绝对路径；不改写原始数据、归档、历史结果和迁移清单。
- 原工程 Git 索引保持原字节内容；本次没有提交或重置已有修改。

## 验证

- 25 个根目录项使用同文件系统重命名迁移，迁移后 inode 保持一致，旧目录已移除。
- 原始动捕 JSONL、联合配对 JSONL、归档清单和 Git 索引在迁移前后 SHA256 相同。
- 9 个采集、展示、MANO 和重定向入口在 `/tmp` 通过绝对路径执行 `--help` 成功。
- 两个虚拟环境的 Python 前缀和 pip 路径均指向新根目录。
- 资源/环境、采集模式隔离、离线展示、联合回放与 Gaia 数值回归：29 passed，11 subtests passed。
- 联合采集模拟验证完成：24 手套帧、20 动捕帧、24 配对；明确为 demo，输出仅写入 `/tmp/hand-motion-check/`。
- 原有联合会话通过新入口导出离线 PNG 到 `/tmp/hand-motion-check/combined/`；没有连接硬件。

## 后续运行

```bash
cd /home/dx/文档/Hand_Motion/Hand_data
python3 workflow/display/glove_mocap_replay.py \
  --input data/capture/combined/20261113_221935_549887303
```

VS Code 需要重新打开 `Hand_Motion` 文件夹；已经打开的终端应先 `cd` 到新目录。相对输入输出位置不变，新数据仍保存在根目录下的 `output/`。
