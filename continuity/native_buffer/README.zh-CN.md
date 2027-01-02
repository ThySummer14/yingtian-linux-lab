# 同一个有效 Android 缓冲区，两种 EGL 参数

[米粒 KWin 的静态检查](../milin_graphics/README.zh-CN.md)发现备用导入路径把扩展标志 `1` 传给了 `eglCreateImageKHR`。本实验固定其他参数，在 6 组临时 Android 模拟器上做了 **168 对调用**。结果见[逐项记录](observed.json)。

| 传给 `target` 的值 | 168 次实际结果 |
| --- | --- |
| `EGL_ANDROID_image_native_buffer`，即 `1` | 全部返回空图像及 `EGL_BAD_PARAMETER`（0x300C） |
| `EGL_NATIVE_BUFFER_ANDROID`，即 `0x3140` | 全部创建图像成功、绑定 GLES 纹理并完成两次像素读回 |

**这个对照只验证了参数差异。** [米粒 1.0 发布源码](https://github.com/Ginhui/MilinOS/releases/download/v1.0/kwin-6.6.7-milin-source.tar.gz) 的 `anland/anland_egl_backend.cpp` 第 106–122 行还要处理收到的原生句柄。[扩展规范](https://registry.khronos.org/EGL/extensions/ANDROID/EGL_ANDROID_image_native_buffer.txt)要求有效的原生缓冲区对象。实验始终通过官方接口转换真实对象，未将裸句柄或拼装的内存当作对象。没有运行 KWin、libhybris、dma-buf 回退分支或小米驱动。仍需确认玄戒 O3 会选哪条路径、能否正确导入对象，以及跨进程同步和画面交付的实际行为。

## 怎样隔离变量

- 每个样例分配一块 129×83 RGBA8 [AHardwareBuffer](https://developer.android.com/ndk/reference/group/a-hardware-buffer)。84 对直接使用原对象，另 84 对通过同进程 Unix socket 调用 `AHardwareBuffer_sendHandleToUnixSocket` 和 `AHardwareBuffer_recvHandleFromUnixSocket`。接收成功后立即释放发送方引用、关闭两端，再核对接收对象的格式、尺寸、用途和行跨度。
- [探针](probe.cpp)用 [eglGetNativeClientBufferANDROID](https://registry.khronos.org/EGL/extensions/ANDROID/EGL_ANDROID_get_native_client_buffer.txt) 转换一次，同一个返回对象用于两个 `target`，上下文均为 `EGL_NO_CONTEXT`。样例轮换调用次序，每次立即读取 EGL 错误码。成功的图像在纹理回读后显式销毁，最后释放 AHB 引用。
- 一半使用与 KWin 相同的空属性表，另一半设 `EGL_IMAGE_PRESERVED_KHR=EGL_TRUE`。这两组在模拟器上得到相同读回结果。[KHR_image_base 规范](https://registry.khronos.org/EGL/extensions/KHR/EGL_KHR_image_base.txt)默认不保证保留原图内容。不能据此假定空属性在其他驱动上也会保留像素。
- 复用 [present 的图案、着色器和检查器](../present/pixels.hpp)，每幅图读取原色与按预乘 alpha 叠到白底的结果。四种旋转共 96 个正常样例，逐字节一致。另有 72 个刻意改动的样例，每类 24 个。改红色最低位时原图和合成图各有 1 字节不同。改 alpha 时分别为 1 和 3 字节。沿用上一帧的 17×13 区域时分别为 221 和 221 字节。所有行尾保护字节保持不变。

6 组环境为 ARM64 Android 37.2 的 4 KiB、16 KiB 页，分别搭配 host、SwiftShader 和 Lavapipe 启动设置。每组 28 对。启动设置只用于区分环境，不能推断设备上的实际 GPU 或刷新率。合计销毁 168 个 EGLImage，释放 252 次 AHB 引用，关闭 168 个 socket 描述符。计数反映探针的显式释放，不涵盖驱动内部资源。

## 复现

默认在仓库根目录离线核对静态证据、源码指纹和每对结果，不启动 ADB。记录里 `flag_egl`、`target_egl` 是十进制错误码，12300 对应 `EGL_BAD_PARAMETER`，12288 对应 `EGL_SUCCESS`。

```sh
python3 -B -m continuity.native_buffer
python3 -B -m unittest discover -s tests -p test_native_buffer.py
```

完整重测使用 Apple Silicon、Python 3.12、NDK r30 和[项目的隔离模拟器环境](../../deploy/lab/README.md#android)。工具只向通过守卫核对的临时模拟器传输测试程序，无需平板或上游镜像。避免与其他模拟器实验同时运行。

```sh
export ANDROID_HOME="$PWD/idroid/.work/phase2/tools/android"
export PATH="$ANDROID_HOME/platform-tools:$PATH"
image16="$ANDROID_HOME/system-images/android-37.2/google_apis_ps16k/arm64-v8a"
python3 -B -m continuity.native_buffer --run --image-16k "$image16" --output .work/native-buffer.json
python3 -B -m continuity.native_buffer --verify .work/native-buffer.json
```

输出文件需为新文件。省略 `--image-16k` 时只测 4 KiB，核对该报告时加 `--only-4k`。
