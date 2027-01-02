# 米粒桌面怎样把一帧画面交还安卓

**先核对三端是否用同一套结构，再判断显卡导入、同步和触笔。** 本次在 ARM64 Mac 上运行了 [MilinOS v1.0](https://github.com/Ginhui/MilinOS/releases/tag/v1.0) 的部分收发函数和笔采样器。真实传递文件描述符，画面、同步信号、手势和笔输入均由测试生成。Android ARM64 只做交叉编译。未运行桌面、安装脚本或实机程序。

## 最容易混淆的三件事

| 问题 | 实际核对结果 | 如何验收 |
| --- | --- | --- |
| 能否直接混用原版 Anland | [指定的原版头](https://github.com/SuperTurtleDev/anland/blob/715e8e08c246d0f1808a39c3d2d27e53d9ea8a30/common/protocol.h#L42-L49)每个 `buf_info` 为 28 字节。米粒三端均为 100 字节。米粒接收函数拒绝了旧版的单槽清单，返回 `EPROTO` | 配套使用同一发布版本，记录三端摘要和实际清单长度 |
| 传递成功是否表示 GPU 已画完 | 12 次帧交接都能先收到通知，再等到模拟完成信号。回退时 `trigger_refresh` 也能返回 0，但没有发出新帧 | 区分提交、通知、完成和允许再次写入。回退期间检查是否真的收到了消息 |
| 有触笔坐标是否就能画 | 原始采样器在工具、位置、倾角三个事件后仍不提交。收到第四个 `FRAME` 事件才提交带压力和倾斜的样本。重置时产生取消事件 | 睡眠、旋转、断线后检查笔尖和按钮是否释放，新会话不能继承旧的按下状态 |

### 对照实际发布源码

[适配说明](https://github.com/Ginhui/MilinOS/blob/817ca748d4f0e8cfbce370f33eede49b8b4c4e31/porting/README.md#L45-L59)把 Android 消费端、守护进程和 Linux 生产端分开。公开 SDK 与三个发布源码包里的六份接口头逐字节相同。下列文件位置按固定归档内的行号计。

- [Android 消费端](https://github.com/Ginhui/MilinOS/releases/download/v1.0/anland-consumer-source.tar.gz)的 `native_consumer.c` 第 392–424 行仍有提到 28 字节的旧注释。实际启用的 `#if 1` 分支写入句柄元数据，行跨度为每行像素数乘 4。`display_consumer.c` 第 201–221 行按 `数量 × sizeof(struct buf_info)` 发送类型 200 的清单。每个槽附一个文件描述符，整数元数据随记录内嵌。头文件还定义可协商的 201 消息，本次发送函数不以它为前提。
- [KWin 生产端](https://github.com/Ginhui/MilinOS/releases/download/v1.0/kwin-6.6.7-milin-source.tar.gz)的 `display_producer.c` 第 412–456 行要求清单长度为 100 的正整数倍，至多 8 槽，且槽数与收到的 FD 数相等。`anland_device_fb_t` 是进程内的 112 字节对象，不能当作 100 字节的传输记录发送。
- [守护端](https://github.com/Ginhui/MilinOS/releases/download/v1.0/MilinOS-display-daemon-source.zip)的 `common/protocol.h` 另有 540 字节的 `alloc_reply`，其中可放 64 个整数。公开画面记录只能容纳 16 个。Android 保存前会把过长的整数部分截到 16。需要多 FD 或超过 16 个整数的实际句柄，需单独验证能否完整重建。不要按分配回复的容量假设显示通道一定装得下。

### 玄戒图形路线

本次追到的是 KWin 的 EGL/OpenGL 代码。`anland_egl_backend.cpp` 第 84–122、345–371 行先检查 `EGL_EXT_image_dma_buf_import`。缺少该扩展且有句柄元数据时，会尝试用 `EGL_ANDROID_image_native_buffer` 创建图像。若未得到纹理，仍会尝试 dma-buf 导入。两种都失败时释放缓冲区并返回失败。能否成功取决于实际驱动、句柄、格式、行跨度和窗口。不能用 [iDroid 的 Vulkan 要求](../vulkan.zh-CN.md)代替这些判断。

`anland_egl_backend.cpp` 第 624–631 行在不能导出原生栅栏时调用 `glFinish()`。反方向也有一次等待。Android 在重新取得缓冲槽后，需要知道显示端何时读完旧帧。`native_consumer.c` 第 1287–1297 行最多等待 1000 毫秒，未根据 `poll` 的返回值进行分流。测试用管道重放原等待块，有信号返回 1，超时返回 0，两种情况均关闭 FD 并离开等待块。后续选槽还有其他判断。此处提示真机检查高负载、息屏和唤醒时是否提前重用旧帧，不能据此认定平板已发生撕裂。

## 可重复的检查

[本次结果](evidence.json)只记录固定来源摘要、宿主架构、样例摘要和合成测试计数。源码包和可执行文件均不入库。

1. [布局测试](abi.c)分别包含三套头文件。ARM64 Mac 直接输出样例，Android ARM64 从 ELF 目标文件取出同一段常量。每份样例另与 Python 按小端独立编码的字节核对。米粒每份 352 字节，原版 Anland 对照为 204 字节。这是多个测试样本的拼接长度，单个画面记录仍为 100 或 28 字节。
2. [宿主测试](relay.c)在两对本地 `socketpair` 上运行选定的 v1.0 C 函数。横竖两个合成会话各用两个临时文件模拟槽位，分别重用六帧。逐字节核对图案、首部偏移和行尾填充。用 `SCM_RIGHTS` 发送文件描述符，以管道模拟延迟信号，检查接收方在原 FD 关闭后仍可等待。另测无栅栏通知、覆盖旧栅栏、回退时关闭栅栏和拒绝旧版清单。管道不包含真实 [dma-buf 的设备同步](https://docs.kernel.org/driver-api/dma-buf.html)。
3. 将一次输入的消息头拆成两段，确认接收器保留前缀。两次会话共传输 20 次手指按下或抬起，另有帧分隔和移动事件。原版 `anland_tablet_feed` 完成 2 次笔样本提交，`anland_tablet_release_next` 完成 2 次取消。旧会话的笔帧无法直接用于已清空的采样器。没有测试实际手势识别、焦点笔驱动、触屏坐标映射或绘画软件。

[复现程序](verify.py)先核对输入 SHA-256，只复制指定头文件和本地传输函数。使用自己的上下文和回退标记，不启动真实守护进程。宿主不支持 `MSG_CMSG_CLOEXEC` 时该标志设为 0，因此未验证跨进程执行时的 FD 继承。同步等待片段只替换性能计数与跟踪代码，保留实际 `poll` 等待。

### 本地命令

从仓库根目录运行。日常检查只依赖 Python 标准库，核对记录、拒绝混用布局、拒绝缺少测试步骤。它不会重新编译上游源码。

```sh
python3 -B -m unittest discover -s tests -p test_milin_wire.py
```

完整重放需要宿主 `clang`、Android NDK r30 和以下本地输入。

- `SDK` 指向固定版本的 [MilinOS-Port-SDK.zip](https://github.com/Ginhui/MilinOS/blob/817ca748d4f0e8cfbce370f33eede49b8b4c4e31/porting/MilinOS-Port-SDK.zip)。
- `UPSTREAM` 指向原版 Anland 的 [common/protocol.h](https://github.com/SuperTurtleDev/anland/blob/715e8e08c246d0f1808a39c3d2d27e53d9ea8a30/common/protocol.h)。
- `RELEASE` 指向包含上文三个 [v1.0 源码归档](https://github.com/Ginhui/MilinOS/releases/tag/v1.0)的目录。保留原文件名，无需安装包、rootfs 或提权。
- `NDK` 指向 Android NDK 根目录。以下路径适用于 macOS。

```sh
python3 -B -m continuity.milin_wire.verify \
  --sdk "$SDK" --upstream "$UPSTREAM" --release "$RELEASE" \
  --toolchain "$NDK/toolchains/llvm/prebuilt/darwin-x86_64/bin"
```

### 给另外两条路线的验收条件

- [Omarchy](../../docs/gpu-power.md) 走 Venus 时，在横竖切换与休眠唤醒前后给画面写入不同的帧号和边缘图案。检查是否拿到旧缓冲、行尾是否污染，再确认触摸抬起、笔取消与锁屏后的焦点恢复。
- [iDroid / Reims](../reims/README.zh-CN.md) 可复用相同图案和延迟完成测试。分别记录生产端交接、消费端接收、真正的完成信号、允许回收的时刻。中途断开后，旧会话的槽号和旧同步句柄都需要失效。

跨项目复用的是验收条件。三条路线的传输格式、图形驱动和运行环境各自独立。
