# iDroid 图形和系统接口实验记录

[选驱动](README.md) · [复现](REPRODUCE.md) · [补丁用途和许可](patches/README.md) · [原始计数](reports/)

## 这轮能判断什么

1. O3 首次按自动模式检查时，两版先尝试系统驱动。成功后是否稳定还要看实际画面。
2. 平板分支针对特定机器调整了显示路径，也包含对特定 Mali 版本的处理。不能用换驱动概括这些差异。
3. 在模拟器上，应用通过检查、图形服务可以工作、指定像素正确以及桌面流畅分别需要不同证据。本轮做到前三项中的部分内容。
4. 有一项翻译器改动恢复了两条失败的测试，另有几项系统兼容和测试调整。它们尚未进入发布版，也没有在 O3 上验证。

## 输入与可追溯性

| 事项 | 本轮使用的输入与核对 |
|---|---|
| 两条分支 | [tiann/iDroid v0.15.1](https://github.com/tiann/iDroid/tree/666fa2a1caaedbe0404ad2f207abed73b1f880b3) 记为 `base`，共 2,810 个文件条目。[TeslaZY O3](https://github.com/TeslaZY/iDroid/tree/31e3dabffc3c66d01e780ddb2f755d787cf554b0) 记为 `t15`，共 2,875 个条目。逐项核对 Git blob，有 [169 处路径差异](reports/snapshots.json)，分支多出 [9 个提交](reports/branch.json)。 |
| 图形库 | 复核 [metal2vulkan](https://github.com/steelbrain/metal2vulkan/tree/9d1c797cecca18753654ff53e7e088c65bd083f1) 11,131 项、[reims-vgpu](https://github.com/steelbrain/reims-vgpu/tree/54088c083375e137b27a1cc341d1333e0948c391) 2,743 项、[libadrenotools](https://github.com/bylaws/libadrenotools/tree/8fae8ce254dfc1344527e05301e43f37dea2df80) 43 项。按各分支顺序应用 128 + 73 + 1 和 140 + 78 + 1 份补丁。[重放记录](reports/gpu-sources.json) |
| 安装包 | [官方发行页](https://github.com/tiann/iDroid/releases/tag/v0.15.1)公布的 SHA-256 与实物相同，APK 签名 v2、v3 通过。`zipalign -P 16` 检查通过，16 个 arm64 共享库的 ELF 段对齐检查通过。签名和对齐无法保证真实设备运行情况。[摘要与哈希](reports/apk.json) |
| 工具 | macOS 27.2 arm64、Python 3.12、JDK 21、NDK 29 与 30、Go 1.26、Gradle 9.9、Rust nightly、Metal 工具链。完整版本和输入散列见 [tools.json](reports/tools.json)。 |
| 编译产物 | 两版都构建了 Android 原生组件、`ikernel`、macOS 和移动端图形客户端。macOS 客户端含 arm64 和 arm64e，测试各 6 项通过。移动端 arm64e 编译各 80 个单元及两组嵌入着色器。[Android 和 macOS](reports/graphics-build.json) · [移动端](reports/ipad-client.json) |

官方输入包 SHA-256 为 `70450952af10d33b318b9e22bfb71b3aa67a6378235a6089bab0df44dbc9384d`。官方源码本地重建后，六个可比 Android 组件中只有 `libgpuhost.so` 与发布包逐字节一致，macOS 图形客户端也一致。其他五个 Android 组件和移动客户端不同，不能声称完整可复现构建。采样时 TeslaZY 的 GitHub Releases 没有提供可以这样核对的包。本轮没有验证网盘 APK，没有签出自制安装包。

## Android 里真正跑了什么

每次向导都在新建的 AOSP ARM64 37.2 临时模拟器上安装同一份官方 APK，选择目标系统并点欢迎页的开始。停在设备检查页或更早。没有登录、下载固件或运行 Apple 系统。

| 模拟器条件 | macOS 检查 | iPadOS 检查 | 解释 |
|---|---|---|---|
| Host，8 GiB | [通过](reports/guide-mac-host-8192.json) | [通过](reports/guide-pad-host-8192.json) | 图形服务进入监听，自动选中系统驱动。经 GFXStream 使用 Mac 的 GPU。 |
| Lavapipe，8 GiB | [通过](reports/guide-mac-lavapipe-8192.json) | [通过](reports/guide-pad-lavapipe-8192.json) | CPU 实现的 Vulkan 也通过了同一检查，不能把绿勾解释成硬件加速证明。 |
| SwiftShader，8 GiB | [未通过](reports/guide-mac-swiftshader-8192.json) | [未通过](reports/guide-pad-swiftshader-8192.json) | 缺少 `shaderInt64`，单工作组调用上限 256，低于完整路径的 1,024 和精简路径的 384。 |
| Host，配置 3,072 MiB | [内存检查提前停止](reports/guide-mac-host-3072.json) | 未做 | 系统报告约 3.82 GiB，低于应用的 6 GB 门槛。没有 GPU 探测日志。 |

这一版向导显示 27.2.1，macOS 预计下载 13.7 GB、需空闲 51.3 GB，iPadOS 为 10.5 GB、39.5 GB。模拟器只有约 5.9 GB 空间，截图中存储项为红色。数字仅对应该次向导，不能相加推断双系统实际占用。

| 官方应用的设备检查页 | macOS | iPadOS |
|---|---|---|
| Host | [截图](screens/mac-host-8192.png) | [截图](screens/pad-host-8192.png) |
| Lavapipe | [截图](screens/mac-lavapipe-8192.png) | [截图](screens/pad-lavapipe-8192.png) |

**分支之间另做了三类对照。** 固定输入库后运行两版编译出的 `Gpu.probe`，替代部分 Android 上下文、包元数据和偏好。使用同一官方包的图形库，模拟器看不到 Mali kbase。[Host 的 32 次](reports/policy-android-host.json)都落在完整系统驱动上，包含选择其他偏好的情况。[SwiftShader 的 16 次](reports/policy-android-swiftshader.json)全部失败且无有效缓存。它们没有检验真正的 Mali 或 TeslaZY 整包。

- [像素回读](reports/readback-host.json)在两版完整和精简路径上各有 17 项通过，包括计算、纹理、BGRA、BC3、BC7、ASTC 和绘制。每组另有 6 项跳过，涉及 DMA-BUF、NVIDIA 专用路径与硬件视频。[Lavapipe](reports/readback-lavapipe.json)结果相同。[SwiftShader](reports/readback-swiftshader.json)在能力阶段被拒绝，未做像素验证。Mac 本地的[四种 Vulkan 后端](reports/mac-drivers.json)中 KosmicKrisp 与 Lavapipe 通过该探针，MoltenVK 和 SwiftShader 未通过。
- [驱动信息](reports/vkjson.json)核对了三种 AVD 的系统 Vulkan JSON 和 C 程序枚举。系统报告的驱动 ID 都为 29，和 O3 作者记录的 9 不同。平台的 Vulkan 列表不能告诉我们应用内最终选了什么。
- [应用导出逻辑](reports/export-check.json)生成 8 份临时归档，4 份有效、4 份在模拟安装更新时间变化后过期。另有 [18 份探测与运行记录的分类](reports/diagnostics.json)。公开结果没有打包原始日志或设备归档。

## 该怎么看屏幕刷新率

作者在 [M367FC 的早期记录](https://github.com/TeslaZY/iDroid/blob/31e3dabffc3c66d01e780ddb2f755d787cf554b0/docs/gpu/xring-o3-next.md)写明 HyperOS `OS4.0.21.0.XBMCNXM`、Mali-G2-Ultra-NX MC16、Vulkan ID `9`、版本 `0x0e000000`、完整信息 `v1.r56p0-15bet0.62068c9e2b6dab93feff4ddf773d9a12`。这些字段只用来对照[本轮两份专用规则](reports/profile.json)。今后更新驱动可能改变匹配结果。

[作者的 Safari 对照](https://github.com/TeslaZY/iDroid/blob/31e3dabffc3c66d01e780ddb2f755d787cf554b0/docs/gpu/xring-o3-reader-comparison.md)在 1704 × 1136 HiDPI、3408 × 2272 内屏下进行。两种路径各合计 96 秒，合并 P95 分别为 25.03 和 33.30 ms。跨窗口子场景的平均帧率为 56.88 和 52.48 FPS。[另一次科学计算器拖窗](https://github.com/TeslaZY/iDroid/blob/31e3dabffc3c66d01e780ddb2f755d787cf554b0/docs/gpu/xring-o3-s12-v014-mode8.md)两段只有 18.07 和 22.15 FPS，布局也不同，不能直接估算优化幅度。以上数字都来自分支作者以前的实验。

本轮 [Java 选择矩阵](reports/matrix.json)只验证自动上限。对这里的两个系统，6 GiB 或降级路径触发 60 Hz 上限。16 GiB 的完整路径不命中这条限制，实际帧率仍未知。

[时序工具测试](reports/performance.json)分别通过 29 和 38 项。用同为 12 秒、720 帧的合成输入，均匀序列的 P95 间隔为 16.67 ms，没有间隔超过 20 ms。另一组的 P95 为 25.00 ms，有 359/719 个间隔超过 20 ms。两组都是 60 FPS。P95 表示约 95% 的相邻帧间隔不超过该值。[实际采集检查](reports/welcome-trace.json)只覆盖 Android 欢迎界面的 4 个采样窗口，共记录 184 次呈现。

## 编译、回归和保留的失败

下表分母为实际执行的用例。不同平台、复测和有重叠的子集分别列出，不能直接相加。

| 测试 | 官方 | 平板分支 | 如何解读 |
|---|---:|---:|---|
| [面板主机测试](reports/panel.json) | 78/78 | 81/81 | 完整应用类。另见 [纯 JVM 早期记录](reports/panel-plain-jvm.json)。 |
| [Android 专用测试](reports/avd-swiftshader.json) | 24/25 | 26/27 | `AudioEof` 均退出 137，同时记录到 `LocalSocket.bind` 被拒绝。没有把这一项算成通过。 |
| [Go fwprep](reports/go.json) | 318 通过、2 跳过 | 320 通过、2 跳过 | 每版另有 33 项未纳入筛选。APFS 各 19 项通过，`go vet` 通过。未制备固件。 |
| Android ARM64 图形库，低内存 | [3,730/3,768](reports/lib-android-host-base.json) | [3,732/3,770](reports/lib-android-host-t15.json) | 每版 38 项失败。 |
| Android ARM64 图形库，8 GiB | [3,762/3,768](reports/lib-android-host-base-8g.json) | [3,764/3,770](reports/lib-android-host-t15-8g.json) | 每版同样的 6 项失败。 |
| [Rust 核心、图形、Vulkan](reports/nextest.json) | 2,073/2,075 · 402/402 · 894/894 | 2,073/2,075 · 403/403 · 895/895 | 两个核心失败涉及导出声明。补充头文件后在独立子集中各 3/3，Android C 与 C++ 编译链接通过。[头文件实验](reports/exports.json) |
| [图形运行库](reports/nextest.json) | 509/509 | 523/524 | 平板版 `one_path` 检查报告运行时读取环境变量。另见下文的成本对照。 |
| [Metal 翻译器原样](reports/translation.json) | 3,887/3,890 | 3,888/3,891 | 两个纹理槽位判断加一项基准表不一致。 |
| Metal 翻译器候选补丁 | [3,889/3,890](reports/shader-candidate-base.json) | [3,890/3,891](reports/shader-candidate-t15.json) | 各 19 项跳过。仍有基准表差异。 |

把低内存下的 38 项失败单独串行复测，[低内存](reports/serial-host-3072.json)仍失败 38 项，[8 GiB Host](reports/serial-host-8192.json)和 [8 GiB Lavapipe](reports/serial-lavapipe-8192.json)各剩 6 项。恢复的项目集中在内存池和图形分配。剩余项目覆盖两个图形事件或重放检查、调度优先级、内存映射统计及两个 Vulkan 纹理或缓冲区用例。证据尚不足以把它们归因到 O3。早期 [cargo test 试跑](reports/gpu-tests.json)保留环境准备阶段的失败，以 [nextest](reports/nextest.json) 为上表统计口径。

### 翻译器的定位与候选修正

按官方补丁顺序[重放 13 个检查点](reports/shader-control.json)。第 115 个补丁之后，聚焦的三项测试通过。到第 116 个补丁 `Track-sampled-and-second-plane-fetch-tail-slots-in-t.patch`，三项同时失败。两个测试原本期望从片段所在像素读取纹理槽 0，结果得到空列表。另一个测试是生成结果和保存的参考表不同。

[候选改动](patches/metal2vulkan-own-pixel.patch)收窄对尾段索引重定位的判断，增加对索引用途的检查和边界形状测试。两条分支均恢复两个原用例，未移除断言。第三项仍有 [2,723 个单元不同](reports/translation-delta.json)。参考表版本 2728，最终输出版本 2730。本轮没有用新输出覆盖预期，也没有证明新输出在 O3 上都正确。

**逐项比较了补丁前后两个输出表。** 在临时副本中给原测试加一行观察输出，随后仍执行上游原断言，保留原始参考表。共 5,338 行、15 组公开设备配置，每版 80,070 个单元。每个单元代表最终 SPIR-V 模块的短摘要或拒绝类别。两版在应用候选补丁前后各有 80,070 个单元相同，输出表整体的 SHA-256 也分别相同。[官方记录](reports/shader-outputs-base.json) · [平板分支记录](reports/shader-outputs-t15.json) · [复算脚本](shader_outputs.py)

参考表的 2,723 处差异全部来自已有的模块摘要变化。其中 `moltenvk-m3` 占 1,398 处，`runtime-floor` 占 1,325 处。没有模块转为拒绝或反向变化。15 组配置里没有 O3 的 Mali。这里比较的是公开用例的着色器输出记录，槽位分析等内部信息不一定体现在这些摘要里，也没有据此验证真机像素或速度。

### Mode 8 与画面复制

没有拿到作者原始的 AIR 输入。用[自写矩形着色器](rectangle.metal)在 3408 × 2272 条件下补做实验。[原路径](reports/geometry.json)在两个后端均未出现预期的四个区域提示，跟踪发现走了免复制路径。针对测试强制模拟不支持直接导入后，[复制对照](reports/geometry-copy.json)在两种后端分别完成 40 对比较、四个边界检查及写入者拒绝检查。

另一个[独立对照](reports/geometry-controls.json)让符合条件的计划总是提前准备，运行库检查达到 524/524。这样可能增加 CPU 工作量。两个实验改动仅用于区分路径，未接入发布构建。

## ARM64 系统接口和页面大小

先在 4 KiB 页 Linux 环境比较 [NDK 30](reports/vm-fixed.json) 和 [NDK 29](reports/vm-fixed-ndk29.json)。统一文件描述符软上限为 4,096，传感器用例等到系统运行满 36 秒。[24 组上限对照](reports/fd-limits.json)中，2,000 及以下失败，2,001 起通过。两版 NDK 的官方分支均通过 155/155，平板分支都为 155/157。[未校准记录](reports/vm.json)单独保留。

在 [Darwin 27.2 参考测量](reports/reference.json)中，目录新增、改名、删除都报告写入，增长与覆盖写入的标志不同，重复 10 轮。旧式环回地址查询做了 15 次，返回标志 `0x23`，没有 MTU 字段。平板候选改动据此区分目录事件预期与环回路由处理。[第一次组合复测](reports/candidate-vm.json)通过 157/157。

然后在无网络、没有附加宿主磁盘的 QEMU 中启动 [AOSP GKI 的两种页大小](https://android.googlesource.com/kernel/prebuilts/6.12/arm64/+/2f9157ee30383c0296faadbc601121d4f8e53222/)，使用同一代 6.12.90 内核。每次的临时文件系统均重新生成。以下结果只覆盖 iDroid 主机测试程序。

| 页大小 | 官方，原样 | 官方，候选 | 平板分支，原样 | 平板分支，候选 |
|---|---:|---:|---:|---:|
| 4 KiB | 155/155 | 154/155，重跑 155/155 | 155/157 | 157/157 |
| 16 KiB | 153/155 | 155/155 | 153/157 | 157/157 |

[原样对照](reports/gki-final.json) · [首次组合](reports/gki-combined.json) · [仅复测发生失败的整组](reports/gki-repeat.json) · [分开运行 48 次](reports/fileport-repeat.json)

- **文件系统影响很大。** [原始 tmpfs](reports/gki.json)缺少扩展属性，出现八个额外失败。只在 `/tmp` 使用 [128 字节 inode 的 ext4](reports/gki-ext.json) 后剩两个。换成 [256 字节 inode](reports/gki-ext256.json) 后剩一个。最终让 `/tmp` 与 `/data/local/tmp` 都使用临时 ext4。表中只采用这组文件系统条件。
- **16 KiB 页的两处变化只改了测试。** [线程栈实验](reports/thread-stack.json)里，16 KiB 系统传入偏移 8,192 的栈时 `pthread_attr_setstack` 返回 22，改为 16,384 后成功。`sigaltstack` 对照两者均成功。[共享内存实验](reports/arena.json)按真实页大小调整填充，另外保留故意多填一块的失败对照。
- **偶发失败仍未解释。** 4 KiB 官方版首次组合的 `fileporttest` 退出 134，整组重跑通过。同一用例在两次中间实验中也曾失败。分支和页大小的四种组合各独立重跑 12 次都通过。不能从复测成功推断已修复。

## 还需要真机确认

建议先记录正式机型、系统构建、应用提交、内存与屏幕设置，保留原厂系统更新。没有必要为了本实验刷机。任何日志先在本地处理。

1. 先用官方版自动模式，分别检查 macOS 和 iPadOS。记录实际驱动、图形模式、冷启动时间、首次桌面是否正常。若检查未过先停在此处。
2. 换平板分支时确认包来源和签名，保留相同分辨率与设置。先对照默认路径，之后再单独测试原生尺寸或其他驱动。未确认应用数据可恢复前，避免覆盖安装或删除现有数据。
3. 每次固定窗口布局、手势、采样图层和屏幕亮度。Safari 跨窗口、科学计算器拖窗、透明材质和视频分别记录。至少交替跑几轮，记录 FPS、P95、超过 20 ms 比例、黑条、闪屏与输入丢失。静止和等待段另计。
4. 再验证键盘焦点、笔、音频、睡眠唤醒、持续负载温度和耗电。模拟器里的检查无法代替这些数据。对外只分享删去个人信息的结果摘要。
