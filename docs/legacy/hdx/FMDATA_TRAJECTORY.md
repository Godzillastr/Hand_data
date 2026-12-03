# fmdata 小球三维编号回放

`examples/fmdata_trajectory.py` 直接读取已有 `.fmdata` 录制文件，在本机浏览器的
三维坐标图中回放。仅显示**当前帧的小球**，在每个小球旁标注 **1、2、3……**，不画运动轨迹。
使用文件中的逐帧时间戳播放，不假定每两帧的间隔完全相同。离线回放不需要启动 FZMotion、
连接相机或手套。

## 运行

在工程根目录的 PowerShell 运行：

```powershell
& .\.venv\python.exe examples/fmdata_trajectory.py
```

默认读取 `main()` 中 `fmdata_path` 指定的文件。
可直接修改脚本 `main()` 开头的 `fmdata_path`，设置要绘制的完整文件路径；
Windows 路径字符串前保留 `r`。命令行指定文件时，优先使用命令行路径。
也可以显式指定文件：

```powershell
& .\.venv\python.exe examples/fmdata_trajectory.py "动捕数据\Data 2026-11-11 21-43-31.fmdata"
```

默认使用浏览器 Canvas 直接绘制：坐标一次载入浏览器，播放时不再逐帧传输 PNG 图片。
目标刷新率为 60 帧/秒，实际受浏览器、显示器及设备性能影响；源录制仍为原采样率，
绘图按播放时间选择当前帧，不影响 CSV 中的原始数据。
浏览器会显示图形；若未自动打开，访问终端输出的本机地址。
可旋转三维视角、点击“暂停/播放”、拖动时间滑块定位。拖动滑块会暂停，点击播放继续。
播放至结尾自动暂停，再点击播放从头开始。终端按 Ctrl+C 退出。
拖动三维区域旋转、滚轮缩放、空格暂停/继续，“视角复位”恢复初始视角。
右下角显示绘制耗时及播放时的绘图帧率。
程序只监听 `127.0.0.1`，自动选择空闲端口；浏览器回放不依赖 Qt、Matplotlib 或互联网。
`examples/fmdata_viewer.html` 是配套页面，请与 Python 脚本放在同一目录。

可用 `--processed 路径/processed.npz` 回放滤波结果，固定编号与原录制保持一致。
点属性及滤波设置详见 [处理说明](FMDATA_PROCESSING.md)。

其他用法：

```powershell
# 从第 8 秒开始，显示当前帧小球，然后继续播放
& .\.venv\python.exe examples/fmdata_trajectory.py --start 8

# 仅显示指定 ID 的小球
& .\.venv\python.exe examples/fmdata_trajectory.py --markers 604836 606845

# 半速播放
& .\.venv\python.exe examples/fmdata_trajectory.py --speed 0.5

# 将目标绘图刷新率限制为 30 帧/秒
& .\.venv\python.exe examples/fmdata_trajectory.py --refresh-hz 30

# 只输出浏览器地址，不自动打开
& .\.venv\python.exe examples/fmdata_trajectory.py --no-browser

# 如需原来的 Matplotlib 图表
& .\.venv\python.exe examples/fmdata_trajectory.py --renderer matplotlib --refresh-hz 25

# 查看文件信息，不打开图形
& .\.venv\python.exe examples/fmdata_trajectory.py --inspect

# 导出全部散点坐标，不打开图形；已有同名 CSV 时会报错，避免覆盖
& .\.venv\python.exe examples/fmdata_trajectory.py --inspect --export-csv artifacts/fmdata_markers.csv

# 保存第 8 秒的小球编号截图
& .\.venv\python.exe examples/fmdata_trajectory.py --start 8 --snapshot artifacts/fmdata_numbered.png
```

## 已读取的实际数据

