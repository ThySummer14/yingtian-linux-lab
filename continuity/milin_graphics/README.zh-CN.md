# MilinOS v1.0 的 Mali 画面导入检查

**KWin 的一条备用路径传错了 EGL 参数。** [v1.0 发布包](https://github.com/Ginhui/MilinOS/releases/tag/v1.0) 中，源码预处理和系统 `libkwin.so.6.6.7` 给出的值都是 `1`。[Khronos 规范](https://registry.khronos.org/EGL/extensions/ANDROID/EGL_ANDROID_image_native_buffer.txt)要求 `EGL_NATIVE_BUFFER_ANDROID`，即 `0x3140`。这条路径能否在玄戒 O3 上触发，取决于运行时看到的扩展和收到的缓冲区。实验没有启动 MilinOS 或调用手机驱动。

## 画面会走哪条路

在 [KWin 源码包](https://github.com/Ginhui/MilinOS/releases/download/v1.0/kwin-6.6.7-milin-source.tar.gz) 的 `anland/anland_egl_backend.cpp` 第 84–91、352–365 行，KWin 按首次查询到的扩展选择导入方式。对原条件表达式做了五组独立的 Clang 常量折叠，结果见[证据](evidence.json)。有元数据的样例令 `handle_num_ints=4`。

| 冷启动输入 | 会先尝试原生句柄吗 |
| --- | --- |
| 只报告 Android 原生缓冲区扩展，有元数据 | 会 |
| 同上，缺少元数据 | 不会 |
| 同时报告 dma-buf 导入和原生缓冲区扩展，有元数据 | 不会 |
| 两者都未报告，有元数据 | 会 |
| 没有有效的 EGLDisplay | 不会 |

第 36–38、120–122 行误用了扩展标志 `EGL_ANDROID_image_native_buffer`。它在[标准头文件](https://github.com/KhronosGroup/EGL-Registry/blob/main/api/EGL/eglext.h)中已定义为 `1`，因此本地的 `#ifndef` 无法改成 `0x3140`。移除标志的合成对照才得到 `0x3140`。三个随系统提供的头文件和 libhybris 源码头一致。对发布库中 `anlandImportHandleAsTexture` 的特定调用做静态核查，[AArch64 第三个整型参数](https://github.com/ARM-software/abi-aa/blob/main/aapcs64/aapcs64.rst)所在的 `w2` 也是 `1`。安装后的覆盖库需另行核对。

还要检查传入的对象。第 106–122 行组装的是原生句柄数据，标准期待 `ANativeWindowBuffer`。**单改常量不足以确认修复。** 后续可对照 [AHardwareBuffer 的 EGL 转换接口](https://registry.khronos.org/EGL/extensions/ANDROID/EGL_ANDROID_get_native_client_buffer.txt)，确认有效对象、所有权和生命周期。若原生路径失败，代码还会尝试 dma-buf。两路都失败时，`anland_backend.cpp` 第 480–486、830–880、943–956 行有停止渲染、取消触摸、释放笔状态并等待重连的逻辑。200 毫秒是重试间隔，不能推算恢复时间。

真机首轮建议用空白画布，记录冷启动与唤醒后的实际 EGL 扩展、句柄元数据是否存在、首次导入结果及重连次数。用临时笔划测试中断后是否还能继续绘画。若已使用 dma-buf，优先看[同步与缓冲区归还](../milin_wire/README.zh-CN.md)。

## 分开看各个程序

| 入口 | 发布文件给出的线索 |
| --- | --- |
| `/run-kwin.sh` | 选择 GLES，优先加载 libhybris 的 EGL 和 GLESv2，清除常见的 Vulkan ICD 与 Gallium 覆盖项。 |
| Krita 的用户菜单 | `support.tar.gz` 内的 `seed.tar.gz` 补齐 `krita-gles-k5/start → gles`。指定 Qt ES2，预载 libhybris GLESv2 和 K5 EGL，后者直接依赖 `libhybris-common.so.1`。另有 Zink 和 shim 变量，实际加载链仍需实测。 |
| Blender | 用户菜单运行 `/run/blender`。系统 `blender.desktop` 另指向 `blender-safe`，请求 Vulkan 并指定 droidbridge ICD 和 socket。`/root/blender-zcwin.sh` 又优先搜索 `/root/shimdir`。不能混用三者的测试结果。 |

[Zink](https://docs.mesa3d.org/drivers/zink.html) 把 GL 调用转换成 Vulkan。[Venus](https://docs.mesa3d.org/drivers/venus.html) 是另一种虚拟 GPU 的 Vulkan 通道。系统中两个 `zink_dri.so` 都指向各自目录内的 `libdril_dri.so`，还附带 virtio ICD。仅凭这些文件，无法确认某个应用使用了 Zink、Venus 或硬件加速。droidbridge 另有独立的库和 socket。

## 离线复现

在仓库根目录使用 Python 3.11+、Clang 和标准 `cat`。轻量检查只需[证据](evidence.json)中 KWin、libhybris、Mesa 和 Blender 四个源码包。完整检查再放入同版 `support.tar.gz`、`rootfs.tar.gz.001`、`rootfs.tar.gz.002`，并提供支持 AArch64 的 `llvm-objdump` 或 macOS 的 `xcrun llvm-objdump`。验证环境为 Python 3.12、Apple LLVM 21。

```sh
python3 -B -m continuity.milin_graphics /path/to/release
python3 -B -m continuity.milin_graphics /path/to/release --rootfs
python3 -B -m unittest discover -s tests -p test_milin_graphics.py
```

工具先核验 SHA-256，再从压缩包流式读取指定文件。只做预处理、条件折叠和静态核对，不解包到系统目录，不运行发布物。遇到输入变化或指令无法唯一匹配会停止。退出成功代表检查完成，实际导入仍标为 `untested`。
