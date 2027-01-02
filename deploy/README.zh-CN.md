# Yingtian 多系统部署助手

[English](README.md) · [实验复现与依据](lab/README.md) · [模拟器记录](evidence/) · [真机验收手册](../docs/retail-runbook.zh-CN.md)

**目标是保留 HyperOS 和画稿，在小米平板 9 Pro Max 上尝试 Linux、iPadOS 和 macOS。** v0.2.0 能在电脑上做准备、检查、备份和试恢复。选定设备并明确确认后，可以首次安装两款指定的安卓应用。尚未接触零售平板。没有哪条路线能凭本工具的报告判定为刷机成功。

| 想做的事 | 现在可以做 | 还缺什么 |
| --- | --- | --- |
| Android 绘画 | 将已导出的作品复制到电脑，逐个校验，在新目录试恢复 | 在应用里打开作品，检查图层、笔刷和压感 |
| Linux / Omarchy | 核对 BoomJY 发布包，准备部署目录和可选的 Arch Linux ARM 缓存，检查运行中的 Linux | 目标平板上可用的启动环境、真正的系统安装与切回安卓。沿用安卓内核 |
| Linux / 米粒 KDE | 独立核验 4 份原文件及分卷整体摘要，提供绘画、建模和画面样例 | 现有授权、米粒桌面启动、真实触笔和图形加速。工具不安装米粒 |
| iPadOS、macOS | 核对和首次安装同一个 iDroid，评估图形条件，分析应用导出的诊断包 | 在应用中选择系统，完成自检和安装，再验证窗口与输入。macOS 仍属实验功能 |

工具不获取 root，不解锁引导程序，不写分区，不替换或启动已有应用。不会替你运行上游安装脚本、切换系统、刷入独立内核，也不附带 Apple 系统文件。

## 模拟器测到了哪一步

iDroid v0.15.2 在 Android 37.2 的 4 KiB 和 16 KiB 两种内存页环境下分别做了六次检查。每种环境都分别选择 iPadOS 和 macOS，停在应用自检页。8 GB 内存配宿主图形时，应用报告能绘图。改用 SwiftShader 后，应用提示图形检查未通过。降到 3 GB 时，应用报告内存不足。**没有下载 Apple 固件，没有启动 Apple 系统。** 两个镜像的系统服务也有差别，无法单独归因于内存页大小。