| 文件时间 | 帧数 | 标称帧率 | 首尾帧时间差 | 单帧散点数 | 整段出现过的 ID 数 |
| --- | --- | --- | --- | --- | --- |
| 2026-11-11 21-43-31 | 2143 | 120 Hz | 17.851623 s | 3–21 | 122 |
| 2026-11-11 21-40-01 | 7143 | 120 Hz | 59.520921 s | 14–25 | 410 |

文件头明确记录单位为 `mm`、空间为 `World`。
整段 ID 数量不等于同时存在的小球数量；遮挡或重新识别可能使同一物体获得不同 ID。
程序保留原始 ID，不自动把不同 ID 拼接成同一个球。当前帧没有该球时，同时隐藏其
小球和文字，不用旧坐标作为当前位置。

图中编号与**原始 ID 固定绑定**，右侧列出当前可见点的“编号 → 原始 ID”。
首次编号以录制首帧的原始 ID 从小到大为 1～N；后续第一次出现的新 ID，按出现帧顺序
继续分配新编号，同帧新 ID 按原始 ID 排序。整份文件载入时一次确定，不受播放起点、
跳转顺序、筛选或字典顺序影响；同一文件重复运行保持一致。
小球消失时只隐藏小球和文字，编号保留；相同 ID 再出现时恢复原编号。
新 ID 不占用缺失小球的编号，所以当前可见编号可能有空缺，也可能超过单帧小球数量。
如果动捕软件给同一颗物理小球分配了新 ID，程序会将其视为新编号；仅靠原始 ID 无法
确认它与此前某个球是同一物体，不自动合并。
原始 CSV 导出仍使用文件 ID，`--markers` 也按原始 ID 筛选。

坐标轴使用文件中的原始 X、Y、Z，不猜测哪一个轴代表物理竖直方向，不换算单位。
图形坐标范围按所选小球整段记录固定，避免播放时视角反复缩放；图中仅包含当前帧。
也可使用 `--markers` 排除不关注的静止点。

## 解析格式与边界

这是依据用户提供的两份文件逐帧核验得到的读取器，不是厂商公开的通用格式规范。
目前严格支持 `V100R001C01B024 / Motar-3.1.0.1`：

1. 顶层数据块为小端 `uint32 长度 + 数据`，最后为逐帧 `uint64` 文件偏移表及帧数。
2. 文件头包含版本、录制名称、时间、空间、单位、帧数和标称帧率。
3. 已验证的逐帧块在偏移 0 记录帧号，偏移 12 记录微秒时间戳，偏移 46 记录散点数。
4. 散点包含原始 ID、float32 XYZ、未解释的附加字段、名称和相机观测关联。
5. 后续相机二维观测及刚体数据块只检查结构和边界，不作为散点 XYZ 绘制。

两个文件共 **9286 帧、182613 个散点观测** 已完成帧索引、序号、时间戳递增、完整
数据块边界及坐标有限性校验。未知版本、截断文件或不兼容数据块会明确报错，避免
把任意浮点字节猜成坐标。这里显示的是明确存储的散点三维坐标，不从刚体模板推算球位置。

CSV 每个观测占一行，包含 `frame,time_s,stored_timestamp_us,marker_id,marker_name,x,y,z,unit`。
`time_s` 相对于首帧；播放依赖文件内的时间戳。文件绝对时间戳的采样/曝光含义
尚未通过厂商文档确认，不应用于声称硬件级同步。

## 检查

```powershell
& .\.venv\python.exe -m unittest discover -s tests -p test_fmdata_trajectory.py -v
```

截图仍使用 Matplotlib 输出静态 PNG，不启用浏览器服务。

测试覆盖两份完整文件、浏览器二进制坐标与原始帧一致、本机 HTTP 页面及数据传输、
当前帧坐标筛选、遮挡与新 ID 下编号固定、重复运行与筛选一致、
缺失点隐藏、跳转时间后的图形、CSV 完整导出，
以及截断、错误版本和错误帧索引表的拒绝。
