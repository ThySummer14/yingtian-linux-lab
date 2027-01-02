# 平板上的八个系统条目，能说明什么

**保留 HyperOS，按需启动客机，值得跟进。Apple 账户和商店应用仍待验证。** 这里记录 2027 年 1 月 2 日查看的[灼眼の夏侯惇_ 的 B 站演示](https://www.bilibili.com/video/BV1nM2Bz5EyM/)。只引用公开视频时间点，没有运行作者的软件，也没有取得能对应这段视频的公开构建或源码。本文不提供镜像。

## 为什么能选这么多系统

可以把每个条目想成一套单独存放的电脑配置，里面有自己的系统盘和内存设置。关闭后，系统盘仍占存储，运行时才需要给它分配内存和处理器时间。八份配置和八台同时工作的电脑对内存的要求差很多。这里没有并发性能测试。

| P1 时间 | 画面里能核对的事 | 还不能推出的结论 |
| --- | --- | --- |
| [00:05](https://www.bilibili.com/video/BV1nM2Bz5EyM/?t=5) 到 [00:07](https://www.bilibili.com/video/BV1nM2Bz5EyM/?t=7) | HyperOS 桌面上的应用标为 Android Virtual Machine。八项都显示已停止。macOS、Ubuntu、iPadOS、Android、两种 iOS 配置、SteamOS、Windows on Arm 各有启动入口 | 八套同时运行、彼此完全隔离，或全部采用相同的虚拟化技术 |
| [00:26](https://www.bilibili.com/video/BV1nM2Bz5EyM/?t=26) 到 [01:20](https://www.bilibili.com/video/BV1nM2Bz5EyM/?t=80) | 出现 Mac 用户登录、Safari 和系统设置。设置左侧仍提示登录 Apple 账户 | 进入本地用户、打开苹果网站不能代替在线账户认证 |
| [01:23](https://www.bilibili.com/video/BV1nM2Bz5EyM/?t=83) 到 [02:05](https://www.bilibili.com/video/BV1nM2Bz5EyM/?t=125) | 系统信息显示 `Apple Virtual Machine 1`，随后管理器出现该环境正在关机的提示 | 这个型号字符串不能鉴别底层程序，也不能证明苹果为它提供账户服务 |
| [04:25](https://www.bilibili.com/video/BV1nM2Bz5EyM/?t=265)、[08:11](https://www.bilibili.com/video/BV1nM2Bz5EyM/?t=491) | iPadOS 和 iOS 设置也提示登录 Apple 账户 | 未见商店内登录、获取新应用、下载完成、打开和重启后再开的连续过程 |
| [09:36](https://www.bilibili.com/video/BV1nM2Bz5EyM/?t=576)、[10:29](https://www.bilibili.com/video/BV1nM2Bz5EyM/?t=629) | SteamOS 桌面含安装和恢复工具，Windows 桌面有测试模式字样 | 不能证明已装好 SteamOS、Windows 驱动齐全或某款游戏可玩 |

视频简介将 P1 标成玄戒 O3 免 root，宣称有 GPU 加速和一般负载的帧率。[P2](https://www.bilibili.com/video/BV1nM2Bz5EyM/?p=2) 标的是另一台骁龙手机，注明需要 KSU。不能把手机条件、平板演示与[米粒 OS](milin-and-omarchy.zh-CN.md)的安装条件混用。公开视频不足以还原宿主的授权、渲染后端、物理屏幕的实际刷新次数或持续负载下的温度。

## 从安卓到系统桌面有几条路

| 路线 | 谁管理硬件 | 退出和代价 |
| --- | --- | --- |
| 普通虚拟机 | 安卓仍在运行，虚拟机为客机提供虚拟硬件，完整客机运行自己的内核。同架构且有硬件辅助时，许多 CPU 指令可直接执行。显卡和输入另需转接 | 通常可以关掉客机回安卓，客机系统盘仍占空间。画笔、图形和休眠效果随实现变化 |
| [MilinOS](https://github.com/Ginhui/MilinOS) 等 Linux 用户空间 | 安卓的 Linux 内核继续管理硬件。Linux 应用使用另一套文件系统和库，通过适配层使用部分安卓驱动 | 可在安卓与 Linux 桌面之间切换。需要满足各项目的授权和版本条件 |
| [iDroid](https://github.com/tiann/iDroid) | 在安卓应用里实现苹果系统需要的运行环境。它有自己的项目说明和兼容性边界 | 不能把视频应用当成它的某个版本，反过来也不能用视频给它背书 |
| 独立内核启动 | 开机进入目标内核，目标系统自己管理显示、触控、存储、电源等硬件 | 切换通常要重新启动。需要匹配设备的启动支持和驱动，解锁本身不能提供这些能力 |

[Android 官方的虚拟化架构](https://source.android.com/docs/core/virtualization/architecture)可用于理解一般原理。仅凭应用名无法认定作者使用了 AVF、KVM、iDroid 或某个公开项目。

## 什么时候才值得按 App Store 可用来买设备

在同一台设备、同一个版本上，分别看系统账户、商店账户和目标应用。Mac 本地登录密码、能打开商店首页或设置栏出现头像，都不能代替这条检查。苹果单独说明了 [Mac App Store 登录](https://support.apple.com/zh-cn/guide/app-store/fir6253293d/mac)与[虚拟机使用 iCloud 的宿主和客机条件](https://support.apple.com/zh-cn/120468)。后者要求宿主运行 macOS Sequoia 或更新版本，适用范围未涵盖这段演示里的 HyperOS。也不能由此推断所有虚拟机都无法登录。

[iDroid 维护者的答复](https://github.com/tiann/iDroid/discussions/2007)和[项目说明](https://github.com/tiann/iDroid#readme)明确区分了商店界面、账户服务和商店下载的加密应用。该项目目前不能把这条路线作为正常的 iPad 商店环境。这个限制不能直接套到视频里的软件。

最有用的补充是一段遮住身份信息的连续实录，同一客机内从商店获取原先没装的免费应用，下载完成后打开，关机再开后仍能运行。最好注明具体宿主系统、软件版本、是否需要额外授权和使用的应用。无须展示邮箱、密码、验证码、设备编号或恢复信息。现阶段用已有 Mac 处理依赖苹果服务的任务更稳妥。
