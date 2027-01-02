# 从自写 Metal 到安卓窗口

**已经把自写图案经 iDroid 的图形库交到自己的安卓窗口，并逐帧核对它显示和释放了什么。** 这段路径能把「算错了颜色」「交付时换了图」「窗口还在用上一张图」分开检查。没有接入零售平板、XNU、Apple 窗口服务或 Apple 账户。

[逐组记录](observed.json) · [较早的离屏和接收端实验](../reims/composition.zh-CN.md) · [安卓单独混合透明图层](../panel/README.zh-CN.md) · [助手的画面实验页](../../deploy/lab/README.md)

## 哪些图是怎么来的

1. Xcode 编译[自写的 Metal 图案](../reims/layers.metal)。临时 ARM64 测试进程里，[实验客户端](../reims/handshake.cpp)和[适配后的 HXNU 服务](build.py)用套接字与共享内存通信。只从固定的 [iDroid v0.15.2 APK](https://github.com/tiann/iDroid/releases/tag/v0.15.2) 读取并核对 `libreims_vgpu.so`。未经适配的两份上游源码仍有 7 条编译诊断。
2. 图像经 [DisplayOut](https://github.com/tiann/iDroid/blob/416b5ad430f1c04372f9f898c2e93a744d14bb53/gpu/host/display_out.hpp) 的 AImageReader 或直接 AHB 路径到达接收端。我们核对接收队列，等待有效的生产端同步信号，并用独立的 GLES 目标读回。不运行 iDroid 的完整驱动选择、PanVK 初始化、客体窗口合成或调度。
3. [交接代码](flow.cpp)将图像交给自有应用的 SurfaceControl。原图路径在交接前后比较分配标识，副本路径用[单独的 GLES 绘制](transfer.cpp)创建一块不同的缓冲区。两种模式都再次检查 JNI 往返拿到的是预定的那块。标识只在进程里比较，不落盘。测试读回和合成器仍可能复制像素，不能根据这项检查宣称全程零拷贝。
4. 应用分别用 [Java 事务](https://developer.android.com/reference/android/view/SurfaceControl.Transaction)和 [API 36 原生接口](https://developer.android.com/ndk/reference/group/native-activity#asurfacetransaction_setbufferwithrelease)送图。原生接口通过 [JNI 桥](retire.cpp)写入同一类事务，提交仍由 Java 负责。两条路径都要求 RGBA8、可采样、支持合成覆盖层，图层标为不透明和 sRGB。画内的半透明混色已由着色器完成。
5. [仪器测试](Check.java)只抓取[自己的窗口及其子图层](https://developer.android.com/reference/android/app/UiAutomation#takeScreenshot(android.view.Window))。检查内容区和外侧 6 像素边框，连续两张逐像素正确才接受。截图立即释放，只保留上一张的像素供下一次比较。输出没有截图、日志、设备标识或签名材料。这里看不到物理屏幕，也不能用截图间隔测帧率。

## 画面与回收

初始底色为品红。放上蓝底圆角图，在左上角 99 × 67 的区域读取旧色并混入绿色，再换绿底、还原蓝底、移除图层。第二帧必须恰好改变 **6,633 个像素**，首尾两张蓝底图相同仍要通过中间步骤。每张 3408 × 2272 或 2272 × 3408 的图有 7,742,976 个内容像素。

| 实验 | 覆盖范围 | 结果 |
| --- | --- | --- |
| 常规交付 | 4 种环境 × 3 个尺寸 × 2 个接收方式 × 2 个 API × 原图或副本 | 96 条序列，384 帧。每条收到 4 次回调并等到 4 个有效同步信号 |
| 持有第二帧时旋转 | 4 种环境 × 2 个尺寸 × 2 个接收方式 × 2 个 API，均用原图 | 32 条序列，128 帧。额外检查同一张图的 128 个转向状态 |
| 单图清屏 | 6 种环境 × 2 个 API × 4 种清屏操作 | 48 组。画面均回到底色，12 组没有在 5 秒内收到释放回调 |
| SwiftShader 上的 Reims 预检 | 4 KiB 和 16 KiB 各一次 | 独立运行时在 HELLO 前报功能不足。只让单图对照进入窗口 |

环境为 ARM64 Android 37.2，4 KiB、16 KiB 系统镜像分别搭配 host、Lavapipe 和 SwiftShader。通过 Reims 预检的两种后端都无法代表玄戒 O3 的 Mali 驱动。实验根据需要放大**临时模拟器**的逻辑桌面以容纳内容、边框和系统栏。没有更改用户设备的分辨率。

**转屏怎么测**　同一 Activity 画到第二帧时暂停生产，保持原缓冲区，依次转到 90°、180°、270° 和 0°。320 × 192 小图保持正向，只重新定位。3408 × 2272 大图使用安卓图层旋转，90°、270° 时交换视图宽高，按逆变换把每个采样点与第二帧对照。每次都要求还是同一个 Surface，没收到这张图的释放通知，图案和边框也完全一致。回正后绘制第三、第四帧。常规和转屏共 512 张新画面，128 个转向状态没有重复计帧。这里没有让真实客体在旋转中持续绘制，也没有测旋转动画或屏幕刷新率。

## 为什么清屏还要等回调

窗口里看不到图像，不足以判断那块内存已经可以给下一帧用。主实验在清空时直接提交事务，再单独等旧帧释放。收到回调后等待有效的 [SyncFence](https://developer.android.com/reference/android/hardware/SyncFence) 或原生同步文件，才允许通知发送端归还缓冲区。回调到达而没有有效同步对象时，系统允许按已完成处理。记录把这种情况与实际等到同步信号分开，本次参考值要求每个成功回收的缓冲区都有有效信号。

另外用 CPU 画一张只用一次的图。它不经过 Reims，允许在缺回调时结束观察，不会让发送端提前改写图像。每项对照在新进程运行，前面提交图像的方式相同。

| 最后一次操作 | 5 秒内收到上一张图的释放通知 |
| --- | --- |
| 清空并解除挂接 | 12 / 12 |
| 同时额外监听事务已提交 | 0 / 12 |
| 同时额外监听事务已完成 | 12 / 12 |
| 先换一块位于父窗口外的 1 × 1 独立缓冲区，收到通知后再清空 | 12 / 12 |

有一条可解释这种差异的源码线索。在[这一版 Android 的 SurfaceFlinger](https://github.com/GrapheneOS/platform_frameworks_native/blob/593e3052380a5890d9c5fcefcda1e7275f6a2c01/services/surfaceflinger/SurfaceFlinger.cpp#L6457-L6465) 中，提交监听排在完成监听前面。[空帧分支](https://github.com/GrapheneOS/platform_frameworks_native/blob/593e3052380a5890d9c5fcefcda1e7275f6a2c01/services/surfaceflinger/Layer.cpp#L1293-L1336)可能提前返回。[上一帧的编号](https://github.com/GrapheneOS/platform_frameworks_native/blob/593e3052380a5890d9c5fcefcda1e7275f6a2c01/services/surfaceflinger/Layer.cpp#L857-L862)只会分给第一个匹配项，而[客户端](https://github.com/GrapheneOS/platform_frameworks_native/blob/593e3052380a5890d9c5fcefcda1e7275f6a2c01/libs/gui/SurfaceComposerClient.cpp#L545-L590)在处理完成通知时派发释放回调。没有跟踪该模拟器内的系统二进制，内部机制尚待确认。[iDroid v0.15.2 解绑图层](https://github.com/tiann/iDroid/blob/416b5ad430f1c04372f9f898c2e93a744d14bb53/app/jni/display.c#L1569-L1590)没有额外挂同样的提交监听。这里发现的是我们测试程序里可重现的差异，不能据此诊断平板黑屏。

## 下一步把绘图和显示分开

[双进程实验](../ipc/README.zh-CN.md)把原图送到另一个进程中的窗口，再把安卓返回的同步文件传给绘图端。第二帧保留期间，模拟暂停并重复发送第一帧的回收通知。两组实验分别计数。

## 复查

默认只用 Python 3.9 以上版本和仓库里的文件。第二行可在已有的同版本工具包旁添加离线页。图案由浏览器按公式重画，数字从验证过的记录生成。

```sh
python3 -B -m continuity.window
python3 -B -m deploy.lab.display --kit Yingtian-0.2.0
python3 -B -m deploy.lab.display --kit Yingtian-0.2.0 --check
```

重新实跑需 Apple 芯片 Mac、Xcode Metal 编译器、[固定的源码和正式版 APK](../reims/README.zh-CN.md#复现)、[Android SDK、NDK r30 和 JDK 21](../panel/README.zh-CN.md)，以及[模拟器镜像和专用工具路径](../../deploy/lab/README.md#android)。固定输入只用于本地复测。脚本先验证版本和摘要，再在临时目录构建测试应用、创建一次性签名并删除签名材料。独立 ADB 服务只接收刚建好的临时模拟器。结束后删除临时应用和虚拟机。

```sh
python3 -B -m continuity.window \
  --sources .work/hxnu --headers .work/reims-inputs \
  --apk .work/deploy/cache/iDroid-v0.15.2.apk \
  --image-16k "$image16" --output .work/window-run.json
python3 -B -m continuity.window --verify .work/window-run.json
```

只测 4 KiB 时去掉 `--image-16k`，复查时加 `--only-4k`。像素计数或回收结果发生变化时需要复核，包括新版系统若补发了原先缺失的回调。不要把所有超时都解释为复现了这一问题。
