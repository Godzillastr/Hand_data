# Hand_data 当前结构的路径检查与修正

当前工作区为 `/home/dx/文档/Hand_Motion`，业务工程位于其 `Hand_data/` 子目录，独立上游工程位于 `hand_embodiment/`，共享环境仍位于工作区 `.venvs/`。

## 已修正

- `config/runtime.json`：capture/display/mimic 解释器改为 `../.venvs/.../bin/python`。
- `modules/common/paths.py`：解释器路径做词法规范化，保留 Python 符号链接；兼容第一次改名与后续嵌套之前的绝对资源路径，不重写独立兄弟项目路径。
- 工作区 `.vscode/settings.json`：CMake 源目录指向 `Hand_data/resources/robots/hands/gaia_hand`。
- 工作区 `.gitignore`：数据、归档、MANO 资源、供应商安装包及依赖清单例外规则匹配 `Hand_data/`；独立 hand_embodiment 继续排除。
- 工作区 README 新增两个项目的导航；业务工程 README、工作流和相关文档按 Hand_data 的实际位置更新。
- 原始数据、历史结果与归档未改写；旧元数据路径在读取时兼容。

## 验证结果

- 路径问题修复前，联合回放因错误定位到 `Hand_data/.venvs/` 而失败；修复后通过真实会话导出两个 PNG。
- 两个新增结构相关失败检查已通过：共享环境定位、两次目录变更的资源解析。
- 共 41 个相关回归测试与 11 个 subtest 通过。
- 9 个工作流入口从 `/tmp` 使用绝对路径调用 `--help` 全部通过。
- 联合采集模拟完成：18 手套帧、15 动捕帧、18 配对，输出只写入 `/tmp/hand-data-path-check/`。
- 原始动捕文件 SHA256 仍为 `5273531d32c3d3904a40473e9b71355c4b070b27bc2c15b1c0c0fcb9fffdaf19`。
- 全程未连接手套、动捕或实体机械手。

## 当前运行示例

```bash
cd /home/dx/文档/Hand_Motion/Hand_data
python3 workflow/display/glove_mocap_replay.py \
  --input data/capture/combined/20261113_221935_549887303
```

新采集结果分别写入本目录的 `output/mocap/`、`output/glove/` 和 `output/combined/`。
