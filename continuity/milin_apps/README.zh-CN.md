# 两版 Blender 能把材质预览画到桌面上吗

**能，在这组 ARM64 虚拟机的软件渲染环境里。** 从 [MilinOS 1.0](https://github.com/Ginhui/MilinOS/releases/tag/v1.0) 的原始系统分卷提取 Ubuntu 用户空间，使用发行版 Blender 和米粒自带的 `blender-one`。每个程序都分别选 OpenGL 和 Vulkan。两边独立检查了同样的 16 次画面变化。复跑后[报告](observed.json)逐字节一致。

| 客户端 | 材质预览和桌面分别匹配 | 同一进程的 Wayland 连接数 | 应用端日志 | Weston 端窗口提交 |
| --- | --- | --- | --- | --- |
| 发行版 OpenGL，`stock` | 各 4/4 | 1 | `shm` | `shm` |
| 米粒 Vulkan，`milin` | 各 4/4 | 2 | `unknown` | `shm` |
| 发行版 Vulkan，`vk` | 各 4/4 | 2 | `unknown` | `shm` |
| 米粒 OpenGL，`gl` | 各 4/4 | 1 | `shm` | `shm` |

这里用 Weston 14.0.2 无头桌面和 Mesa 软件渲染，应用实际报告 `llvmpipe`。未使用小米 GPU、KWin、libhybris 和米粒桌面的启动环境。尤其不能据此推断真机的 [Blender 菜单入口](../milin_launch/README.zh-CN.md)也走共享内存。

## 一次取三种证据

1. [生成场景](scene.py)。在发行版程序中创建模型、保存、重开、读取材质并让 Cycles 在 CPU 上渲染一张透明背景静帧。再导入部署助手的 `studio.obj`。核对 61 个对象、32,042 个顶点、33,920 个面和 6 种材质。测试图案由本仓库生成。
2. [打开真实视口](view.py)。在全屏 960×640 的独立桌面和 EEVEE 材质预览里，把同一个物体依次变为蓝横、红竖、绿横、蓝竖。每次先由 Blender 截取自身窗口，再用独立的 `weston-screenshooter` 读取整张虚拟桌面。两次都取视口中心 288×288，核对中心通道与两条轴线的色块跨度。两处都吻合才进入下一步。把第一帧代入同色但方向不同的末帧，必须判错。这里检验颜色、方向和画面更新，未逐点比较整个 Blender 界面。
3. [按连接对照](weston.py)。先用助手读取单次应用的 `WAYLAND_DEBUG=client`。Vulkan 运行的日志混合了两条连接，编号重合，助手按[保守规则](../wayland-trace.zh-CN.md)返回 `ambiguous`。只在空白试验客机里另行记录 Weston 的请求和事件，按进程和连接分开，要求只有一个创建顶层窗口的连接。丢弃标识和时间，只保留缓冲区分类需要的操作，再交给同一个 `linux-buffers` 解析器。四组都看到 `wl_shm` 提交。提交数随调度变化，不能用作显示帧率。

早期试验直接在绘制回调里读帧，有一次读到全透明，也有一次自带 Vulkan 进程异常退出。首次运行提示框还会遮挡视口。正式实验在临时用户目录里保存首启偏好，改用定时器、常规窗口截图和独立桌面截图。早期试验不足以定位驱动故障。正式数据只记录上述完整流程。

## 其他应用

- Krita 打开一份 96×64 的两层练习和一份由助手生成的 960×640 `layers.ora` 后导出。分别对照独立生成的参考颜色和 `reference.png`，6,144 与 614,400 个 RGBA 像素均相同。没有使用真实笔或画稿。
- Python 3.14.4 实际执行一个文件，Git 暂存再读回。没有向仓库提交。`linux-graphics` 另画三帧 96×64 的 GLES 测试图，逐帧零差异。
- FFmpeg 通过 `libx264`、`libx265` 各编码再解码 8 帧 128×96 的测试图。核对帧数、亮度范围和八幅图互不相同。没有调用 Android MediaCodec，未测试 4K 或吞吐量。

## 本地复现

在仓库根目录用 Python 3.9 或更新版本运行。以下两条命令只读记录、重算输入摘要并检验失败样例，不需要虚拟机。

```sh
python3 -B -m continuity.milin_apps
python3 -B -m unittest discover -s tests -p test_milin_apps.py
```

完整重放按[虚拟机准备步骤](../../comparison/README.md#rebuilding-the-linux-tests)配置 ARM64、QEMU、实验内核和客机输入。把未修改的 `rootfs.tar.gz.001` 和 `rootfs.tar.gz.002` 放入下列目录，不需要安装 APK。两段合并前后都校验，客机只读接收数据盘。临时工作盘最大 14 GiB，另需约 3 GB 存放合并后的只读输入。新报告只写到新路径。

```sh
python3 -B -m continuity.milin_apps --release .work/milin \
  --output .work/application-test.json
python3 -B -m continuity.milin_apps --verify .work/application-test.json
```

[客机入口](start.sh)要求实验身份、专用内核、磁盘编号、尺寸、只读输入和空工作盘。只提取 `usr`、`etc` 和指定的 Blender 程序与资源，排除 `usr/local` 和 `etc/ld.so.preload`。临时系统使用 `nosuid,nodev`，应用以 UID 65534、无附加组运行，网卡只留回环。合成器的调试和抓图仅限空白临时客机。禁止在个人会话下照搬调试选项或执行客机脚本。仓库不保存桌面截图、原始协议日志、系统分卷或用户文件。
