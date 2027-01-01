# 小米平板 9 Pro Max 的 Linux 复现实验

[English](README.md) · [多系统部署助手](deploy/README.zh-CN.md) · [iDroid 与 GPU](idroid/phase2/README.md) · [图形和休眠唤醒](docs/gpu-power.zh-CN.md) · [后续补丁对照](docs/followup.zh-CN.md) · [真机验收手册](docs/retail-runbook.zh-CN.md) · [虚拟机复现步骤](docs/vm.md) · [开源项目对照](docs/references.md) · [实验数据](evidence/)

**为什么手指能点开窗口，三指滑动却没反应？** 我们在 ARM64 虚拟机里复现了这种情况。桌面可以把点按传给窗口。Omarchy 的独立手势程序还要自己打开触屏设备，普通账号可能没有这项权限。

这个独立仓库跟踪 [Omarchy 的 Android 平台与 yingtian 适配](https://github.com/omacom/omarchy/pull/22206)。实验使用 QEMU 虚拟硬件和模拟触屏，**还没有在零售平板上验证**。仓库没有刷机包，也不会给电脑改权限。

## 先试用多系统部署助手

[Yingtian 的中文向导](deploy/README.zh-CN.md)可以在没有平板时预览 Linux、macOS 和 iPadOS 的准备步骤。拿到设备后，可以只读扫描、备份已导出的作品、核验安装文件，并在明确确认后首次安装指定安卓应用。工具保留 HyperOS，不会自动获取 root、刷入系统或切换桌面。

在仓库根目录运行以下命令，打开新目录里的 `预览.html`。Mac 也可以双击 `启动.command`。

```sh
python3 -m deploy make-kit --dest Yingtian-0.1.0
```

[模拟器记录与复现方法](deploy/lab/README.md)区分了安卓应用自检、Linux 用户空间运行、离屏绘图和虚拟机休眠。这些测试尚未覆盖玄戒 O3 硬件。

## 保留安卓，还是优先研究合盖休眠？

[BoomJY v1.1.4 和 DHH 方案的实测对照](comparison/README.zh-CN.md)覆盖切换器、图形启动、合盖、电源档位、游戏退出、触控板和笔。BoomJY 提供从安卓进入 Linux 再返回的流程。DHH 的适配包含内核休眠与恢复服务。我们在虚拟机中看到合盖后屏幕已暗而内核仍在运行，也看到启动器返回成功而桌面没有启动。

用 `python3 comparison/verify.py` 离线核对[结果](comparison/results/)。拿到平板后，可以在已有 Linux 会话里用[只读检查](comparison/README.zh-CN.md#拿到平板后先做什么)区分背光关闭和内核休眠。

## 先用普通电脑试试

在 macOS 或 Linux 上准备 Git 和 Python 3.9 以上版本。下载仓库后，下面三条 Python 命令可以断网运行，不需要管理员权限。

```sh
git clone https://github.com/ThySummer14/yingtian-linux-lab.git
cd yingtian-linux-lab
python3 replay.py
python3 verify.py
python3 -m unittest discover -s tests
```

- 第一个程序运行两版上游手势代码中的相关函数，用模拟触点生成动作。应看到 16 次有效滑动、16 次不应触发的操作，以及 16 组手势程序重启对照。它不会读取你的触屏，也不会真的切换你的桌面。
- 第二个程序核对仓库保存的虚拟机结果。会看到两处 `KNOWN FAILURE`，分别对应默认的窗口显示路径和 Hyprgrass 退出时的崩溃。
- 第三个程序故意改错数据，检查验证器能否抓到遗漏。例如，把设备刷新后的成绩冒充刚安装时的成绩，验证器应当拒绝。

想从头编译和启动虚拟机，请看[完整步骤](docs/vm.md)。这需要支持硬件虚拟化的 ARM64 电脑。

## 用 iDroid 需要自己配 GPU 驱动吗？

**先留在「自动」。** 在模拟的 O3 首次使用条件下，官方版和 TeslaZY 平板分支都先试系统 Vulkan 驱动。我们对两版分别运行了 2,880 组 Java 测试，平板版在部分 macOS 场景下会优先用 Reader 送出画面。模拟器里的官方应用只走到设备检查，没有测零售平板的桌面帧率。

```sh
python3 -B idroid/verify.py
python3 -B idroid/survey/verify.py
python3 -B idroid/phase2/verify.py
# 可选，使用 JDK 21 离线重算
python3 -B idroid/phase2/replay_matrix.py
```

[100 个相关仓库](idroid/survey/README.md) · [驱动选择与交互指南](idroid/phase2/README.md) · [8 个版本筛查](idroid/README.md) · [实测与已知失败](idroid/phase2/RESULTS.md) · [复现实验](idroid/phase2/REPRODUCE.md)

## 休眠后，同一个窗口还能显示和点按吗？

**在虚拟机里可以，靠 CPU 绘制和软件方式送出画面。** [联合实验](evidence/combined.json)让同一个窗口跨过两轮锁屏、休眠和唤醒。睡前和两次解锁后，窗口都显示了预期颜色，第一次点按也都收到了按下、抬起两个事件。

[默认显示方式](evidence/wsi.json)在这套 Linux 软件服务上连睡前的第一帧都没显示成功。换用 Mesa 的软件路径后，两帧都能看到。我们还发现，触控脚本可以在没有触屏设备时返回成功。详见[实验步骤、失败对照和真机证据](docs/gpu-power.zh-CN.md)。**玄戒 O3 的实际图形性能、开盖唤醒和续航仍要用平板测。**

## 三份代码分别做到了什么

[原提交 #26041](https://github.com/omacom/omarchy/pull/26041) 增加了只读触屏组，并让手势程序能找到只读设备。上游机器人[保留了这份提交](https://github.com/omacom/omarchy/pull/26041#issuecomment-8249550853)，又在 [#26044](https://github.com/omacom/omarchy/pull/26044) 里处理已经连接的设备。表格只描述锁定版本的测试结果。

| 虚拟机检查 | 适配分支 `854aa42` | 原提交 `439286f` | 上游后续 `cd2e3d7` |
| --- | --- | --- | --- |
| 平板专项检查通过数 | 18 | 19 | 20 |
| 设备刷新后，手势程序找到的触屏数 | 0 | 1 | 1 |
| 四指移动窗口、三指切换桌面 | 都没反应 | 都成功 | 都成功 |
| 四种屏幕方向下的左右滑动 | 未进行这组测试 | 16/16 | 16/16 |
| 只对已有账号执行硬件配置，重新登录，触屏始终保持连接 | 未单独测 | 仍然读不到 | 可以只读 |
| 桌面正常退出的返回值 | 0 | 0 | 0 |

[已有账号的对照](evidence/live.json)最值得看。首次配置流程本来就会刷新设备。如果先跑一遍首次配置，再用同一台虚拟机测已有账号，就会漏掉这个问题。这里让两个版本分别从干净环境开始，先测已经连着的屏幕，再人为触发一次设备刷新。保留旧用户组的进程在两版中都读不到触屏。

[权限对照](evidence/touch.json)还检查了另外十个设备，包括键盘、笔、伪装成触屏的混合设备和标识相近的面板。它们在实验里都没有被开放。**只读依然有隐私成本。** 拥有这个组的后台程序能读到触点坐标，结合屏幕布局可能推断你点了什么。[上游自动评审](https://github.com/omacom/omarchy/pull/26044#discussion_r5107702060)还提醒，后台程序可能干扰触控。这里只验证了普通读、写和读写打开，未覆盖[设备的其他控制操作](https://man7.org/linux/man-pages/man2/ioctl.2.html)。这个提醒尚未在零售机上验证。

## 能不能保留手势，让普通账号读不到触屏？

[隔离读取实验](docs/isolated.md#中文摘要)在虚拟机里做到了。一个专用进程读取模拟触屏，桌面上的另一个进程只接收四种预先定义的动作。普通账号直接打开触屏会失败。四个方向共 16 次滑动都符合预期，停掉读取进程后，再滑一次没有触发动作。桌面正常退出。

这是对[上游权限评审](https://github.com/omacom/omarchy/pull/26044#issuecomment-8250302055)的独立实验。它没有改动现有 PR。专用读取程序仍然能看到原始触点，需要信任它。详见[实验结果](evidence/isolated.json)。

## 解锁时手指还没抬起来，会误切桌面吗？

在[锁屏与账号切换实验](docs/lifecycle.md#中文摘要)的对照组里，三根手指按住屏幕，启动手势程序，再接着往左滑，桌面从 1 切到了 2。实验程序先等手指全部抬起，同样操作留在桌面 1，下一次完整滑动仍然有效。

我们在虚拟机里锁住了两次测试桌面，还先后启动了两个不同账号的桌面。[27 个检查点](evidence/session.json)记录了读取程序是否仍开着触屏、当前桌面和窗口位置。按计划锁屏时可以先停读，其他程序突然发起锁屏时，收到通知再停止会有时间差。实验没有覆盖这段间隔里的输入、真实登录验证或平板休眠唤醒。

## 后续补丁对照、Venus 复现与 OTA 加固

我们又在同一套 ARM64 虚拟机（CPU `llvmpipe`，无零售真机）补齐了四组 A/B 与复现实验，并将三批互不冲突的补丁收入 [third_party/omarchy/](third_party/omarchy/README.md#proposed-follow-up-patches)。断网运行 `python3 verify.py --followup` 即可核对四份报告与全部 SHA-256。

| 方向 | 补丁 / 文档 | 数据摘要 | 关键 A/B 结论 |
| --- | --- | --- | --- |
| 休眠时序、`SW_LID` 与 Venus 门控 | [proposed-sleep-wake-fixes.patch](third_party/omarchy/proposed-sleep-wake-fixes.patch)（6 文件） | [sleep-ab.json](evidence/sleep-ab.json) | 消除冻结期 `power-profile.sh` 卡顿（`3.07s`/`8.11s`）；`2049->2048` 轻推恢复模拟 `hw_reg=2048`；DPMS 卡 `Off` 重试 3 次并告警；`loa-venus` 等待延迟 socket 就绪（`0.935s`） |
| 外设服务审计与修复 | [proposed-peripheral-service-fixes.patch](third_party/omarchy/proposed-peripheral-service-fixes.patch)（10 文件） | [peripherals.json](evidence/peripherals.json) | 修复 `wmtWifi` 普通文件竞态、`bt-bridge` EOF 死循环（`407,274 -> 1` 次 `select`）与背压丢包（`0 -> 259` B）、`usb-gadget` 持久化、`autorotate` UID 发现、OSK 重试、Wi-Fi dispatcher 与 `ro,noload` |
| `virglrenderer-android` 复编与 Opcode `39` | [followup.zh-CN.md](docs/followup.zh-CN.md) | [venus-repro.json](evidence/venus-repro.json) | 公开 NDK r28c 交叉编译产物与官方大小零字节差（`2,854,936` B）；补上 opcode `39` 后消除 `VTEST_CLIENT_ERROR_COMMAND_ID`（`booted=true`），CPU 代理仍受阻于 `drmPrimeFDToHandle` / `create_blob` |
| `liblp` / 脏日志 `ext4` / OTA 加固 | [proposed-ota-hardening-fixes.patch](third_party/omarchy/proposed-ota-hardening-fixes.patch)（2 文件） | [ota-hardening.json](evidence/ota-hardening.json) | 脏 `ext4 -o ro` 失败（`32`）vs `-o ro,noload`（`0`）；清除过期 `.ko`、按清单刷新厂商固件并保留 Arch 文件；补齐 `md_slots` 越界校验及备份元数据/几何头回退 |
| 原生 macOS `xnulinux` `6.18.71` 与 `VA_BITS_39` | [native-macos-and-subsystems.zh-CN.md](docs/native-macos-and-subsystems.zh-CN.md) | [xnulinux-618.json](evidence/xnulinux-618.json) | `fki.ko`（`20/20` + `9/9`）与 `xnu.ko`（`kotest` `85/85`、无镜像 `-ENOENT` 零 Oops）零补丁通过；`VA_BITS_39` 静默加载但 `fki_window_l1()` 返回 `-95`；`xring_smmuv3.c` 未保护 EL2 调用为 `0` |
| 统一版 `virglrenderer`（`7b0f9d6ad3a8`） | [virglrenderer-7b0f9d6a-linux-opcode39.patch](third_party/virglrenderer/virglrenderer-7b0f9d6a-linux-opcode39.patch)（4 文件） | [unified-virgl.json](evidence/unified-virgl.json) | `0001` + `0002` + rebase 版 opcode `39` 可复现构建（`process` worker）；同一套二进制通过 `xnudrmd` `test-virgl`（`rc=0`）且与 Hyprland `0.57.2` opcode-`39` 行为一致 |
| PureDarwin XNU `25.5.0` EL1 双核 SMP 与 `test-virgl` `15/15` | [native-macos-and-subsystems.zh-CN.md](docs/native-macos-and-subsystems.zh-CN.md) | [puredarwin-el1.json](evidence/puredarwin-el1.json) | 纯开源 `kc-free.bin` 免虚拟机 EL1 启动（`cpus=2`、`cpu 1 online`、`CONFIG_ARM64_PAN=y` 消除 `pcb.c:533`、`stop_run=1` 双核安全停机）；`VA_BITS_39` 拒载（`-95`）；`lvp_icd.json` + `RLIMIT_NOFILE=16384` 通过 `test-virgl` `15/15` |
| PureDarwin `v2026.12.1` 用户态与 `PREEMPT` A/B | [native-macos-and-subsystems.zh-CN.md](docs/native-macos-and-subsystems.zh-CN.md) | [puredarwin-userland.json](evidence/puredarwin-userland.json) | `CONFIG_PREEMPT_NONE` 触发 `fault.c:620`（`ESR=0x9600004f`）；切至 `CONFIG_PREEMPT=y`（`PREEMPT_COUNT=y`）后单用户 `-s` 与完整多用户（`launchd`→`getty`→`zsh`→`halt`）均 `0` Oops、`0` panic 干净卸载 |

完整分析见[后续实验说明](docs/followup.zh-CN.md)与[原生 macOS 与子系统审计](docs/native-macos-and-subsystems.zh-CN.md)；零售真机测试见[验收手册](docs/retail-runbook.zh-CN.md)与只读采集脚本 [scripts/yingtian-collect-summary.sh](scripts/yingtian-collect-summary.sh)。

## 另外三项结果

- **首次登录**　[有无虚拟终端对照](evidence/firstboot.json)中，缺少 `/dev/tty1` 时，等待首次配置的服务在启动程序前就以 `208/STDIN` 失败。`greetd` 返回 0，但登录标记没有出现。真实镜像会走哪条分支，仍需确认。
- **在另一个桌面里运行 Hyprland**　[普通窗口](evidence/bridge.json)能显示色块，也能收到一到四个同时按下的触点。第二层桌面可以建立连接，外层却看不到它的色块。这里没有复现 Android 项目专门修改过的显示后端。
- **直接在桌面里识别手势**　[Hyprgrass 插件](evidence/plugin.json)不依赖单独的触屏读取程序，16 次操作都符合预期。但桌面退出时发生崩溃，返回 `139`。只加载插件、不注册手势也一样。因此这条路线暂时保留为失败实验。

## 离平板实用还有多远

这里编译并启动了四种配置的上游 Linux 内核，目标都是 QEMU 的虚拟主板。让平板独立启动 Linux，还要解决真实主板的启动链、设备树、显示和触控驱动等问题。沿用安卓内核的 Omarchy 路线可以复用一部分现成驱动。两条路线都需要实机验证休眠唤醒、GPU、手写笔和续航。

手边已经有能运行 Linux 的平板时，可以使用[只读会话检查](docs/session.md#在已有的-linux-会话里核对)。它只输出匹配和权限计数，不读取触屏事件。

[开源对照文档](docs/references.md)解释了为什么要研究小米公开内核、Omarchy 安装器和软件包，以及 Omdroid、Andromarchy、Droidian、Hyprgrass 等项目。使用骁龙和 Adreno 的项目能提供实现思路，无法直接证明玄戒 O3 的兼容性。

随仓库提供的 Omarchy 代码保留[原许可](third_party/omarchy/LICENSE)。[来源清单](third_party/omarchy/README.md)列出了具体版本和补丁。
