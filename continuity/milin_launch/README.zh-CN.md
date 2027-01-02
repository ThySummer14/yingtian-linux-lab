# 米粒 1.0 桌面里，点哪个 Blender 图标会走哪条路

**米粒开始菜单和桌面快捷方式会请求专用构建 `blender-one` 走 Wayland 和 Vulkan。** 跑发行版 `/usr/bin/blender` 的成绩不能直接用于这个入口。这里核对的是 [1.0 系统发布包](https://github.com/Ginhui/MilinOS/releases/tag/v1.0) 和 [1.0.1 控制台](https://github.com/Ginhui/MilinOS/releases/tag/v1.0.1)，[记录](observed.json) 固定了各输入及程序的 SHA-256。没有启动桌面或测 FPS。

## 谁生成了 /run/blender

1. [控制台启动逻辑](https://github.com/Ginhui/MilinOS/blob/817ca748d4f0e8cfbce370f33eede49b8b4c4e31/console-android/MainActivity.java#L138-L152) 进入随 `support.tar.gz` 发布的 `control.tar.gz`。里面的 `console-user.sh` 第 16 行调用 `control.sh boot`，其会话分支第 26 行启动系统卷的 `/var/lib/milin-trial/session.sh`。
2. 原始 `session.sh` 第 55–63 行准备 `blender-one` 和相邻的 `5.0` 资源目录，取 `/root/blender-zcwin.sh` 从 `env -i` 开始的命令。第 66–213 行加入窗口检测、按显示模式选择尺寸及界面语言，移除 `--factory-startup` 和旧 Python 文件参数，拼成 `/run/blender`。另有 `check.sh` 生成精简版本来检查语法。
3. `desktop.sh` 第 10–20 行生成桌面快捷方式。控制包内的开始菜单条目和四个 QML 启动器也指向 `/bin/bash /run/blender`。原始系统卷没有预置该文件。
4. [会话更新](https://github.com/Ginhui/MilinOS/blob/817ca748d4f0e8cfbce370f33eede49b8b4c4e31/console-android/assets/session-update.sh) 可识别这份原始会话。用 Python 复现 APK 内两处文本插入，结果与脚本指定的目标摘要 `f9b9d891…` 相符。分别从更新前后会话合成的启动器摘要均为 `ee714de2…`。这个比较只覆盖固定版本的文本，尚未观察设备实际生成的文件。

| 入口 | 实际指定的程序与环境 |
| --- | --- |
| 米粒开始菜单、米粒桌面快捷方式 | `blender-one --gpu-backend vulkan`。新环境指定 Wayland，动态库优先查 `/root/shimdir`，50 项 libhybris 属性中 Vulkan、EGL 选择 Mali。没有显式指定 Zink 或 DroidBridge。 |
| 系统的 `/usr/share/applications/blender.desktop` | 进入 `blender-safe`，指定 X11 和 DroidBridge ICD，设置 Zink，最终请求 `/usr/bin/blender --gpu-backend vulkan`。Zink 变量本身不能证明 Vulkan 经过 OpenGL。 |
| 命令行解析到 `/usr/local/bin/blender` | 给发行版 Blender 设 DroidBridge 和 Zink，转交调用方参数，未固定后端。直接执行 `/usr/bin/blender` 还会跳过该包装。 |

米粒入口启用 `ANLAND_WSI=window`、`ANLAND_VK_DISPATCH_SELF=1` 和诊断开关。启动器读取 `anland-1` 的当前模式。2592×1728 和 1728×1152 用全屏，其余分支请求 3408×2160 最大化，给面板留出高度。这里的数字都是请求尺寸。

专用程序直接依赖 `libvulkan.so.1`，对应的 shim 直接依赖 `libhybris-common.so.1`，窗口库依赖 `libwayland-client.so.0`。这与启动器选择一致。虽然脚本还设置 `ANLAND_ZEROCOPY=1`，三个文件中均未检出该开关的完整字符串。其他组件仍可能读取它。确认零拷贝还要跟踪缓冲区和同步过程。

## 视频编解码和帧率

- 系统自带 arm64 FFmpeg `7:8.0.1-3ubuntu2` 和 `libavcodec.so.62`。发行版 Blender 动态依赖 `libavcodec`、`libavformat`，专用构建的 34 项直接依赖中没有这两项。动态加载及间接依赖仍需单测。库里可见 H.264、HEVC 的 VAAPI、Vulkan、V4L2 M2M 名称及 x264、x265 依赖，未见这两种格式的 MediaCodec 名称或 `--enable-mediacodec`。[FFmpeg 文档](https://ffmpeg.org/ffmpeg.html#Advanced-Video-options) 说明运行时还取决于实际硬件和驱动。
- [源码索引](https://github.com/Ginhui/MilinOS/releases/download/v1.0/source-files.tsv) 将相同版本 FFmpeg 和 Blender 的发行版源码指向第 1 卷。本次未下载该卷。[Blender 补丁](https://github.com/Ginhui/MilinOS/releases/download/v1.0/MilinOS-blender-changes.zip) 自述只覆盖部分改动，不能据此声称已复现专用程序。
- [libhybris 源码](https://github.com/Ginhui/MilinOS/releases/download/v1.0/MilinOS-libhybris-source.tar.gz) 有通用 MediaCodec 兼容层。随包有一个 Android Consumer APK，其中的 `libmediandk` 引用了 [AImageReader](https://developer.android.com/ndk/reference/group/media#aimagereader_new)。在该 APK 的 DEX、共享库及配套 Consumer 和显示守护进程源码中，没有找到本检查指定的 MediaCodec 或 `milin-enc` 标记。没有证据确认配套硬编服务已随包交付或 FFmpeg 已接入它。
- `/usr/local/bin/milin-enc` 是可读的 Python 发送程序。它将 YUV420P 帧发出后递增计数，显示的 fps 是已发送帧数除以耗时，不等待逐帧编码完成确认。这个数、屏幕刷新率、Blender 视口帧率和视频实际编解码速度应分别记录。社区演示的 FPS 仍需同一场景、同一入口和实际呈现时间戳来复核。

## 复现

在仓库根目录执行。第一条只核对记录。完整检查需要同一目录下的 1.0.1 `MilinConsole.apk`、1.0 的 `rootfs.tar.gz.001`、`rootfs.tar.gz.002`、`support.tar.gz`，以及记录 `supplements` 中的五个 1.0 附件。工具流式读取分卷，不解包到磁盘，不安装、不联网、不执行上游脚本。输出需选新文件。

```sh
python3 -B -m continuity.milin_launch
python3 -B -m continuity.milin_launch --release "$RELEASE_DIR" --output .work/milin-launch.json
python3 -B -m continuity.milin_launch --verify .work/milin-launch.json
python3 -B -m unittest discover -s tests -p test_milin_launch.py
```
