# 拆开 HXNU 的显示问题

**同一台安卓模拟器可以画对整屏，却连不上原版服务需要的共享缓冲区。** 先逐层判断服务启动、内存共享、绘制、画面保留和显示输出，能更快知道该修哪一层。

[六组实验数据](../evidence/graphics.json) · [检查规则](checks.py) · [合成场景](scenes.py) · [另一条 Reims 通路](../reims/README.zh-CN.md)

## 原版在哪一步停下

我们按 [GSI 端的构建方式](https://github.com/oosexgang/hxnu-mainline-kernel/blob/63930c348c4f4274aa4d85f96084ba36cde1b33d/gsi/gpud/build.sh)编译未启用 Reims 的 `darwin-gpud`。横跨 4 KiB 和 16 KiB 的 Android 37.2 ARM64 模拟器，分别使用宿主图形转发、SwiftShader 和 lavapipe。六组的 `--try` 测试都在绘图前退出。

- [指定源码](https://github.com/oosexgang/hxnu-mainline-kernel/blob/63930c348c4f4274aa4d85f96084ba36cde1b33d/gsi/gpud/vulkan.cpp#L392-L440)依次试 384、256 和 192 MiB。另起一次指定 32 MiB，仍未成功。后备路径也未能按宿主地址导入内存。
- [独立探针](probe.cpp)直接记录 `AHardwareBuffer_isSupported` 和 `AHardwareBuffer_allocate`。128 × 128 RGBA 纹理和 64 KiB 的 CPU BLOB 都可分配。64 KiB 和 32 MiB 的指定 GPU 数据 BLOB 组合分别返回 `0` 与 `-2147483648`。后者是分配函数自身的返回值。仅根据原版打印的 `errno` 无法判断是权限问题。
- 这些结论只对应本次模拟器和源码。小米的分配器、Mali 驱动及预发布镜像需要单独检查。我们没有测试该镜像的其他显示后备路径。

## 分别验证画图和跨进程传输

调用 [GSI 内的 Arcturus](https://github.com/oosexgang/hxnu-mainline-kernel/blob/63930c348c4f4274aa4d85f96084ba36cde1b33d/userland/arcturus/vulkan/driver/replay.cpp) 和 [common 引用的图形子模块](https://github.com/oosexgang/hxnu-metal-engine/tree/0781ac663a2fa6d7e955ced1c78a17da7304c817)里的 Vulkan 回放代码。二者有共同来源。`local` 在进程内使用驱动自己的缓冲区。`paired` 使用[两个进程](paired.hpp)，共享内存承载合成数据，服务端复制到驱动内存，提交后复制回来。没有改写设备驱动，也没有把这个实验接口接到整套 GSI。

每个组合都跑以下五批。表中数量按单个组合计算。

| 批次 | 做了什么 | 验收 |
| --- | --- | --- |
| `basic` | 填充与复制、非整齐行宽 RGBA、BGRA 清屏、计算着色器 | 4 个场景，共 6,016 个 32 位字 |
| `landscape` | 3408 × 2272，顶点与片元着色器绘制带裁剪的图案 | 比较全部 7,742,976 个像素，含黑色外边和透明度 |
| `portrait` | 2272 × 3408，重新计算像素位置 | 逐像素核对同等数量的独立期望值 |
| `tiles` | 保留原尺寸目标，逐次显示一条新的色带 | 8 次读回同一块 128 × 128 区域，每次检查本次和之前的内容 |
| `layers` | 预乘透明度的圆角卡片叠到透明、蓝、绿背景，暂停重画，再分两次绘制 | 每次比较整个 128 × 128 区域的 BGRA，合计 5 次 |

`layers` 采用[自写着色器](card.frag)和单独计算的 CPU 参考值。静止步骤开启保留原内容的渲染通道，跳过绘制后再读回。这些操作针对 [O3 社区报告](https://github.com/tiann/iDroid/issues/5241)中的几类症状设计。没有复现 Apple 的快照、模糊、原地读取、压缩或合成器，不能据此声称修复了黑角或时钟消失。

**共 6 组环境 × 2 份源码 × 2 种传输方式 × 5 批，120 批正例通过。** 合计 456 个场景、376,919,040 个 32 位字。另有 120 批故意构造的对照。改动期望值的一个字节、改动一个字、令并行宽度无法比较，三种都应被拦下。漏掉最后一条色带会错 2,048 个像素。分两次画卡片时故意清掉左半部分，恰好错 6,166 个像素。程序只接受预期的失败方式。崩溃、死等、少测或只有进程退出码正确都会失败。

`paired` 每次整屏往返要复制 61,997,056 字节。已知变化位置、只回读一块时为 131,072 字节。这些数按 64 KiB 对齐和两次复制计算，不含控制消息及驱动内部操作。局部实验仅验证该区域，无法由此计算带宽、耗电或帧率。

## 准备运行环境

普通电脑从仓库根目录执行 `python3 -B -m continuity.graphics` 即可断网核对公开结果。程序还会核对本地探针、着色器、场景和构建输入清单的摘要。复测需要一台 Apple Silicon Mac，使用 Python 3.9 以上版本，保留断言。按[部署实验的环境说明](../../deploy/lab/README.md#android)准备 Android SDK、默认 4 KiB 系统镜像及可选 16 KiB 镜像。NDK 固定为 r30 `30.0.16248370`，默认路径是 `idroid/.work/phase2/tools/android-ndk-r30`。脚本使用独立的 ADB 服务和临时模拟器，每次分配 8 GiB 来宾内存。

将下列 GitHub 归档保存在 `.work/hxnu/`。[构建器](build.py)只提取清单中列出的普通文件，逐项核对 Git blob ID，不执行下载包里的构建脚本。

| 文件名 | 来源 | 输入清单 |
| --- | --- | --- |
| `gsi.tgz` | [oosexgang/hxnu-mainline-kernel @ 63930c34](https://codeload.github.com/oosexgang/hxnu-mainline-kernel/tar.gz/63930c348c4f4274aa4d85f96084ba36cde1b33d) | [GSI](inputs.json) |
| `metal.tgz` | [oosexgang/hxnu-metal-engine @ 0781ac66](https://codeload.github.com/oosexgang/hxnu-metal-engine/tar.gz/0781ac663a2fa6d7e955ced1c78a17da7304c817) | [图形子模块](metal.json) |

```sh
export ANDROID_HOME="$PWD/idroid/.work/phase2/tools/android"
export PATH="$ANDROID_HOME/platform-tools:$PATH"
image16="$ANDROID_HOME/system-images/android-37.2/google_apis_ps16k/arm64-v8a"
python3 -B -m continuity.graphics --sources .work/hxnu \
  --image-16k "$image16" --output .work/graphics-run.json
python3 -B -m continuity.graphics --verify .work/graphics-run.json
```

`--output` 要求新文件。省略 `--image-16k` 时只测 4 KiB，对这份记录运行 `--verify .work/graphics-run.json --only-4k`。若工具链、驱动或预期失败点发生变化，先查看首个不同的检查项，再决定要不要调整实验。
