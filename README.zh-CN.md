# 小米平板 9 Pro Max 的 Linux 复现实验

[English](README.md) · [虚拟机复现步骤](docs/vm.md) · [开源项目对照](docs/references.md) · [实验数据](evidence/)

**为什么手指能点开窗口，三指滑动却没反应？** 我们在 ARM64 虚拟机里复现了这种情况。桌面可以把点按传给窗口。Omarchy 的独立手势程序还要自己打开触屏设备，普通账号可能没有这项权限。

这个独立仓库跟踪 [Omarchy 的 Android 平台与 yingtian 适配](https://github.com/omacom/omarchy/pull/22206)。实验使用 QEMU 虚拟硬件和模拟触屏，**还没有在零售平板上验证**。仓库没有刷机包，也不会给电脑改权限。

## 先用普通电脑试试

在 macOS 或 Linux 上准备 Git 和 Python 3.9 以上版本。下载仓库后，下面三条 Python 命令可以断网运行，不需要管理员权限。

```sh
git clone https://github.com/ThySummer14/yingtian-linux-lab.git
cd yingtian-linux-lab
python3 replay.py
python3 verify.py
python3 -m unittest discover -s tests
```

- 第一个程序运行两版上游手势代码中的相关函数，用模拟触点生成动作。应看到 16 次有效滑动和 16 次不应触发的操作。它不会读取你的触屏，也不会真的切换你的桌面。
- 第二个程序核对仓库保存的虚拟机结果。看到 `KNOWN FAILURE` 表示记录里有一次实验未通过，原因见下文。
- 第三个程序故意改错数据，检查验证器能否抓到遗漏。例如，把设备刷新后的成绩冒充刚安装时的成绩，验证器应当拒绝。

想从头编译和启动虚拟机，请看[完整步骤](docs/vm.md)。这需要支持硬件虚拟化的 ARM64 电脑。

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

## 另外三项结果

- **首次登录**　[有无虚拟终端对照](evidence/firstboot.json)中，缺少 `/dev/tty1` 时，等待首次配置的服务在启动程序前就以 `208/STDIN` 失败。`greetd` 返回 0，但登录标记没有出现。真实镜像会走哪条分支，仍需确认。
- **在另一个桌面里运行 Hyprland**　[普通窗口](evidence/bridge.json)能显示色块，也能收到一到四个同时按下的触点。第二层桌面可以建立连接，外层却看不到它的色块。这里没有复现 Android 项目专门修改过的显示后端。
- **直接在桌面里识别手势**　[Hyprgrass 插件](evidence/plugin.json)不依赖单独的触屏读取程序，16 次操作都符合预期。但桌面退出时发生崩溃，返回 `139`。只加载插件、不注册手势也一样。因此这条路线暂时保留为失败实验。

## 离平板实用还有多远

这里确实编译并启动了两份上游 Linux 内核，目标都是 QEMU 的虚拟主板。让平板独立启动 Linux，还要解决真实主板的启动链、设备树、显示和触控驱动等问题。沿用安卓内核的 Omarchy 路线可以复用一部分现成驱动。两条路线都需要实机验证休眠唤醒、GPU、手写笔和续航。

手边已经有能运行 Linux 的平板时，可以使用[只读会话检查](docs/session.md#在已有的-linux-会话里核对)。它只输出匹配和权限计数，不读取触屏事件。

[开源对照文档](docs/references.md)解释了为什么要研究小米公开内核、Omarchy 安装器和软件包，以及 Omdroid、Andromarchy、Droidian、Hyprgrass 等项目。使用骁龙和 Adreno 的项目能提供实现思路，无法直接证明玄戒 O3 的兼容性。

随仓库提供的 Omarchy 代码保留[原许可](third_party/omarchy/LICENSE)。[来源清单](third_party/omarchy/README.md)列出了具体版本和补丁。
