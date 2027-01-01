# 把 Vulkan 扫描记录与 iDroid 的渲染要求对照

一份安卓扫描记录能帮助排除一部分问题。它无法证明苹果桌面能正常显示，也无法判断帧率或 HXNU 是否能启动。本工具只核对 [iDroid v0.15.2 的直接 Vulkan 路径](https://github.com/tiann/iDroid/blob/416b5ad430f1c04372f9f898c2e93a744d14bb53/gpu/README.md#L51-L70)，应用还可能另选驱动、适配层或 CPU。

## 已有文件怎么用

从仓库根目录运行，替换为手头已有的文件。两种输入任选其一。

```sh
python3 -B -m continuity.vulkan --scan .work/first-scan/device.json
python3 -B -m continuity.vulkan --vkjson .work/vkjson.json --json
```

- `--scan` 复用[部署助手](../deploy/plan.py)的文件检查。它保留的 GPU 字段里有两项能直接对照此处的要求，即 `shaderInt64` 和 `maxComputeWorkGroupInvocations`。`remainingVkJsonFields` 表示缺少其余读数。命中某个驱动修正规则不能代替这些信息。
- `--vkjson` 接受已保存的 `cmd gpu vkjson` 原始 JSON，最大 4 MiB，按[安卓物理设备记录](https://android.googlesource.com/platform/frameworks/native/+/refs/heads/main/vulkan/vkjson/vkjson.cc#1187)逐一核对，不合并不同设备的能力。原文件可能含设备标识，请留在本地。
- 以上两种[文件模式](vulkan.py)不联网、不启动 ADB、不改文件。输出省略设备名称、驱动标识、UUID 和原文。`--json` 展开完整字段分类。退出码 `0` 表示报告生成成功，`2` 表示输入不可用。

## 有平板时可以直接读

在电脑上已有可用的 ADB，且已授权这台平板时，从仓库根目录执行 `python3 -B -m continuity.vulkan --device`。如果同时连接多台设备，先用 `python3 -m deploy devices` 取得临时编号，再加 `--transport 3`，把 `3` 换成对应编号。

只有 `--device` 模式连接 ADB。程序确认 ARM64 Xiaomi `yingtian` 和连接编号，读取 `cmd gpu vkjson` 后再次确认连接，在内存中核对，输出与文件模式相同的分类。它不安装软件、不需要 root，不写入设备或保存原始报告。连接中断时请重新选择设备。命令行加 `--json` 可列出全部判定。实机尚待验证。

## 如何判断

先看 `below` 中有没有明确低于常规要求的项目。`relaxed` 只标出其中能由 `small` 模式放宽的项目。`unknown` 表示缺失、格式不支持或边界条件无法确认。`conflict` 表示同一设备对同一能力给出相反的读数，需独立复查。`observed` 只列与所查要求相符的声明，不计入缺失或矛盾项。

对 [O3 平板公开报告 #5241](https://github.com/tiann/iDroid/issues/5241) 的 `vkjson-xring-o3.json`，本次核对得到 79 项有符合要求的读数，3 项冲突。`shaderInt8`、`bresenhamLines`、`shaderDrawParameters` 在核心、扩展或兼容字段间返回相反的值。没有明确不符的项目，也不能挑一个冲突值当结论。可用[独立查询探针](features/README.zh-CN.md)在同一系统和驱动上分别复核。安卓系统驱动的报告也不一定对应应用最后选中的驱动。

复核时只在内存中读取附件里的这一份 Vulkan 数据，SHA-256 为 `d66a63a71884d9709d7d4c5a12dccfe5cfbe9d58355172a77343f099dcfe0240`。没有保存原始日志。

在 mini 的 ARM64 安卓模拟器上，`host` 和 `lavapipe` 两份报告都没有显示下表中的明确阻断。`swiftshader` 报告有 10 项不满足常规要求，其中只有 `shaderOutputLayer` 可由 `small` 模式放宽。它的工作组上限为 256，仍低于 384。这些是隔离模拟器的读数。

## 固定的源码依据

[官方锁定版本](https://github.com/tiann/iDroid/blob/416b5ad430f1c04372f9f898c2e93a744d14bb53/gpu/sources.lock)为 [metal2vulkan 9d1c797c](https://github.com/steelbrain/metal2vulkan/blob/9d1c797cecca18753654ff53e7e088c65bd083f1/crates/metal2vulkan-runtime/src/floor.rs)。本次核对使用应用了 [iDroid 补丁序列](https://github.com/tiann/iDroid/blob/416b5ad430f1c04372f9f898c2e93a744d14bb53/gpu/patches/metal2vulkan/series)的 `floor.rs`。128 个补丁文件与之前 [phase2 的官方版重放](../idroid/phase2/graphics.py)逐个对照一致。`--vkjson` 对每个物理设备核对下列 82 项。

| 项目数 | 核对内容 |
| --- | --- |
| 2 | 实例和设备各自报告的 Vulkan 版本，至少 1.3 |
| 3 | 实例扩展 `VK_KHR_surface`，设备扩展 `VK_KHR_swapchain` 和 `VK_EXT_line_rasterization` |
| 56 | 补丁后 `REQUIRED` 的功能位，包含 `shaderInt64`、`bufferDeviceAddress`、`dynamicRendering`、`synchronization2` 等 |
| 17 | `limits` 的描述符、采样器、工作组、颜色附件、时间戳及标准采样点限制。两项描述符总量恰好落在需要核实 `nullDescriptor` 的边界时标为未知 |
| 1 | 第一个兼具图形和计算能力的队列族须有至少 36 位有效时间戳 |
| 3 | 可见内存类型中能否分别找到设备本地、主机可见且缓存、设备本地且主机可见并一致的类型 |

[small 补丁](https://github.com/tiann/iDroid/blob/416b5ad430f1c04372f9f898c2e93a744d14bb53/gpu/patches/metal2vulkan/A-small-floor-for-a-guest-that-draws-with-less-M2V_S.patch#L31-L84)仅放宽上述检查中的 `shaderOutputLayer` 与工作组大小。总调用数和 X、Y 方向的门槛从 1024 降至 384，Z 方向维持 64。它没有取消 `shaderInt64` 或 `bufferDeviceAddress`。

还需实测设备创建、实际缓冲区的内存类型、跨进程共享、呈现和绘图。若驱动声明 `VK_KHR_portability_subset`，运行时还有额外特性检查。工具不评估这些项目，也不会推断应用是否启用了 `small`。
