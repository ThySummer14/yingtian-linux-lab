# 小米平板 9 Pro Max 的图形与唤醒实验

[English](gpu-power.md) · [虚拟机要求](vm.md#requirements) · [开源对照](references.md#rendering-display-and-sleep) · [原始测量摘要](../evidence/)

**这次跑通了一套能发现黑屏和触控失灵的测试。** 在 ARM64 虚拟机里，同一个窗口经历两次锁屏、休眠和唤醒。每次解锁后，窗口都能换成下一张图，也能收到第一次点按。详见[联合实验](../evidence/combined.json)。

**计算画面的是 CPU。** 我们没有接入平板、Mali GPU、小米屏幕或电池。这组成绩不能预测游戏帧率、绘画延迟、开盖成功率或一夜掉电量。

## 看到显卡名字，还要再查三件事

| 要看什么 | 测量结果 |
| --- | --- |
| 缓冲区能传给另一个进程吗？ | [两台来宾](../evidence/graphics.json)都能列出 Venus。它们的内核配置只差 `CONFIG_UDMABUF`。只有开启该选项的来宾中，拥有模拟设备访问权的服务进程能导出 64 KiB 测试缓冲区。 |
| 像素真的算对了吗？ | [离屏程序](../mobile/pixels.c)绘制四色纹理，水平翻转，再翻回来。每帧检查 96 × 64 共 6144 个像素，包括透明度。标准 Mesa 和 Omarchy 的 Venus 客户端各测三帧，均无差异。 |
| 桌面上真的有新画面吗？ | [两台独立虚拟机](../evidence/wsi.json)分别用 Arch 和 Omarchy 的 Mesa 包，依次跑软件呈现、默认呈现、软件呈现。两侧各有两帧可见。默认路径里，服务端创建缓冲区失败，Wayland 拒绝挂载。此时还没休眠。 |

Omarchy 的 [Zink](https://docs.mesa3d.org/drivers/zink.html) 把 GL 请求转给 Vulkan，[Venus](https://docs.mesa3d.org/drivers/venus.html) 再把请求交给渲染服务。我们用 [Omarchy 的 Mesa 客户端包](https://github.com/omacom/omarchy-pkgs/blob/80a2e27da5f64311fdc5c251ab5d399f621395a2/pkgbuilds/mesa-venus-android/PKGBUILD)，在来宾里用 Linux 版 virglrenderer 和 lavapipe 代替安卓服务端。对[安卓服务端包](https://github.com/omacom/omarchy-pkgs/blob/80a2e27da5f64311fdc5c251ab5d399f621395a2/pkgbuilds/virglrenderer-android/PKGBUILD)只读取了 ELF 头，确认它要求安卓加载器。没有运行[加载厂商库的启动脚本](https://github.com/omacom/omarchy/blob/854aa42cf152c425b29e6eb726f00012027e9c99/default/android/xring-o3/usr/lib/loa/venus-server.sh)。

有两个开关要分清。上游的启动命令会清掉软件渲染选项，[Zink 在本实验中因此找不到可选设备](https://github.com/chaotic-cx/mesa-mirror/blob/mesa-26.3.1/src/gallium/drivers/zink/zink_screen.c#L1837-L1913)。我们在测试程序启动前重新设置 `LIBGL_ALWAYS_SOFTWARE=1`，让 CPU 参与。另一个开关 [`MESA_VK_WSI_DEBUG=sw`](https://github.com/chaotic-cx/mesa-mirror/blob/mesa-26.3.1/src/vulkan/wsi/wsi_common.c#L75-L94)让窗口走 [Mesa 的软件显示路径](https://github.com/chaotic-cx/mesa-mirror/blob/mesa-26.3.1/src/vulkan/wsi/wsi_common_wayland.c#L3946-L3962)。后者解决了这套虚拟环境里的显示问题。两项都只用于实验。

默认路径出错后，Arch 版窗口在退出时卡住，测试程序等了 6 秒再结束它（`-9`）。Omarchy 版客户端自行中止（`-6`）。两版各有自己的启动参数，现有证据无法把问题归因于某一份补丁。

## 怎么知道 Linux 真睡过

[每轮记录](../mobile/clockcheck.py)要求内核挂起成功计数增加 1，失败计数不变，虚拟时钟中断增加 1，唤醒中断号也要吻合。另起的进程平时每 50 毫秒发一次信号，挂起时停顿，醒来后继续。虚拟机里的两种时钟读数几乎一起增长，因此没有用它们的差值推算睡眠时间。

一套完整实验有 **7 次挂起**，状态均为 [suspend-to-idle](https://docs.kernel.org/admin-guide/pm/sleep-states.html)。

- **3 次电源实验**　[systemd 和 logind](../evidence/power.json) 实际运行。Omarchy 的[睡眠协调程序](https://github.com/omacom/omarchy/blob/854aa42cf152c425b29e6eb726f00012027e9c99/default/android/xring-o3/usr/lib/loa/power-sleep.py)先要求关屏，再让系统继续挂起。屏幕、无线网卡、触控控制器和电源模式用内存中的文件或替身命令表示。这里只读取了合盖策略。
- **2 次手势实验**　[测试程序](../evidence/resume.json)在桌面锁住时直接请求来宾内核挂起。一次让三根手指从睡前一直按到醒后，接着滑不会触发，抬手再滑可以。另一次醒来先在锁屏里滑动，解锁后的新手势仍能移动窗口。一个持续运行的离屏程序保留了纹理，三次读回的像素也能复制到窗口显示。
- **2 次联合实验**　[同一个图形窗口](../evidence/combined.json)随 Hyprland 一起进入系统管理的用户进程组。这里调用真的 `hyprctl`，从虚拟 DRM 连接器读开关状态。挂起前和恢复钩子执行时，用户进程都处于冻结状态，屏幕显示为关。解锁后先核对新画面，再送出一次模拟点按。窗口账号没有直接读取触屏的权限，仍通过 Wayland 收到一对按下和抬起事件。实验未测手指最快何时可以点，也没有做身份认证。

## 触控脚本返回成功，触屏也可能还没出现

[背光观察器](https://github.com/omacom/omarchy/blob/854aa42cf152c425b29e6eb726f00012027e9c99/default/android/xiaomi-yingtian/usr/lib/loa/backlight-watch.py#L21-L64)和[恢复钩子](https://github.com/omacom/omarchy/blob/854aa42cf152c425b29e6eb726f00012027e9c99/default/android/xiaomi-yingtian/usr/lib/systemd/system-sleep/loa-sleep.sh)都会调用[触控脚本](https://github.com/omacom/omarchy/blob/854aa42cf152c425b29e6eb726f00012027e9c99/default/android/xiaomi-yingtian/usr/lib/loa/thp-wake.sh)。我们让它们面对三种异常情况，保留真实的等待时间。

| 模拟条件 | 实际观察 |
| --- | --- |
| 控制接口延迟约 6.5 秒出现 | 观察器启动的子进程在第 5 秒超时。恢复钩子还在等，最终写出了唤醒命令。 |
| 触屏设备存在，控制接口始终缺失 | 脚本报告超时，没有写出唤醒命令。系统挂起服务仍返回成功。 |
| 控制接口可写，触屏设备始终缺失 | 脚本等了约 10 秒，仍写出 `tp-suspend-off`，返回 0，没有警告。 |

[背光事件回放](../mobile/backlight.py)还检查亮度写入顺序。起始 2048 时先写 2049 再恢复 2048，最大值 4095 时先写 4094 再恢复 4095。亮度为零时不会擅自点亮。这些是脚本写入值，实际屏幕有没有发光仍要看实物。

## 社区里哪些记录能用

- [Viruasior 的实机标识](https://github.com/DarcJC/Viruasior/blob/f1bb426db9cbcde437a628ad5cc1f29adec35bd5/docs/venus-host-validation.md)把 `yingtian/M367FC` 与 Mali-G2-Ultra-NX MC16 对上了。作者还记录了[冷启动读回全零](https://github.com/DarcJC/Viruasior/blob/f1bb426db9cbcde437a628ad5cc1f29adec35bd5/docs/venus-cold-start-validation.md)和后来[另一路 Linux 虚拟桌面跑完 13 个 vkmark 场景](https://github.com/DarcJC/Viruasior/blob/f1bb426db9cbcde437a628ad5cc1f29adec35bd5/docs/guest/vkmark.md)。[MaliBridge 的用户报告](https://github.com/ASEbrahim/MaliBridge/issues/16)也有这款设备运行游戏的记录。它们说明这颗 GPU 有可行的使用路径。
- [BoomJY 的合盖方案](https://github.com/BoomJY/MiPad9_PM_Omarchy_InBLLock/blob/355f83fbbf33a65cd560c37c3bc1c9acf2b0e340/scripts/o3-lid-watch#L1-L12)在 Android 容器里[只关背光](https://github.com/BoomJY/MiPad9_PM_Omarchy_InBLLock/blob/355f83fbbf33a65cd560c37c3bc1c9acf2b0e340/scripts/o3-screen-toggle#L1-L9)，同时[请求保持系统唤醒](https://github.com/BoomJY/MiPad9_PM_Omarchy_InBLLock/blob/355f83fbbf33a65cd560c37c3bc1c9acf2b0e340/scripts/o3-native#L241-L245)。小米开源代码里的[显示挂起条件](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/b0fd01e5735d1c276e360a7b68480d9f4309d43c/xring-modules/drivers/display/dpu/dpu_drv.c#L1187-L1276)和[背光清零分支](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/b0fd01e5735d1c276e360a7b68480d9f4309d43c/xring-modules/drivers/display/dpu/dsi/backlight/backlight_ktz8866b.c#L139-L172)解释了为什么要分别检查亮屏、休眠和触摸。它们无法预测每台机器的表现。
- [普通 Pad 9 Pro](https://github.com/nervouna/omarchy-on-xiaomi-pad-9-pro/blob/main/docs/status.md)是 `shuntian`，用的是骁龙平台。它的驱动、待机和外接屏结果不能直接套给 Pro Max。

## 怎么复现

只查已保存的结果，在仓库根目录执行 `python3 verify.py --mobile`。普通电脑即可，不启动虚拟机。要重跑，请先看[主机要求](vm.md#requirements)。下面的命令用于支持硬件虚拟化的 ARM64 电脑。所有挂起和唤醒都发生在来宾里。

```sh
python3 vm/build.py --fetch --skip-plugin
python3 kernel/compile.py --fetch --suspend
python3 kernel/compile.py --fetch --udmabuf
python3 mobile/trial.py core --fetch
```

核心实验按顺序启动五台虚拟机。再用 `python3 verify.py --mobile RUN_DIRECTORY` 核对输出，把 `RUN_DIRECTORY` 换成打印的目录。下载使用[固定校验和](../mobile/inputs.json)。滚动镜像可能移除旧包，缺包时应使用匹配的缓存。

可单独执行 `python3 mobile/trial.py wsi` 在另外两台虚拟机里分别复现两版客户端的窗口失败。`python3 mobile/trial.py all --fetch` 会连同前五台一起运行。复现已知失败后返回非零。普通的下载失败或命令报错不算复现成功。

一次探索实验在打印成功后出现虚拟盘读取错误。现在来宾会[写完读回比对](../mobile/write-report.sh)，主机再核对长度和 SHA-256。出现虚拟盘读写错误时，启动器会拒绝这次测量。公开数据只保留通过这些检查的实验摘要。

[虚拟显卡电源对照](gpu-power.md#run-the-comparison)另有 `python3 mobile/trial.py resume --allow-gpu-reset`。它把虚拟 PCIe 设备的一个选项关闭。我们观察到第一次恢复能看到画面，第二次挂起前查询桌面超时。这是虚拟机自身的变量，不能据此推断小米面板黑屏。

## 还缺什么

最有用的补充是一台零售 Pro Max 在同一版本、同一启动方式下的连续记录。确认应用用了哪个渲染器、两帧是否真的变化、内核是否挂起、谁唤醒了系统、屏幕是否发光、第一次点按是否到达应用。再分别看合盖、外接屏和不插电待机。公开时只给必要摘要，去掉账号、序列号、网络地址和个人屏幕内容。
