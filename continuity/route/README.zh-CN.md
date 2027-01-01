# iDroid 在小米平板 9 Pro Max 上怎样选择画面传递方式

**截至 2027-01-01（UTC），官方 [v0.15.2](https://github.com/tiann/iDroid/releases/tag/v0.15.2) 已能手动选择 Reader，默认仍是自动。** TeslaZY 为这款平板提出的 macOS 默认设置仍在 [#6338](https://github.com/tiann/iDroid/pull/6338) 审查中。这里比较的是把画面送到 Android 窗口的方式，GPU 驱动选择另见[早期实验](../../idroid/phase2/README.md)。

| 固定源码 | 本机型 macOS 满足完整条件时 | iPadOS、其他机型或降级时 |
| --- | --- | --- |
| [#6056](https://github.com/tiann/iDroid/pull/6056) 的[合并提交](https://github.com/tiann/iDroid/blob/ee27e1bb11ac56e15b1d0dc178301b3812f79c21/gpu/host/gpu-host.cpp#L5996-L6010) | auto | auto |
| [官方 v0.15.2](https://github.com/tiann/iDroid/blob/416b5ad430f1c04372f9f898c2e93a744d14bb53/app/src/dev/idroid/panel/Gpu.java#L265-L273) | auto | auto |
| [#6338 提案](https://github.com/TeslaZY/iDroid/blob/15dae1f757c5991162aa1a9c15cf6adc305ede4d/app/src/dev/idroid/panel/Gpu.java#L108-L112) | reader | auto |
| [TeslaZY 平板分支快照](https://github.com/TeslaZY/iDroid/blob/31e3dabffc3c66d01e780ddb2f755d787cf554b0/app/src/dev/idroid/panel/Gpu.java#L108-L112) | reader | auto |

表中均未手动指定选项。完整条件要求设备代号匹配 `yingtian` 或型号匹配 `M367FC`，忽略大小写，同时使用系统驱动、`Probe.YES`，未启用适配或精简模式。切换到 PanVK、Turnip 或仅限应用的图形模式也会失去这项默认设置。

[auto](https://github.com/tiann/iDroid/blob/416b5ad430f1c04372f9f898c2e93a744d14bb53/gpu/host/gpu-host.cpp#L526-L535) 允许直接交付 Android 硬件缓冲区（AHB），也能回退到 AImageReader。reader 只选后者。调试文件 `gpu-host.args` [每行一个参数，追加到默认值之后](https://github.com/TeslaZY/iDroid/blob/15dae1f757c5991162aa1a9c15cf6adc305ede4d/app/src/dev/idroid/panel/Gpu.java#L274-L284)。重复传入 `--display-route` 时，最后一个合法值生效。含非法值 `ahb` 或缺值时，[解析器](https://github.com/tiann/iDroid/blob/416b5ad430f1c04372f9f898c2e93a744d14bb53/gpu/host/gpu-host.cpp#L6010-L6025)直接返回 2。

## 复现

在仓库根目录运行。需要 Python 3.9+、JDK 21 和 C++17 编译器。加 `--fetch` 会从公开 GitHub API 读取八份固定源码。也可改用 `--sources DIR` 离线读取，每个 `DIR/{pr6056,release,pr6338,tablet}` 子目录各放相应提交的 `Gpu.java` 和 `gpu-host.cpp`。

```sh
python3 -B continuity/route/replay.py --fetch | diff -u continuity/route/result.json -
```

[脚本](replay.py)先核对文件 SHA-256，再从源码提取 Java 判断与参数顺序、C++ 选项解析分支。在临时目录编译运行，以模拟输入代替 Android 环境和文件读取。四个版本各测 12 组条件和 7 组参数，共 [336 项通过](result.json)。没有运行 APK 或系统镜像，无法据此确认平板能启动 macOS、某一帧实际走哪条路或帧率会提高。
