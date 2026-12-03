# fmdata 点属性与离线滤波

入口：`examples/fmdata_processing.py`。使用 NumPy 和 Python 标准库，无需增加依赖。
原 `.fmdata` 只读；输出 NPZ、CSV、报告和配置副本，不写回厂商二进制格式。

## 已生成的文件

- `config/fmdata_markers.json`：对应 `Data 2026-11-11 21-40-01.fmdata` 的完整点属性模板。
- `config/fmdata_markers.markers.csv`：固定编号、原始 ID、首次/末次出现时间、观测数和首次坐标。
- `artifacts/fmdata_filtered_initial/`：在所有属性仍为 `unknown` 时运行的通用滤波初稿。

这些文件没有自动判断哪个编号属于哪个手指。图中编号是数据身份，不是解剖学编号。

## 指定哪些点是指尖、腕部、手背

先运行原始回放，在暂停状态观察固定编号：

```powershell
& .\.venv\python.exe examples/fmdata_trajectory.py
```

打开 `config/fmdata_markers.json`，在 `markers` 中找到对应固定编号，例如搜索 `"4":`。
保留 `marker_id` 的原值，填写以下字段：

| 字段 | 作用 | 可填写的值 |
| --- | --- | --- |
| `label` | 自定义显示名称 | 如 `食指指尖`、`腕部桡侧`、`手背中部` |
| `role` | 部位/用途 | `fingertip` 指尖，`wrist` 腕部，`hand_back` 手背，`finger_segment` 指骨段，`reference` 环境参考点，`unknown` 未确定 |
| `finger` | 所属手指 | `thumb` 拇指，`index` 食指，`middle` 中指，`ring` 无名指，`little` 小指；不适用填 `null` |
| `segment` | 所在指骨段 | `distal` 远节，`middle` 中节，`proximal` 近节，`metacarpal` 掌骨；不确定填 `null` |
| `process` | 是否滤波该点 | `true` 滤波；`false` 原样保留坐标和缺失，不是隐藏该点 |

**仅作填写格式示例：假如你确认 4 号是食指指尖**，可以把其条目改为：

```json
"4": {
  "marker_id": 535717,
  "label": "食指指尖",
  "role": "fingertip",
  "finger": "index",
  "segment": "distal",
  "process": true
}
```

这不是对 4 号实际位置的判断。上面的原始 ID 仅对应当前模板，其他文件要保留其自身原值。
腕部点填 `role: "wrist"`，手背点填 `role: "hand_back"`，二者的 `finger` 和 `segment` 一般填 `null`。
不用标完所有轨迹才能运行，未确认的点保留 `unknown`，继续使用通用参数。
JSON 中不要添加注释，布尔值使用小写 `true`/`false`。

配置绑定录制文件 SHA256，并核对每个固定编号对应的原始 ID。换录制文件时必须重新生成模板。
同一物理球若被 FZMotion 分配了新 ID，会保留为独立的新编号，也需要独立确认属性；
软件不会仅凭距离近就把两个 ID 合并。

## 运行处理与回放

编辑配置后，处理到一个新的目录：

```powershell
& .\.venv\python.exe examples/fmdata_processing.py --config config/fmdata_markers.json --output artifacts/fmdata_filtered_v2
```

回放这次处理后的坐标，仍显示固定编号，右侧同时显示已填写的名称：

```powershell
& .\.venv\python.exe examples/fmdata_trajectory.py --processed artifacts/fmdata_filtered_v2/processed.npz
```

已经生成的初稿也可以直接查看：

```powershell
& .\.venv\python.exe examples/fmdata_trajectory.py --processed artifacts/fmdata_filtered_initial/processed.npz
```

每次输出使用新目录，避免覆盖旧结果；不指定 `--output` 时会自动创建带时间的目录。
处理程序 `main()` 开头的 `fmdata_path` 是默认输入路径，也可以显式指定另一份文件：

```powershell
# 为另一份录制生成独立配置
& .\.venv\python.exe examples/fmdata_processing.py "动捕数据\Data 2026-11-11 21-43-31.fmdata" --init-config config/markers_214331.json

# 编辑其属性后再处理
& .\.venv\python.exe examples/fmdata_processing.py "动捕数据\Data 2026-11-11 21-43-31.fmdata" --config config/markers_214331.json --output artifacts/filtered_214331
```

不要手动修改配置的 SHA256 来套用其他录制。

## 算法与参数

