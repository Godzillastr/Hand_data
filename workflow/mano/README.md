# MANO 动作文件处理

当前处理已有的标准 MANO 动作 NPZ，使用配置中的 `mano` 解释器（默认 dex_retarget 环境）：

```bash
python3 workflow/mano/process.py \
  --input-path data/mano/interhand_sample.npz \
  --mano-model-path resources/mano/MANO_RIGHT.npz
```

默认导出 `output/mano/mano_geometry.npz`；`--output-path` 可指定其他位置，`--python` 可覆盖解释器。
输入格式和算法说明见 [算法文档](../../docs/algorithms.md)。

用户已删除 HaWoR 工程，原 `extract.py` 视频提取入口同步移除。当前不提供从视频生成 MANO 动作的后端，已有 MANO 文件仍可处理和重定向。
