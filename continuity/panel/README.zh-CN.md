# 把预乘透明卡片交给 Android 窗口后，颜色还对吗？

本轮 **6 组模拟器的 78 个窗口状态均符合预期**，包括两种刻意注入的单像素错误。ARM64 Android 37.2 的 4 KiB 和 16 KiB 页分别搭配 host、SwiftShader、Lavapipe。共检查 30 幅前景的 484,110 个源像素和 156 次窗口采样的 3,030,300 个像素。所有状态都在头两次连续采样时通过，`unavailable` 与 `transient_mismatch` 均为 0。两次采样之间可能仍有未观测到的帧。

## 检查到哪一步

1. [自写小应用](AndroidManifest.xml)没有申请权限，唯一的 Activity 不向外导出。测试只在实验室新建的无网络临时 AVD 里运行。[SurfaceView](https://developer.android.com/reference/android/view/SurfaceView#getSurfaceControl()) 用 Canvas 提交蓝色或绿色背景。
2. [GLES 程序](card.cpp)复用 [Reims 的卡片几何](../reims/layers.metal)。先分配 163×99 的 RGBA8 [AHardwareBuffer](https://developer.android.com/ndk/reference/group/a-hardware-buffer)，经 EGLImage 挂到 GLES 帧缓冲，绘制预乘红色与透明外缘。画完同步并在内存中拿 [CPU 参考值](../reims/pattern.hpp) 检查源像素。送给 [SurfaceControl.Transaction.setBuffer](https://developer.android.com/reference/android/view/SurfaceControl.Transaction#setBuffer(android.view.SurfaceControl,%20android.hardware.HardwareBuffer)) 的仍是原缓冲区。提交后关闭本应用持有的引用。
3. [仪器测试](Check.java)只调用 [UiAutomation.takeScreenshot(Window)](https://developer.android.com/reference/android/app/UiAutomation#takeScreenshot(android.view.Window)) 读取本应用窗口，在模拟器内部检查 175×111 区域。其中包含围绕卡片的 6 像素边框，方便发现错位或溢出。每次检查后立即回收位图，只传计数，不导出截图或设备日志。每个状态要求连续两次逐像素精确符合预期，允许在窗口过渡期重试。

| 操作 | 每组的核对结果 |
|---|---|
| 提交透明卡片，随后静置 | 蓝底中有 6,736 个红色覆盖点，静置时没有再提交，画面不变 |
| 只把底色从蓝改绿 | 19,425 个位置都更新，卡片内部从 `#80007f` 变为 `#807f00`，前景提交数仍为 1 |
| 隐藏和重显子图层 | 6,736 个点消失、恢复，均沿用原缓冲区 |
| 只改一处 alpha，从 128 改成 255 | 合成后只在指定位置比正常图少了绿色，红色不变 |
| 只改另一处红色，从 128 改成 32 | 只有该点的红色与正常图不同。换回正常图后偏差归零 |
| 脱离图层，隐藏并恢复 SurfaceView | 收到一次销毁与第二次创建回调，重新提交蓝底与卡片，再释放后只剩蓝底 |

[记录](observed.json)的 `fields` 和 `steps` 给出每行的列名与状态顺序。`wrong_r/g/b` 比较正常图，`unexpected` 和 `bad_border` 比较含预设故障的预期图。`changed_from_previous` 由上一步的期望颜色计算，测试不会保留上一张截图。

**边界**　这里看到了 [SurfaceFlinger](https://source.android.com/docs/core/graphics/surfaceflinger-windowmanager) 的窗口图层合成结果。窗口捕获不能确认实体屏扫描、硬件合成器选路、端到端零拷贝、刷新率或帧率。三个名称区分模拟器启动参数，不能推断某张物理 GPU 参与了哪一步。实验使用自写 GLES 画面，未启动 iDroid、苹果系统或小米驱动。

## 如何复核

仓库根目录的默认命令只核对记录、源码指纹、每项故障和生命周期计数。

```sh
python3 -B -m continuity.panel
python3 -B -m unittest discover -s tests -p test_panel.py
```

实跑需 [项目的隔离 AVD 环境](../../deploy/lab/README.md#android)，本轮使用 Apple Silicon、Python 3.12、JDK 21、NDK r30、SDK 37.2 和 Build Tools 37.0.0。设置好实验室的 `ANDROID_HOME` 与已核对的 16 KiB 镜像目录后，独占模拟器时段运行。

```sh
python3 -B -m continuity.panel --run --image-16k "$IMAGE16" --output .work/panel.json
python3 -B -m continuity.panel --verify .work/panel.json
```

只跑 4 KiB 可略去 `--image-16k "$IMAGE16"`，对应的 `--verify` 需加 `--only-4k`。[构建](build.py)仅在临时目录创建一次性测试签名材料，签完删除，APK 随实验结束清理。[运行器](live.py)只接受固定实验源码和受守卫保护的临时会话，使用专用 ADB 端口，不接受实机、已有模拟器或外部 APK。
