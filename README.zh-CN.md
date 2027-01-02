# Yingtian · 小米平板 9 Pro Max 多系统实验室

[English](README.md) · [部署助手使用说明](deploy/README.zh-CN.md) · [真机验收手册](docs/retail-runbook.zh-CN.md) · [复现实验](deploy/lab/README.md) · [图形和切换实验](continuity/README.zh-CN.md) · [开源项目对照](docs/references.md)

我们想保留 HyperOS 和日常画稿，需要时进入 Linux 写代码，再安全地回到安卓。另一路用 iDroid 尝试 iPadOS 和 macOS。这里记录小米平板 9 Pro Max（`yingtian`）的部署准备和实验结果。

**当前版本 v0.2.0，尚未在零售平板上验证。** 助手能检查设备、备份已导出的作品、核对安装文件。明确确认后，它可以首次安装 iDroid 或 OmarchySwitch 这两个安卓应用。工具不会获取 root、解锁、刷分区或替换已有应用。仓库不含完整系统镜像。

[独立启动进度与下一步清单](docs/boot-next.zh-CN.md)汇总了 Mini 的实验、驱动缺口和真机验收顺序。小米更新包中的 Linux 内核已在虚拟机里通过只读 UFS 进入 Arch 桌面。**目前没有可刷入平板的镜像。**

## 先试用多系统部署助手

在 macOS 或 Linux 上准备 Git 和 Python 3.9 以上版本。下载仓库后，生成和核对轻量包都可以断网进行。无需平板、管理员权限或 Android SDK。

```sh
git clone https://github.com/ThySummer14/yingtian-linux-lab.git
cd yingtian-linux-lab
python3 -m deploy make-kit --dest Yingtian-0.2.0
python3 -m deploy check-kit Yingtian-0.2.0
python3 -B -m deploy.lab.display --kit Yingtian-0.2.0
python3 -B -m deploy.lab.display --kit Yingtian-0.2.0 --check
```

打开新目录中的 **`预览.html`**，切换 Linux、macOS 和 iPadOS 标签。预览使用示例数据，复制命令不会操作设备。Mac 上双击 **`启动.command`**，在向导中选 `1` 体验流程。也可以从仓库根目录执行 `python3 -m deploy guide`。

<details>
<summary>查看离线预览截图（示例设备）</summary>

![Yingtian 示例报告。左侧列出示例设备信息，右侧已选米粒 KDE，显示所需空间、文件核对和启动条件。](deploy/preview.png)

</details>