1. **分原始 ID 处理**，使用文件内的真实帧时间戳，缺失数据不填 0。
2. **孤立跳点检测**：一个观测必须同时偏离相邻点时间插值、具有较高的进出速度、并表现为明显反向折返，才标记剔除。偏离门限结合最小毫米值和轨迹残差的中位数/MAD。持续快速移动不会仅因速度大就被删除。连续串点、持续漂移和 ID 交换不保证能检出。
3. **短缺失插值**：只在同一 ID 的两个有效端点之间补点，要求端点总时间间隔和平均速度通过门限。默认端点间隔不超过 0.05 秒；不外推起止端，不跨 ID 补点，不跨较长缺失。
4. **自适应平滑**：使用基于平滑速度的 One Euro 形式低通，XYZ 共用一个截止频率。慢时去抖，快时提高跟随能力。默认前向后向各一次，适合离线回放，会利用未来样本；不声称严格零相位。未补好的缺失处重新分段，避免把两段动作平滑相连。
5. **可选刚性组检查**：仅对明确配置的组检查两两距离变化，输出 `geometry_suspect` 标记；不强制移动坐标，也不拟合尚未标定的关节中心。

`filters` 是全局参数，`role_overrides` 会覆盖对应角色的参数：

| 参数 | 初始值 | 单位/含义 |
| --- | --- | --- |
| `max_spike_speed_mm_s` | 2500 | 跳点候选的进出速度门限，mm/s；不是人体统一速度上限 |
| `min_spike_deviation_mm` | 8 | 跳点最小偏离，mm；另结合 MAD |
| `mad_multiplier` | 6 | 稳健统计门限倍数 |
| `max_gap_s` | 0.05 | 补点两端总时间间隔，秒；0 表示不补 |
| `max_gap_speed_mm_s` | 1500 | 插值两端平均速度上限，mm/s |
| `min_cutoff_hz` | 6 | 慢速时的平滑截止频率，Hz；越低越平滑 |
| `beta` | 0.02 | 截止频率随速度增加的系数，Hz/(mm/s) |
| `derivative_cutoff_hz` | 1 | 速度估计的平滑截止频率，Hz |
| `bidirectional` | true | 离线双向平滑；false 为单向 |

角色初始参数：指尖 8 Hz/0.025，腕部和手背 4 Hz/0.015，参考点 2 Hz/0。
`finger` 和 `segment` 用于标注与导出；目前不据此强制某个关节角度或骨长。
这些是可调整的初始工程参数，并未经你的动作任务做精度标定。

只有确认一组球位于同一近似刚性区域后，才在 `rigid_groups` 增加例如：

```json
"rigid_groups": [
  {"name": "已确认的手背点组", "numbers": [15, 12, 5], "tolerance_mm": 5}
]
```

上面同样仅是配置格式示例。组内点不能随意跨越会弯曲的关节；手背及手套变形也需要留出容差。
检查基准是整段共同可见时距离的中位数，不是已知解剖骨长；异常占多数时可能无法识别，
所以该检查只提供质量提示。它不会在图中重新添加连线。

## 结果如何审查

- `processed.npz`：安全加载的 NumPy 数组，保留原始坐标、处理坐标、状态、帧号、时间戳、固定编号和属性，回放不需要重读原 fmdata。
- `coordinates.csv`：每个原始观测或补出的观测一行，包含原始 XYZ 与处理后 XYZ。不可用坐标为空白。
- `report.json`：各点观测数、剔除数、补点数、未补缺失数、坐标修正中位数/P95、刚性组检查结果。修正幅度不等于真实精度提高。
- `marker_config.json`：本次使用的完整配置副本，便于复现。

CSV 标记：`observed` 原来可见；`rejected` 被判为跳点；`interpolated` 此行坐标由插值得到；
`smoothed` 有效坐标参与了平滑流程（不保证数值一定改变）；`geometry_suspect` 几何检查可疑。
同一行可同时为 `observed=1,rejected=1,interpolated=1`，表示原始坏点被补值替代。
完整无观测也未补的缺失帧保留在 NPZ 中，不逐行输出 CSV；它们在回放中不显示。

建议先对比原始/处理后回放和报告，再调整参数。当前没有使用触觉 ADC 判断接触，也没有给未知布点强加手指模型。

检查：

```powershell
& .\.venv\python.exe -m unittest discover -s tests -p "test_fmdata*.py" -v
```
