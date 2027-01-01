# 小米平板 9 Pro Max 上的两条 Omarchy 路线

[English and reproduction](README.md) · [回到实验室](../README.zh-CN.md) · [完整数据](results/comparison.json) · [应用构建](results/build.json) · [安卓模拟器](results/avd.json)

**如果你平时用安卓画画，偶尔想进 Linux 写代码，可以先研究 BoomJY。如果你更需要合盖休眠、开盖接着写，优先关注 DHH 方案的真机验证。** 现有实验不足以据此购买平板替代笔记本。没有一条记录能证明零售机的续航、游戏帧率、笔触延迟或切换成功率。

本次核对日期为 2027 年 1 月 1 日。锁定 [BoomJY v1.1.4](https://github.com/BoomJY/MiPad9_PM_Omarchy_InBLLock/releases/tag/v1.1.4) 的 `aa31162`，[DHH 的 Omarchy #22206](https://github.com/omacom/omarchy/pull/22206) 的 `854aa42` 和[后续触屏 PR #26044](https://github.com/omacom/omarchy/pull/26044) 的 `cd2e3d7`。核对时两个 PR 都还开着。这里所说的 DHH 方案是上游开发中的代码。安装器会拉取滚动更新的软件包，其他日期构建的系统可能不同。精确文件见[输入清单](inputs.json)、[原实验锁定版本](../vm/inputs.lock.json)与[后续代码记录](../third_party/omarchy/refresh.json)。

## 两条路线怎么跑

| 问题 | BoomJY | Omarchy #22206 |
| --- | --- | --- |
| Linux 在哪里 | 安卓继续提供内核。在镜像里放 Arch Linux ARM 用户空间，通过 `chroot` 运行 | 增加 `aarch64-android` 平台和设备适配。依赖兼容的 Android GKI、厂商资源和相应启动环境 |
| 谁管桌面 | 切换器请求启动，脚本接手显示，退出时尝试恢复安卓 | systemd、logind、seatd 和按平台、芯片、机型分层的服务 |
| 需要什么 | 作者文档要求已有临时 root 和部署好的环境。锁 BL 不等于无需权限 | 该 PR 负责 Linux 内部适配。仅凭 PR 不能得到锁 BL 平板上的一键启动流程 |
| 合盖做什么 | 请求锁屏，背光调为零，临时降档 | 内屏模式向内核请求休眠，外接电源同样处理，扩展坞模式忽略合盖 |
| 证据边界 | 跑过切换器拒绝路径、脚本、图形启动器和模拟外设 | 跑过虚拟内核、桌面、锁屏和唤醒。厂商硬件仍未接入 |

[安卓入口](https://github.com/BoomJY/MiPad9_PM_Omarchy_InBLLock/blob/aa31162033b2742ee28d9b587c0bdc806160958c/android_switcher/src/java/com/o3lab/switcher/MainActivity.java#L58-L90)只负责发出请求。[挂载和容器](https://github.com/BoomJY/MiPad9_PM_Omarchy_InBLLock/blob/aa31162033b2742ee28d9b587c0bdc806160958c/scripts/o3-native#L31-L65)、[停安卓图形服务](https://github.com/BoomJY/MiPad9_PM_Omarchy_InBLLock/blob/aa31162033b2742ee28d9b587c0bdc806160958c/scripts/o3-native#L241-L264)、[桌面与恢复](https://github.com/BoomJY/MiPad9_PM_Omarchy_InBLLock/blob/aa31162033b2742ee28d9b587c0bdc806160958c/scripts/o3-native#L626-L724)由脚本处理。前台安卓应用可能随框架停止而丢失未保存的状态，切换前应先保存画稿。DHH 侧可以对照[平台包清单](https://github.com/omacom/omarchy/blob/854aa42cf152c425b29e6eb726f00012027e9c99/install/omarchy-aarch64-android.packages)、[机型安装脚本](https://github.com/omacom/omarchy/blob/854aa42cf152c425b29e6eb726f00012027e9c99/install/hardware/android/xiaomi-yingtian.sh)和[合盖策略](https://github.com/omacom/omarchy/blob/854aa42cf152c425b29e6eb726f00012027e9c99/default/android/xiaomi-yingtian/etc/systemd/logind.conf.d/99-yingtian-lid.conf)。两方都没有在本次实验里提供可直接刷入的独立主线内核。研究用 QEMU 虚拟机只模拟通用 ARM64 电脑。

**账号权限值得单独看。** BoomJY 的[构建脚本](https://github.com/BoomJY/MiPad9_PM_Omarchy_InBLLock/blob/aa31162033b2742ee28d9b587c0bdc806160958c/scripts/build-rootfs-inner.sh#L27-L43)赋予桌面用户 `input` 等组和免密执行任意 sudo 命令的权限。后台程序可能读到触屏以外的设备。模拟的共享输入组能读到键盘、笔和触屏，实际授权还取决于设备节点和系统策略。内置触屏只读这一项不能涵盖上述权限。建议用隔离的测试环境，避免把未审核的程序和重要账号放在一起。

## 先看三个容易误判的信号

1. **切换器返回成功。** [后台启动](https://github.com/BoomJY/MiPad9_PM_Omarchy_InBLLock/blob/aa31162033b2742ee28d9b587c0bdc806160958c/scripts/o3-native#L717-L724)和桌面能显示、能操作是不同的检查点。真实启动器在缺少可用图形设备的虚拟机中曾经返回 0，同时 Hyprland 因信号 6 中止，没有建立控制连接。
2. **屏幕变黑。** [合盖监听](https://github.com/BoomJY/MiPad9_PM_Omarchy_InBLLock/blob/aa31162033b2742ee28d9b587c0bdc806160958c/scripts/o3-lid-watch#L340-L415)和[背光切换](https://github.com/BoomJY/MiPad9_PM_Omarchy_InBLLock/blob/aa31162033b2742ee28d9b587c0bdc806160958c/scripts/o3-screen-toggle#L65-L130)能在 Linux 继续运行时熄屏。应看内核休眠计数和唤醒后的实际输入。即便 `s2idle` 成功，也不能推出实机掉电量。[Linux 睡眠状态说明](https://docs.kernel.org/admin-guide/pm/sleep-states.html)
3. **显示 Vulkan 或者 Venus。** 桌面应用可以通过 [Zink](https://docs.mesa3d.org/drivers/zink.html) 把 OpenGL 交给 Vulkan，再让 [Venus](https://docs.mesa3d.org/drivers/venus.html) 转给另一个进程。我们的另一端是 Linux 的 CPU 软件渲染器 `llvmpipe`。直接通过 DRM 操作显示器，也不能证明 Mali 已经加速。

## 合盖、亮度和游戏退出

[电源实验](guest/power.py)用 Linux `uinput` 发送真实的 `SW_LID` 事件，运行发布版监听程序、用户态命令和电源服务。将硬件写入改到内存里的普通文件，锁屏命令和 `iw` 只记录请求。没有在两台 Mac 或平板上改设置。

| 电源档 | BoomJY 合盖前 → 合盖 → 开盖的 GPU 上限请求，MHz | DHH 请求的内屏刷新率 | Wi-Fi 省电请求，BoomJY / DHH |
| --- | --- | --- | --- |
| 省电 | 518.4 → 238.74 → 518.4 | 60 Hz | 开 / 开 |
| 均衡 | 1248 → 238.74 → 1248 | 120 Hz | 关 / 开 |
| 性能 | 1593.6 → 238.74 → 1593.6 | 120 Hz | 关 / 关 |

表格展示 [BoomJY](https://github.com/BoomJY/MiPad9_PM_Omarchy_InBLLock/blob/aa31162033b2742ee28d9b587c0bdc806160958c/scripts/o3-powerd#L263-L345) 和 [DHH](https://github.com/omacom/omarchy/blob/854aa42cf152c425b29e6eb726f00012027e9c99/default/android/xring-o3/usr/lib/loa/power-profile.sh#L130-L173) 脚本的请求值。DHH 由 NetworkManager 使用默认省电策略，屏幕已亮且初始为 90 Hz。显式 Wi-Fi 设置、已熄屏和已接近目标刷新率另有对照。BoomJY [初始面板配置](https://github.com/BoomJY/MiPad9_PM_Omarchy_InBLLock/blob/aa31162033b2742ee28d9b587c0bdc806160958c/scripts/hypr/monitors.lua)为 3408×2272、120 Hz，DHH 的这个脚本调整 GPU 策略，没有直接设置同一频率上限。

- 三档模拟亮度都从 1840 降到 0 再回到 1840。合盖期间意外调亮会被压回 0，原来已熄屏时开盖仍保持熄屏。记录的内核休眠成功数增加 0。锁屏请求被接收不能证明屏幕真的已安全锁住。
- **开盖时已经亮屏。** 在合盖和开盖处理函数之间，把模拟亮度提前改成 780。[原分支](https://github.com/BoomJY/MiPad9_PM_Omarchy_InBLLock/blob/aa31162033b2742ee28d9b587c0bdc806160958c/scripts/o3-lid-watch#L365-L380)只清除了合盖标志。三档都仍显示内部熄屏状态并保留 238.74 MHz 限制。随后调用项目自带的[已亮屏同步逻辑](https://github.com/BoomJY/MiPad9_PM_Omarchy_InBLLock/blob/aa31162033b2742ee28d9b587c0bdc806160958c/scripts/o3-screen-toggle#L147-L166)，亮度保持 780，三档分别恢复各自的上限。这是强制安排顺序的分支测试，无法估算实际发生概率。
- 让所有模拟调频节点都消失，并让 Wi-Fi 写入失败，发布版仍报告并保存性能档。只在虚拟机中试验的检查让命令返回失败并保留均衡档，恢复节点后能再切换。它只能处理全部写入失败的情况。单独让 GPU 上限写入失败，其他 35 项写入成功，命令仍显示性能档而上限保留在 1248 MHz。单独让配置文件无法保存，硬件模型切到性能档而磁盘保留均衡档。仅检查写入总数不够。
- [手动休眠脚本](https://github.com/BoomJY/MiPad9_PM_Omarchy_InBLLock/blob/aa31162033b2742ee28d9b587c0bdc806160958c/prebuilt/rootfs/usr/local/bin/o3-suspend#L15-L20)依赖 `o3-do-suspend` 和 `o3-backlight-rearm`。在源码、发布 ZIP、两个嵌套包、两份实际 Omarchy 包以及当日稳定源的 541 项文件清单中均未查到这两个文件名。两种命令包装都请求了前一个文件。记录器拦截了请求并返回 127，未执行 sudo 或真实休眠。额外安装的文件、其他版本另计。
- DHH 的[电源基线](../evidence/power.json)和[窗口联合实验](../evidence/combined.json)在 mini 重跑后与仓库逐字节一致。两轮锁屏由实验主动触发，睡眠由虚拟内核执行，亮度与无线硬件仍是模拟值。未测平板霍尔传感器、开盖唤醒源或扩展坞识别。

[游戏实验](guest/game.py)保留[原启动脚本中的 boost、trap 和 exec](https://github.com/BoomJY/MiPad9_PM_Omarchy_InBLLock/blob/aa31162033b2742ee28d9b587c0bdc806160958c/prebuilt/rootfs/usr/local/bin/panvk-linux-steam#L78-L85)，把 Steam 换成有明确退出码的测试进程。三档各测正常退出、返回 7、SIGTERM。原逻辑在 9 组中都没有执行退出清理，因为成功的 [Bash exec](https://man.archlinux.org/man/bash.1.en) 替换了等待退出的 shell。另一个[手动停止入口](https://github.com/BoomJY/MiPad9_PM_Omarchy_InBLLock/blob/aa31162033b2742ee28d9b587c0bdc806160958c/prebuilt/rootfs/usr/local/bin/o3-steam#L288)仍有关闭动作。

保留前台 shell 后，9 组都执行了关闭，但省电和性能档的 GPU 顶层调频策略还有 6 组没有回到起点。重新套用相应档位后，本实验跟踪的六个字段 9 组都恢复了。两个启动器重叠、第二个先退出时，简单的前台等待又会提前降档。仅由首个启动器负责恢复的对照通过了这一个顺序。真实 Steam 的驻留、转交和游戏生命周期仍需单独验证。

## 手势、触控板和笔

[手势实验](guest/gestures.py)在同一套虚拟触屏事件上运行三份读取程序和一个实验改法。每档覆盖三指和四指、四种旋转方向、左右滑动，合计 16 个组合。距离按[机型硬件数据库](https://github.com/omacom/omarchy/blob/854aa42cf152c425b29e6eb726f00012027e9c99/default/android/xiaomi-yingtian/etc/udev/hwdb.d/61-evdev-xiaomi-stylus.hwdb)的比例生成，动作拦截在桌面命令之前。没有向用户的桌面发送按键。

| 设备向软件报告的信息 | BoomJY | #22206 与 #26044 | 有条件的实验改法 |
| --- | --- | --- | --- |
| 已校准的高、低两种量程 | 正常 | 正常 | 正常 |
| 高量程缺少分辨率，1 mm 微动 | 16/16 被当成滑动 | 0/16 | 0/16 |
| 高量程缺少分辨率，20 mm 滑动 | 16/16 | 16/16 | 16/16 |
| 低量程缺少分辨率，20 mm 滑动 | 16/16 | 0/16 | 16/16 |

[BoomJY 读取程序](https://github.com/BoomJY/MiPad9_PM_Omarchy_InBLLock/blob/aa31162033b2742ee28d9b587c0bdc806160958c/prebuilt/rootfs/usr/local/lib/o3-tablet/touch-gestures.py)在没有分辨率时使用 12 单位/mm，上游使用 1212。实验改法保留明确的分辨率，仅在匹配特定高量程面板时选择 1212。平板真实驱动报告什么值还要确认。四种读取方式都没有把单指或双指动作误算为多指手势。

仅给内置触屏只读权限时，只有 #26044 打开了面板。使用共享输入组时，测试账号还可以访问键盘和笔，但三个手势程序都只跟踪了目标面板。可读范围和程序主动读取的范围应分别看待。

[外设实验](guest/accessories.py)给真正的 libinput 1.33.1 送入合成事件，另用 [C 程序](guest/peripheral.c)看它最终交出的移动、滚动、笔尖和压力事件。下列结论限于这些输入模型。

- **触控板。** 模拟 `Xiaomi Touch` 向系统声明 0–65535 的压力范围，实际接触值取 25。空白对照不移动。[BoomJY 的压力修正](https://github.com/BoomJY/MiPad9_PM_Omarchy_InBLLock/blob/aa31162033b2742ee28d9b587c0bdc806160958c/prebuilt/rootfs/usr/local/lib/o3-nopressure.c)和 [DHH 设备规则](https://github.com/omacom/omarchy/blob/854aa42cf152c425b29e6eb726f00012027e9c99/default/android/xiaomi-yingtian/usr/share/libinput/99-omarchy-yingtian.quirks)都恢复单指移动和双指滚动。第二指被设备误标为手掌时，包含 DHH 规则的两组仍可滚动。真实手掌和误报需要在设备上区分。
- **画笔。** 以 `06c2:dead/deaf/deab` 模拟三种笔设备。在坐标分辨率缺失的输入上，单独加载 BoomJY 触控板修正不补笔的分辨率。预先提供分辨率的阳性对照能输出笔触。加载 DHH 的硬件数据库和规则后，三个模拟型号均产生按下、抬起、轻压和重压。这不能推算真实压力级别、防误触或绘画应用支持。
- **启动顺序。** 已有通用硬件数据库再更新，或开机时数据库已含机型条目，模拟笔均读到 1212。最小系统启动时连通用数据库也没有，后补数据库、重载规则并重发设备事件，查询工具能命中条目，设备读数却仍为 0。不要将该条件推广到预装完整数据库的系统。

## 图形输出到底跑到哪里

分别采用 [BoomJY 桌面环境](https://github.com/BoomJY/MiPad9_PM_Omarchy_InBLLock/blob/aa31162033b2742ee28d9b587c0bdc806160958c/scripts/o3-drm-session#L254-L309)、[DHH 应用启动环境](https://github.com/omacom/omarchy/blob/854aa42cf152c425b29e6eb726f00012027e9c99/default/android/xring-o3/usr/local/bin/mali-run)，交叉测试稳定源 `1:26.3.1-1` 和原实验的 `1:26.3.1-8`。后者是锁定的对照包，不能代表今天滚动源上的任意版本。

1. **依赖。** 稳定包中 `libvulkan_virtio.so` 需要 `libdisplay-info.so.3`，只提供 .4 时有 13 个符号无法解析。独立提供原生 .3，或者执行[项目构建脚本的兼容链接](https://github.com/BoomJY/MiPad9_PM_Omarchy_InBLLock/blob/aa31162033b2742ee28d9b587c0bdc806160958c/scripts/build-rootfs-inner.sh#L167-L170)，两者在虚拟机里都能打开 Vulkan。对两份合成 SDR/HDR 显示信息，.3、兼容链接和 .4 的[样例输出](guest/monitor.c)一致。这个覆盖面不能保证完整 ABI 兼容，勿照抄到主机。对照包直接需要 .4。
2. **离屏。** 两种环境搭配两套包，在强制 CPU 路径下每次读回 3 帧、每帧 6144 像素，无错误。断开服务后失败，重启服务后新客户端能再画。未证明原有客户端会自行恢复。
3. **桌面进程。** 在虚拟 DRM 上运行[发布版启动器](https://github.com/BoomJY/MiPad9_PM_Omarchy_InBLLock/blob/aa31162033b2742ee28d9b587c0bdc806160958c/scripts/o3-hypr-launch)，加载两份从源码编译的修正库和四份 Lua 设置，使用实验用户、上游基础配置和虚拟显示器，关闭设备专属自启动。直接用本地 `llvmpipe` 时两帧均可读回且正常退出。按发布版 Venus 变量启动时，虚拟机没有可选的物理 GPU，Hyprland 中止。强制桌面也走软件 Venus 后有 DRM 导入错误，可能卡在启动，也可能能查询桌面却读不出画面。附加诊断分别启用和禁用画面读取，未据此推断单一原因。
4. **已运行的桌面里的应用。** 固定本地软件合成器，改变窗口程序的渲染变量。默认呈现路径首帧失败。为应用添加 `MESA_VK_WSI_DEBUG=sw` 后，同一窗口跨两轮虚拟机 `s2idle`，睡前和两次恢复后均可读回颜色，点按收到按下和抬起。两套包都测过。[混合实验](guest/hybrid.py)使用 DHH 路线的系统服务，不能证明 BoomJY 已在平板上完成休眠。
5. **游戏选择。** [游戏启动器](https://github.com/BoomJY/MiPad9_PM_Omarchy_InBLLock/blob/aa31162033b2742ee28d9b587c0bdc806160958c/prebuilt/rootfs/usr/local/bin/panvk-linux-steam#L17-L39)默认选 PanVK。指定 `venus-rt` 但套接字消失时，本次记录到回退 PanVK。仅用占位套接字也能让变量切换到 Venus。选中了哪个驱动文件和驱动能否运行，需要各自验证。未运行 Steam、Proton 或 Mali 驱动。

## 切回安卓和 Wi-Fi

[切换对照](guest/switching.py)取出发布版的四个控制函数，模拟 Android 服务状态、启动失败和运行中断。两组各 12 种情景。这里只测试控制流程，没有停过任何实机服务。

- HWC、SurfaceFlinger 和 zygote 分别模拟首次启动失败。原逻辑都留下“已恢复”标记，监督程序没有再试。增加三项状态检查的版本在这 3 个瞬时故障中各重试一次并恢复。持续故障仍有服务未运行。另测了容器无法启动、图形桥接失败、显示仍被占用、会话退出 42 和缺少正常结束标记等情况。
- [网络问题 #3](https://github.com/BoomJY/MiPad9_PM_Omarchy_InBLLock/issues/3)已由作者回复修复并关闭。[当前实现](https://github.com/BoomJY/MiPad9_PM_Omarchy_InBLLock/blob/aa31162033b2742ee28d9b587c0bdc806160958c/scripts/o3-native#L229-L250)在停框架前清理网络。模拟列表包含 Wi-Fi 与以太网时会选中两个物理网络，读不到或格式变化时退到三个固定编号。模拟清理被拒、NetworkManager 连接失败时，相关函数仍可返回 0。普通 AOSP shell 读不到匹配的物理网络条目，无法代表真实特权运行时的可见性。
- [路由规则](https://github.com/BoomJY/MiPad9_PM_Omarchy_InBLLock/blob/aa31162033b2742ee28d9b587c0bdc806160958c/scripts/o3-drm-session#L219-L235)在模拟输入以 `9000:` 开头时仍尝试添加已有规则，而 `pref 9000:` 不会。原逻辑与实验改法的退出清理在模型里都能清掉匹配项。只记录了请求，未对 Android 或 Mac 执行路由修改，也未复现真实断网。DHH 的[无线休眠钩子](https://github.com/omacom/omarchy/blob/854aa42cf152c425b29e6eb726f00012027e9c99/default/android/xring-o3/usr/lib/systemd/system-sleep/xring-sleep.sh)是另一段流程，测试了设备缺席、正常断开和持续繁忙，未测 MT6653。

所有改法均在实验中临时应用。这里没有对外部项目发起新的 PR、修改发行包，或在真实设备上应用任何权限策略。

## 公开发布包与源码能否对上

在 Mac mini 上交叉构建，没有向平板推送文件。没有把第三方 APK、镜像、预编译程序、设备固件或原始日志放进本仓库。下面的比对只能说明这些文件之间的对应关系，无法证明所有代码都安全。

| 核查项目 | 观察结果 |
| --- | --- |
| 源码与发布 ZIP | 同名普通文件 177 个，其中 141 个逐字节相同，36 个只差 CRLF/LF 换行 |
| 安卓切换器 | 发布版 APK 通过 v3 签名校验。`javac 1.8.0_514`、Android 34、aapt2 34.0.0、D8 30.0.3 组合重建出的清单、图标、资源表和 `classes.dex` 四项逐字节相同。没有重建签名或整个安装包。JDK 21 的三组均未复现相同 DEX |
| 安卓原生程序 | 8 份源码在 NDK r30 的 API 29、37 均可编译。另按 7 个 `prebuilt/host` 文件的 Android 标记，改用 r27c/API 35 或 r29/API 29，并核对链接顺序。所有带 `SHF_ALLOC` 标记的节均匹配，包括机器码和数据。7 个完整文件仍有差别，局限于 `.comment` 和部分 `.symtab` 节及关联的文件布局。未运行这些硬件桥接程序 |
| Linux 侧 | 在 ARM64 来宾中解析 15 个 shell、5 个 Python 文件，编译并链接 8 个 C 目标，有 9 条警告，集中在文本截断和未用函数上。安卓入口另用安卓自带 shell 检查语法 |
| 切换器运行 | 使用干净的 AOSP 37.2 ARM64 模拟器、受限网络、独立 ADB。安装已核对过的作者 APK，不授予 root，也不装容器。首次打开和点击重试均显示失败与权限提示。仅证明这一条拒绝路径 |

详见[源码构建](android.py)、[ELF 对照](native_match.py)、[启动器检查](switcher_avd.py)和[机器可读数据](results/)。本轮完整 Linux 对照跑了两次，第二次省略非必需的历史索引。两次固定检查项一致。两组额外的软件合成器诊断允许记录不同的失败位置。

## 拿到平板后先做什么

只在已经能正常使用的 Linux 会话里运行。用普通账号，不用管理员权限。保存工作，先确认自己已有可靠的恢复方式，再单独测一个现象。不要把上游的 DPMS 强制关屏步骤套进 BoomJY 的背光方案。

```sh
python3 comparison/witness.py
python3 comparison/witness.py --pair
```

第二条命令记录第一次状态，在同一终端等你回车。手动完成一次合盖和开盖，或启动再退出一次游戏，回到终端按回车取得第二次状态。程序不会主动合盖、启动游戏、触发休眠、改变频率、打开输入事件设备或上传内容。两次采样必须在同一进程中完成。

- **合盖。** `recorded` 表示这段时间内核记录过成功休眠。`none-recorded` 表示没有新增计数。`some-failed` 表示出现过失败。`unknown` 和 `null` 表示证据不足，缺少读数不能看作通过。内核计数是系统范围的，不能自动归因给盖子或某个脚本。
- **退出游戏。** 看 `power_changed` 和 `power_unknown`。前者列出确实不同的字段，后者是无法比较的项目。若 Steam 仍驻留，再完全退出后单独复测。只读采样只覆盖选定字段，无法排除其他差异。
- **手写与手势。** `udev_1212_hint` 只查看指定机型在 udev 中留下的校准属性。即使提示为真也不等于驱动实际接受了设置。用绘画应用单独测轻重压、抬笔、掌托和四向旋转。用三指、四指各做小幅接触和正常划动。
- **切换。** 观察 Linux 桌面能否真的显示和响应，再独立确认回安卓后系统界面、输入、默认网络及原本可访问的站点是否恢复。指示图标和套接字文件都只能当线索。遇到黑屏或回不去的情况，停止重复测试。
- **续航与性能。** 在同一亮度、刷新率和网络下记录相同时间的安卓待机与 Linux 待机。确认明显发热或持续高耗电时先结束测试。硬件渲染器、连续交互、外接屏、充电、蓝牙音频和键盘热插拔要单独测。没有真实读数前，不能承诺替代笔记本。

## 离线核对

在仓库根目录用 Python 3.9 或更新版本运行。下面三条只读已保存的结果和临时测试文件，不启动虚拟机。要在 ARM64 主机重做完整实验，请看[依赖、锁定文件与命令](README.md#rebuilding-the-linux-tests)。

```sh
python3 comparison/verify.py
python3 verify.py --mobile
python3 -m unittest discover -s tests -p test_comparison.py
```
