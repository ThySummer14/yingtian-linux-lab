# 引用的开源代码

[present.py](present.py) 原样取自 [TeslaZY/iDroid 的 gpu/perf/present.py](https://github.com/TeslaZY/iDroid/blob/31e3dabffc3c66d01e780ddb2f755d787cf554b0/gpu/perf/present.py)。保留原项目的 GPL-3.0-or-later 许可标记。[许可正文](../LICENSE)。

SHA-256 为 `d8afdbe864ab506bdbf6e70fbfbdc5fa450f52187d23327bc03cb0d510128622`。本地工具只调用它解析 SurfaceFlinger 时间戳。作者私有的 S7R 抓取记录未随代码发布。

## 可离线重放的 Java 方法

[jvm/base/Gpu.java](jvm/base/Gpu.java) 和 [jvm/t15/Gpu.java](jvm/t15/Gpu.java) 分别由 [官方提交](https://github.com/tiann/iDroid/tree/666fa2a1caaedbe0404ad2f207abed73b1f880b3/app/src/dev/idroid/panel) 和 [平板提交](https://github.com/TeslaZY/iDroid/tree/31e3dabffc3c66d01e780ddb2f755d787cf554b0/app/src/dev/idroid/panel) 的 `Gpu.java`、`Device.java`、`DeviceTier.java` 提取。2027-01-01 使用 [replay_matrix.py](../replay_matrix.py) 保留决策方法体，简化相邻类型和资源声明以脱离 Android 框架编译。完整应用类和轻量复算使用同一 [DriverMatrix](../DriverMatrix.java) 输入。上游文件哈希随脚本固定，可用 `--check-sources` 对照。

Copyright (C) 2026 the iDroid authors. GPL-3.0-or-later. [Upstream notices](https://github.com/tiann/iDroid/blob/666fa2a1caaedbe0404ad2f207abed73b1f880b3/README.md#license). Names and trademarks belong to their respective owners. This lab is independent.
