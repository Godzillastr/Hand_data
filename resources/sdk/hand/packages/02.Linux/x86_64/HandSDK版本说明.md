# HandSDK版本说明

| 版本号 | 更新内容 | 更新日期 |
| :----- | -------- | -------- |
| v1.0.0 |          |          |
| v1.1.0 |          |          |
| v1.1.1 |          |          |





# Wheel 文件名格式说明

以`handsdk-1.1.1-cp311-cp311-manylinux_2_35_x86_64.whl`举例，它是一个 **Python Wheel（二进制安装包）**，其命名遵循 PyPI 的标准格式：

```
{包名}-{版本}-{Python标签}-{ABI标签}-{平台标签}.whl
```

| 字段                     | 值                      | 含义                                                         |
| ------------------------ | ----------------------- | ------------------------------------------------------------ |
| 包名 (distribution)      | `handsdk`               | Python 包名称，安装后就是 `import handsdk`                   |
| 版本 (version)           | `1.1.1`                 | SDK 的版本号                                                 |
| Python 标签 (python tag) | `cp311`                 | 只能用于 **CPython 3.11**                                    |
| ABI 标签 (ABI tag)       | `cp311`                 | 与 **CPython 3.11 ABI（二进制接口）**兼容，说明里面包含编译后的 C/C++ 扩展，而不是纯 Python |
| 平台标签 (platform tag)  | `manylinux_2_35_x86_64` | Linux 平台，要求 glibc ≥ 2.35，CPU 为 x86_64（64 位 Intel/AMD） |
| 扩展名                   | `.whl`                  | Wheel 二进制安装包，可直接 `pip install` 安装，无需重新编译。([Python 打包用户指南](https://packaging.python.org/en/latest/specifications/platform-compatibility-tags/?highlight=manylinux&utm_source=chatgpt.com)) |

## 各ubuntu的glibc版本要求

Ubuntu 各 LTS 版本默认对应的 glibc（GNU C Library）版本如下：

| Ubuntu 版本               | 发布年份 | 默认 glibc 版本 | 对应 manylinux |
| ------------------------- | -------- | --------------- | -------------- |
| Ubuntu 18.04 LTS (Bionic) | 2018     | **2.27**        | manylinux_2_27 |
| Ubuntu 20.04 LTS (Focal)  | 2020     | **2.31**        | manylinux_2_31 |
| Ubuntu 22.04 LTS (Jammy)  | 2022     | **2.35**        | manylinux_2_35 |
| Ubuntu 24.04 LTS (Noble)  | 2024     | **2.39**        | manylinux_2_39 |