基础工具包约 **425 KB**，画面实验页另计。按需准备三份上游文件会增加约 70 MB。包含 Linux 依赖快照的完整包约 2.59 GB。下载前请先看[缓存和版本说明](deploy/README.zh-CN.md#可选的-linux-快照和便携包)。

## 没有平板也能先试画

在向导里选 `18`，打开样例目录里的 `screen.html`，试着把半透明卡片拖过圆环，再切换到触笔轨迹。用 Krita 打开 `layers.ora`，隐藏一层再导出。用 Blender 导入 `studio.obj`，让同目录里的 `studio.mtl` 提供材质。这些文件都由助手本地生成，不读取个人画稿。

```sh
python3 -m deploy samples --dest Yingtian-Demo
python3 -m deploy gpu-check --example
python3 -m deploy display windows
python3 -m deploy milin
```

<details>
<summary>查看画面和触笔测试页</summary>

![拖动半透明卡片穿过橙色圆环，检查残影。第二个标签用于试画和检查输入。](deploy/sample-preview.png)

</details>

## 目前验证到哪一步

| 目标 | 已在模拟器或虚拟机里验证 | 还要拿平板验证 |
| --- | --- | --- |
| 保留安卓和作品 | 用测试文件演练导出、备份、恢复到新目录和回读。被修改的副本会被拒绝 | 用原绘画应用打开作品，检查图层、笔刷、压感和快捷键 |
| [Linux / Omarchy](comparison/README.zh-CN.md) | 核验 613 个软件包的签名，在 ARM64 环境用 Neovim 修改 Python 程序、运行并加入 Git。[两组桌面](continuity/desktop.zh-CN.md)共完成 14 次休眠唤醒，图形连接中断后可从 foot 接回 tmux 里的 Vim | 沿用安卓内核启动 Linux、使用玄戒 O3 图形硬件、合盖唤醒，再返回功能正常的安卓 |
| [米粒 KDE](docs/milin-and-omarchy.zh-CN.md) | 核对控制台和桌面四份文件。隔离的 ARM64 环境里，两份 Krita 画稿逐像素相符，两版 Blender 通过 OpenGL 和 Vulkan 共 16 次材质预览检查，应用和虚拟桌面都能看到更新 | 真实的玄戒驱动、KWin 与安卓之间的传帧、压感、发热和帧率 |
| [iPadOS 和 macOS](deploy/lab/README.md#android) | iDroid v0.15.2 在 4 KiB 和 16 KiB 内存页环境共做 12 次应用自检。两种系统选项都能通过宿主图形绘图检查，也能识别软件渲染受限和低内存 | 在应用内完成系统安装，验证桌面、输入、图形和持续使用体验。macOS 仍属实验功能 |

**自检止于下载固件之前。** 这些结果不能证明 Apple 系统已启动，也没有平板实测帧率。Linux 使用 [BoomJY v1.1.4](https://github.com/BoomJY/MiPad9_PM_Omarchy_InBLLock/releases/tag/v1.1.4) 和 [Omarchy 的 Android 适配](https://github.com/omacom/omarchy/pull/22206) 做对照。切换器和软件包缓存本身不能启动桌面。

拿到设备后，先按[只读扫描步骤](deploy/README.zh-CN.md#1-只读扫描)连接已经授权的平板，导出作品并试恢复。备份只包含你选中的导出文件，按明文保存。请保留原件，避免把使用过的工具目录、私人备份或原始日志上传到公开仓库。

## 解锁 BL 就能独立启动吗？

[启动锁、Linux 和 macOS 的区别](continuity/uefi/README.zh-CN.md)列出了每条路线还缺什么。锁定状态下也能尝试 iDroid。独立内核需要设备接受自制镜像，还要有匹配的驱动和可靠的恢复方式。我们已在 ARM64 虚拟机中[用固件直接启动自编 Linux](continuity/boot/README.zh-CN.md)，也用[未修改的原厂内核](continuity/ufs/README.zh-CN.md)打开双层画稿。[UniXNU-XRING 探针交接](continuity/handoff/README.zh-CN.md)后启动的是 Linux，尚未启动 XNU。

## 画面对了，旧图就能收回吗？

打开同一目录下的 **`画面实验.html`**，切换横竖屏，查看原图交接、复制和局部混色。图案由浏览器按参考公式重画。数字来自[合成与回收实验](continuity/window/README.zh-CN.md)，未采集平板画面。该页单独生成和核验，便携程序及其原清单保持不变。

<details>
<summary>预览局部混色和回收计数</summary>

![离线画面实验。左上角的矩形正好改动 6,633 个像素，与参考图一致。右侧显示已回收第一帧。](deploy/lab/display-preview.png)

</details>

- **安卓**　4 组可运行的模拟器环境共交付并收回 512 帧，另观察了 128 个持有原图的转屏状态。[双进程实验](continuity/ipc/README.zh-CN.md)让绘图和显示分开运行，检查旧的回收通知会不会误收新图。48 组单图对照中，有 12 组在清空时额外监听了「事务已提交」，窗口都恢复底色，5 秒内都没收到旧图的回收通知。没有证据表明这是平板黑屏的原因。
- **macOS**　[尺寸实验](continuity/panel_size/README.zh-CN.md)复现了手动指定 3408 × 2272 后 v0.15.2 图形服务仍收到 2560 × 1706 的情况。合并 #6278 后两边一致。另测了[光标更新和帧编号](continuity/timing/README.zh-CN.md)及[临时图像内存复用](continuity/transient/README.zh-CN.md)。仍需实机确认帧率。
- **Linux**　[Portal 与 GNOME 的转屏对照](continuity/portal_orientation/README.zh-CN.md)出现 1 个模拟笔点越界。实验室的候选补丁使 7 个点都回到画布内。米粒 KDE 和 Omarchy 需要分别验证。

## HXNU 对这台平板有什么用

我们用 HXNU 的图形代码验证了[圆角、静止画面和局部更新](continuity/graphics/README.zh-CN.md)。还让[实验版图形服务接入 iDroid v0.15.2 的库](continuity/reims/README.zh-CN.md)，在 4 组模拟器环境完成横竖屏整屏读回和重连。另 2 组因 Vulkan 功能不足被拒绝。原版 HXNU 预发布要求已解锁的 Bootloader，尚无这台平板的可用刷机包。

[拿到平板的第一天](continuity/README.zh-CN.md#拿到平板的第一天)涵盖作品备份、GPU 核对和返回安卓后的检查。[公开 O3 样本](continuity/vulkan.zh-CN.md)里有 3 项读数互相矛盾，已准备[独立查询工具](continuity/features/README.zh-CN.md)。便携包已加入 GPU 检查、显示症状复测、两份 iDroid 日志对照、米粒文件核验和返回安卓的检查。独立原生探针及实验环境仍留在仓库。

[画面合成实验](continuity/reims/composition.zh-CN.md)让自行编写的 Metal 程序画像素，经两条 Android 路径交付 64 帧。实验还检查了保留的上一帧、圆角、半透明区域和局部重绘。它与 Apple 账户能否登录是两个独立的问题。[虚拟机演示逐段核对](docs/avm-video.zh-CN.md)说明了桌面、商店登录及下载应用各自需要的证据。

## 先用普通电脑试试

在仓库根目录运行这些检查。它们读取已保存的实验数据，不会启动虚拟机或读取真实触屏。

```sh
python3 -B -m continuity
python3 -B -m deploy.lab.verify
python3 -B replay.py
python3 -B verify.py
python3 -B -m unittest discover -s tests
```

- `continuity` 离线核对本轮主要记录。用 `python3 -B -m continuity --demo` 预览各条路线的限制，有扫描文件时改用 `--scan before/device.json`。
- `deploy.lab.verify` 核对[部署实验记录](deploy/evidence/)、Linux 软件清单和[便携程序摘要](deploy/evidence/portable.sha256)。[完整复现步骤](deploy/lab/README.md)包括重新启动 Android 和 Linux 虚拟机。
- `replay.py` 用模拟触点运行两版上游手势代码。应看到 16 次有效滑动、16 次不应触发的操作，以及 16 组手势程序重启对照。
- `verify.py` 保留两处 `KNOWN FAILURE`。默认图形路径未能正常显示窗口，Hyprgrass 插件在桌面退出时崩溃。
- 单元测试会故意改坏记录、文件和设备状态，检查工具能否发现错误。重新编译和启动 Linux 虚拟机请看[主机要求与命令](docs/vm.md)。

## 保留安卓，还是优先研究合盖休眠？

[BoomJY v1.1.4 和 DHH 方案的实测对照](comparison/README.zh-CN.md)覆盖切换器、图形启动、合盖、电源档位、游戏退出、触控板和笔。BoomJY 提供从安卓进入 Linux 再返回的流程。DHH 的适配包含内核休眠与恢复服务。我们在虚拟机中看到合盖后屏幕已暗而内核仍在运行，也看到启动器返回成功而桌面没有启动。

用 `python3 comparison/verify.py` 离线核对[结果](comparison/results/)。拿到平板后，可以在已有 Linux 会话里用[只读检查](comparison/README.zh-CN.md#拿到平板后先做什么)区分背光关闭和内核休眠。

[图形和休眠唤醒](docs/gpu-power.zh-CN.md) · [后续补丁对照](docs/followup.zh-CN.md) · [原始实验记录](evidence/)

## 用 iDroid 需要自己配 GPU 驱动吗？

**初次使用建议选「自动」。** [早期驱动选择实验](idroid/phase2/README.md)对官方 v0.15.1 和 TeslaZY 平板分支各运行了 2,880 组 Java 测试。在模拟的 O3 新装条件下，两版都先试系统 Vulkan 驱动。平板版在部分 macOS 场景下优先用 Reader 送出画面。

当前助手锁定[官方 v0.15.2](https://github.com/tiann/iDroid/releases/tag/v0.15.2)。[新版对比](deploy/lab/README.md#release-comparison)确认两份相关图形补丁和内置 Panfrost 驱动文件与上一版相同，但图形客户端有变化。这版公布的图标修复针对 Adreno 650，玄戒 O3 上的画面和流畅度仍需实测。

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

**为什么手指能点开窗口，三指滑动却没反应？** 我们在 ARM64 虚拟机里复现了这种情况。桌面可以把点按传给窗口。Omarchy 的独立手势程序还要自己打开触屏设备，普通账号可能没有这项权限。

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

[米粒协议实验](continuity/milin_wire/)中标注的文件保留 `GPL-3.0-only` 声明，[Reims 实验](continuity/reims/)、[安卓窗口实验](continuity/window/)和[跨进程实验](continuity/ipc/)中标注的文件保留 `GPL-3.0-or-later` 声明。参见 [GPL 第三版全文](idroid/phase2/LICENSE)及各文件头。上游图形库、系统镜像和签名材料不随仓库分发。