[本次对比](lab/README.md#release-comparison)发现，新版内置的 Panfrost 驱动文件与 v0.15.1 相同，图形客户端发生了变化。[更新说明](https://github.com/tiann/iDroid/releases/tag/v0.15.2)提到的是 Adreno 650 的图标修复。玄戒 O3 需要用平板实测。已有 iDroid 的设备不会被助手自动升级。

Linux 这边，613 个软件包都验证了签名。我们在隔离的 ARM64 虚拟机里用 Neovim 修改 Python 程序，运行后将它加入 Git。另两组软件渲染桌面各完成两次内核休眠与恢复。真机切换、游戏加速、键盘盖、手写笔和待机耗电仍待验证。

## 先在电脑上试

在仓库根目录用 macOS 或 Linux 的 Python 3.9 以上版本运行。工具使用标准库。只看示例无需安装 SDK，也不需要网络。

```sh
python3 -m deploy make-kit --dest Yingtian-0.2.0
python3 -B -m deploy.lab.display --kit Yingtian-0.2.0
python3 -B -m deploy.lab.display --kit Yingtian-0.2.0 --check
cd Yingtian-0.2.0
python3 yingtian.pyz check-kit .
python3 yingtian.pyz guide
```

**另附画面实验页。** 在同目录打开 `画面实验.html`，可以查看安卓窗口的逐帧检查、旧图回收、[同进程与双进程转屏](../continuity/ipc/README.zh-CN.md)、iDroid 尺寸参数和 Portal 模拟笔迹。它由仓库里的 `deploy.lab.display` 单独生成和核验，不读取本机截图或平板文件。已有同版便携目录时，从仓库根目录运行上面的两条 `deploy.lab.display` 命令即可。已有页面时只运行带 `--check` 的一条。如果是上版实验页，先改名留存，再用当前仓库生成新版。

已有便携目录可直接打开 `预览.html`。在 Mac 上也可以双击 `启动.command`。若系统不允许打开脚本，使用上面的终端命令即可。**在向导里先选 1 看示例，拿到平板后再选 2 扫描。** 向导把报告、试恢复和备份放进当前目录的 `Yingtian/`。源代码模式下可把后面的 `python3 yingtian.pyz` 换成 `python3 -m deploy`，在仓库根目录运行。

```sh
python3 yingtian.pyz doctor
python3 yingtian.pyz demo --output preview
python3 yingtian.pyz demo --case limited --output limited
python3 yingtian.pyz review preview/device.json --output replay
```

- `demo` 有 `reference`、`limited`、`update`、`wrong-device`、`return-failed`、`existing` 六种场景，所有设备字段都是示例。文件状态来自本机缓存。
- `--output` 总是使用新目录，包含脱敏设备记录 `device.json`、分路线计划 `plan.json` 和自包含的 `index.html`。页面只展示结果，可复制命令、切标签和打印，不访问平板或网络。
- `review` 只用旧记录和当前电脑的发布包缓存重新评估。任何报告都不能授权安装，实际写入前会重新检查当前连接。
- 示例按单条路线估算空间。iDroid 的项目说明给 iPadOS 和 macOS 分别列了 50 GB 和 65 GB。v0.15.2 应用在本次 8 GB 模拟器自检页显示 39.5 GB 和 51.3 GB。报告保留两种数字，按前者规划。不同路线共用空间，装好一套后重新扫描。

## 选一条路线做对照

向导的 `10` 到 `18` 对应下面的检查。电脑端可先做前四项。文件路径用自己的本地副本。只有显式使用连接设备的命令才会访问平板。

| 想知道什么 | 做法 | 能确认到哪一步 |
| --- | --- | --- |
| 这块 GPU 值得试吗 | `10`，或 `gpu-check --example` | 公开 O3 样本在 82 项中有 79 项符合，3 项读数矛盾。另列的 `nullDescriptor` 会影响数量边界。均不能代表手中的设备 |
| 黑条、图标、残影或停帧怎么分开查 | `14`，或 `display windows`、`display icons`、`display snapshot`、`display delivery` | 给出一次只改一个条件的复测步骤，不改驱动 |
| 两次显示方式真的不同吗 | `11` 看一份导出，`15` 对比两份 | 只比较各自当前 `gpu-host.log` 中记录的交付，识别 Reader、直接 AHB、混合和缺少证据。偏好与驱动缓存不能证明实际交付 |
| 练习绘画和建模 | `18`，或 `samples --dest Yingtian-Demo` | 生成六份文件，目标须是新目录。`screen.html` 的浏览器回调间隔不能换算成实测显示帧率 |
| 米粒的文件齐吗 | `13`，或 `milin --folder Milin` | 对照[Ginhui 发布包](https://github.com/Ginhui/MilinOS/releases)，核验 1.0.1 控制台及 1.0 的支持包和两个系统分卷。约 3.13 GB，不在任何便携包里 |
| Linux 用了哪种图形接口 | 已经进入 Linux 后选 `16` 或 `17` | 分开报告会话、渲染器和单个应用的 Wayland 提交。日志含多条连接时可能无法判断 |
| 能安全回到安卓吗 | 回到安卓并解锁主账号后选 `12` | 连续检查亮屏、用户、输入及网络状态。按下面命令可再比对导出的文件 |

```sh
python3 yingtian.pyz gpu-check --example
python3 yingtian.pyz display windows
python3 yingtian.pyz milin
python3 yingtian.pyz samples --dest Yingtian-Demo
```

用 Krita 打开 `layers.ora`，逐层切换可见性，另存再打开。用 Blender 导入同目录的 `studio.obj` 和配套 `studio.mtl`，从材质预览旋转模型，观察是否有错色、闪烁或拖影。记录从哪个入口启动 Blender。[米粒的菜单和命令行](../continuity/milin_launch/README.zh-CN.md)会走不同的程序与库。可对照[已在软件渲染下验证的样例](../continuity/milin_apps/README.zh-CN.md)。

## 只准备文件

以下命令沿用便携目录。`prepare` 核对 [tiann/iDroid v0.15.2](https://github.com/tiann/iDroid/releases/tag/v0.15.2) 和 [BoomJY v1.1.4](https://github.com/BoomJY/MiPad9_PM_Omarchy_InBLLock/releases/tag/v1.1.4)。仅加 `--fetch` 才会下载。也可手动把 [清单](catalog.json) 中的同名原文件放到 `.work/deploy/cache/`，或用 `--cache` 指向已有目录。工具仅接受锁定的字节数和 SHA-256。

```sh
python3 yingtian.pyz prepare all --fetch
python3 yingtian.pyz stage-linux --dest Omarchy
python3 yingtian.pyz check-stage --dest Omarchy
```

只想准备一个方向，可以把 `all` 改为 `linux` 或 `idroid`。已有 Android SDK 的用户可在 `prepare` 或 `install` 后加 `--apksigner /path/to/apksigner`，额外用 [apksigner](https://developer.android.com/tools/apksigner) 验证签名和预期证书。大文件按范围请求，失败时可换 GitHub 官方入口重试。中断退出后不保存半成品。已有文件异常时请另选缓存目录。

`stage-linux` 准备原发布包的 177 个文件和单独的切换器 APK。压缩包没有保留入口脚本的可执行位，工具仅对新建的三个电脑端入口设置执行位。`check-stage` 从已锁定的发布包重算清单。两条命令都不执行脚本。该目录不包含完整 Linux 根文件系统。

### 可选的 Linux 快照和便携包

```sh
python3 yingtian.pyz linux-cache --section base --fetch
python3 yingtian.pyz linux-cache --fetch
python3 yingtian.pyz linux-cache --json
python3 yingtian.pyz make-kit --contents full --dest Yingtian-full
python3 yingtian.pyz check-kit Yingtian-full
```

完整 Linux 缓存约 **2.52 GB**。`linux-cache` 默认检查 `.work/deploy/linux-cache/`，可用 `--dest` 更改缓存位置。`--from-dir` 可重复，复用其他目录里的同名文件。可分批选 `base`、`metadata`、`packages`。滚动仓库会替换 `latest` 和索引，旧包也会下架。缺失时保留能通过核验的文件，使用可信的同版本缓存补齐。不要为了通过检查而改摘要。

[Linux 软件清单](linux.lock.json) 记录一次特定日期的解析结果。基础压缩包对应上游构建器的 `--tarball` 输入。额外缓存用于离线复验和研究，**上游在线构建器不会自动使用这 613 个包**。实际安装仍可能需要联网，软件选择也可能不同。

`make-kit` 只从本机复制。默认 `tool` 只有代码、说明、示例和 Mac 启动脚本。`apps` 加入三份上游发布文件，`full` 再加完整的 Linux 缓存，另占约 2.59 GB，可用 `--pool` 指定 Linux 缓存。无需额外副本时直接用原缓存。`check-kit` 只核对创建时声明的文件，保留使用后生成的内容。请用可信的同版本源码或程序核对，随包附带的清单无法单独证明来源。**请勿公开使用过的目录、第三方安装文件或私人备份。**

## 拿到平板后的顺序

### 1. 只读扫描

准备 [Android SDK Platform-Tools](https://developer.android.com/tools/adb) 和已在平板上授权的 ADB 连接。工具通过本机 ADB 端口 5037 工作。`adb` 可在 PATH、Android SDK 环境变量或标准的 Mac / Linux SDK 安装目录内。工具不主动配对无线设备。

```sh
python3 yingtian.pyz devices
python3 yingtian.pyz scan --output before
```

多台设备同时在线时用 `devices` 列出的临时编号，例如 `scan --transport 3 --output before`。所有涉及安卓的命令都支持 `--transport`。连接变化会中止当前操作。报告不保存序列号、Wi-Fi 名称、完整应用列表或原始 ADB 输出。固件、内存、存储、图形特征和使用状态仍属于设备信息，分享前请检查。

在同一次扫描中，`plan.json` 和报告页会在能取得完整数据时给出 GPU 分类、引导锁多项属性是否一致和米粒运行条件。原始 Vulkan 报告不会写盘。`device.json` 为便于复查只保留两项能直接比较的能力读数。`review` 和 `gpu-check --scan` 无法从它还原其余项目。若启动属性相互矛盾，先保留未知结论。解锁也不保证有独立内核、可用驱动或可启动镜像。

```sh
python3 yingtian.pyz gpu-check --device
python3 yingtian.pyz gpu-check --scan before/device.json
```

已持有同一设备同次启动的原始 `vkjson` 和[独立探针输出](../continuity/features/README.zh-CN.md)时，可在电脑离线执行 `python3 yingtian.pyz gpu-check --vkjson device.vkjson --probe probe.ndjson`。如果缺少同一轮的探针，可以省略 `--probe` 并保留冲突。每个 GPU 分开判断。原始报告可能含设备信息，请勿上传。

### 2. 另存作品，先验证，再试恢复

先从绘画应用导出作品至一个新目录。不要把唯一一份作品留在平板里。

```sh
python3 yingtian.pyz backup --device Documents/画稿导出 --dest Yingtian/first-copy
python3 yingtian.pyz verify Yingtian/first-copy
python3 yingtian.pyz restore Yingtian/first-copy --dest Yingtian/try-open
python3 yingtian.pyz restore Yingtian/first-copy --to-device
```

最后一条仅预演。确认需要回传后，再加 `--apply`，它会在安卓 `Documents` 下创建随机命名的目录，回读并核对全部文件。建议先在电脑上打开试恢复的作品，保留原件。

- 安卓只接受 `Documents`、`Download` 或 `Pictures` 下明确指定的子目录。电脑或 Linux 端可用 `backup --local ./my-export --dest Yingtian/second-copy`。
- 只处理普通文件与目录，最多 10,000 个条目。不备份应用私有数据、系统、文件权限、链接和扩展属性。忽略普通的 Finder 元数据和导出源的 `.nomedia`。拒绝其他隐藏项、常见密钥文件和名称冲突。请自行确认作品里不含敏感数据。
- **备份为明文。** SHA-256 用于发现意外损坏，不能防止能同时改写文件和摘要的人。中断时保留原件和未完成目录。使用新的目标重试，不要合并、覆盖或把半份备份当成完整副本。

### 3. 明确选择是否首次安装 APK

```sh
python3 yingtian.pyz install idroid
python3 yingtian.pyz install switcher
```

这两条均为预演。`install idroid --apply` 和 `install switcher --apply` 分别对主用户首次安装 **一个普通 APK**。真实执行会检查机型、架构、主用户、系统服务、空间与包状态，禁止替换，完成后核对版本和设备上的 APK 摘要。已有相同文件则跳过。无法确认、已有其他版本或安装中断时，先重新扫描，不自动卸载、降级或重复写入。不要把应用安装成功看作客体系统启动成功。

### 4. 在对应的系统里做验收

在 iDroid 内保持自动驱动选择，先看设备自检。若画面异常，将应用导出的诊断 ZIP 保存到电脑，运行 `python3 yingtian.pyz idroid-log idroid.zip`。程序只解析允许的条目，不解压文件到磁盘，不打印原始日志。原 ZIP 可能含隐私信息。

两次都用相同设备、版本、分辨率和窗口内容。若应用提供显示选项，仅改这一项后分别导出原始诊断包。`auto` 也可能走 Reader。看不到明确的交付记录时保留未知。日志不能提供持续帧率或证明画面没有损坏。

```sh
python3 yingtian.pyz idroid-log first.zip --compare second.zip
```

在已正常启动的 Linux 里，用普通账号将单文件工具拷入可写目录。使用 Linux 自己的 Python。

```sh
python3 yingtian.pyz linux-session
python3 yingtian.pyz linux-deps
python3 yingtian.pyz linux-libs
python3 yingtian.pyz linux-graphics
python3 yingtian.pyz linux-check --pair --save sleep.json
python3 yingtian.pyz linux-review sleep.json
```

- `linux-deps` 比较已装名称和版本，区分未安装和版本不同，不自动降级。它不能保证软件运行正常。`--database` 也可指向电脑上已解开的 `var/lib/pacman` 目录，不执行目标镜像内的程序。
- `linux-libs` 查看 Venus 客户端所需的 `libdisplay-info` 版本和实际库的内部名称。Mac 上可用 `--lib-dir` 指向解开的 `usr/lib`。本次稳定版客户端要求 `.so.3`，原始组合只提供 `.so.4`。上游构建脚本会加兼容链接，工具仍会提示版本不同。另一组客户端直接要求 `.so.4`。详情见[加载和绘图对照](lab/README.md#graphics-and-sleep)。不建议自己按文件名改库。
- `linux-graphics` 通过 `vulkaninfo` 枚举设备，再通过 EGL/GLES2 单独绘制三帧并逐像素核对。只看到驱动名、Vulkan 设备或正确的离屏画面，均不足以证明桌面或游戏启用了硬件加速。
- `linux-check --pair` 需保留同一终端。先采样，完成一次合盖与开盖或运行并退出游戏，按回车再采样。`linux-review` 用原始前后计数重算结果。读不到或计数回退会标为未知。即使计数增加也请验证原窗口、触控、音频、网络及待机耗电。

若已有单个应用的 `WAYLAND_DEBUG=client` 文本，可用 `python3 yingtian.pyz linux-buffers client.log`。只读本地文件，不会启动应用或打开系统日志。窗口提交、合成完成和面板刷新要分开判断。日志可能含窗口标题及输入内容，勿在私人会话里广泛采集或分享。参见[记录范围](../continuity/wayland-trace.zh-CN.md)。

切回安卓后，手动解锁主用户，在原电脑目录运行下列命令。工具不会记住设备身份，需自己确认两次选的是同一台平板。

```sh
python3 yingtian.pyz return-check
python3 yingtian.pyz scan --before before/device.json --output after
```

若要核对作品，再给 `return-check` 同时传入 `--export` 和 `--backup`，分别指向原安卓导出目录和对应的电脑备份目录。用 `--require-network` 可要求每次采样都通过安卓的网络验证。

复查系统服务、Wi-Fi 开关、显示尺寸、电量、温度、空间与应用变化。Wi-Fi 开关不表示网络已通，几次读数也不能代表续航。请真实打开网页、画稿和项目文件，再测试键盘和笔。

## 退出状态

除交互向导外，子命令可加 `--json`。`0` 表示命令完成，报告中仍可能有阻碍或未知项。`2` 表示参数、连接、校验或执行失败。`3` 表示返回安卓未就绪、指定的米粒目录核验未通过、Linux 缓存不完整、`linux-libs` 未确认版本匹配，或 GLES 绘图未通过。`linux-graphics` 的返回值只判断绘图，仍须另外看 Venus 与 Vulkan 结果。`130` 表示手动中断。`--help` 列出参数。发现异常时保留当前状态，先看报告，不把安装或恢复命令反复重试。
