# 从安卓出发，带着作品和代码回来

[English](README.md) · [部署助手](../deploy/README.zh-CN.md) · [真机验收手册](../docs/retail-runbook.zh-CN.md)

**先保留 HyperOS。** 目标是在同一台小米平板 9 Pro Max 上画画、写代码，按需体验 iPadOS 或 macOS，并且能从中断中恢复。便携包 v0.2.0 已集成 GPU、米粒文件、画面日志和返回安卓检查。此目录保留原生探针和复现实验。参见[米粒和 Omarchy 对照](../docs/milin-and-omarchy.zh-CN.md)与[合成实验](reims/composition.zh-CN.md)。我们用 ARM64 虚拟机和安卓模拟器测试了若干环节，没有操作零售平板，也没有启动 Apple 系统。

## 独立启动

[交接清单](../docs/boot-next.zh-CN.md)列出了缺失的驱动依赖和下一轮操作。[自编 Linux](boot/README.zh-CN.md) 和[原厂 Linux](ufs/README.zh-CN.md) 都在虚拟机进入了 Arch。另见[玄戒驱动编译](bringup/README.zh-CN.md)、[UniXNU-XRING 分析](xring/README.zh-CN.md)和[探针交接](handoff/README.zh-CN.md)。

## 没有平板也可以试

从仓库根目录运行，使用 Python 3.9 以上版本。第一行检查本轮保存的主要实验记录。第二行用一台假设的平板演示各条路线的限制。两条命令都不连设备、不联网。

```sh
python3 -B -m continuity
python3 -B -m continuity --demo
```

## 看画面在哪里出错

从仓库运行 `python3 -B -m deploy.lab.display --output .work/display.html` 生成单个离线页面。打开后可以逐步查看小块重绘、清屏和笔迹。所有图都由参考数据重画，不含设备截图。

| 现象 | 可复现实验 | 仍缺的证据 |
| --- | --- | --- |
| 画面静止或消失 | [从自写 Metal 到安卓窗口](window/README.zh-CN.md)逐像素检查横竖屏，分别等清屏和释放通知 | 真实 Apple 窗口、实机系统驱动和显示面板 |
| 暂停后旧通知会误收当前画面吗 | [双进程实验](ipc/README.zh-CN.md)在第二帧重复第一帧的回收通知，再转屏和恢复送图 | 真机退到后台、销毁窗口、进程重连 |
| 手动改分辨率后不够清晰 | [#6278 前后](panel_size/README.zh-CN.md)分别运行 18 组输入。正式版有 10 组参数不一致，合并版均一致 | 实机清晰度、缩放和耗电 |
| 移动光标出现编号跳跃 | [TeslaZY S12](timing/README.zh-CN.md)区分客体编号和主机提交记录。[临时图像复用](transient/README.zh-CN.md)测了分配次数和读回 | 系统实际掉帧、温度和 GPU 占用 |
| 转屏后第一笔错位 | [Portal 的 GNOME 对照](portal_orientation/README.zh-CN.md)保留了失配和本地候选修正的两份记录 | 实机窗口重建后第一笔的位置，其他桌面需单独验证 |

## 哪条路线值得先试

| 用途 | 目前的证据 | 真机先检查什么 |
| --- | --- | --- |
| 安卓画画 | [返回检查](android.zh-CN.md)发现安卓服务仍在运行时屏幕可能已经熄灭。待机、唤醒和重启后都核对了导出目录，修改一个字节也能发现 | 先备份一份测试画稿并试恢复。解锁后打开图层、压感和撤销功能，确认还能正常画 |
| Linux 写代码 | [桌面实验](desktop.zh-CN.md)在两个 ARM64 软件渲染桌面上共完成 14 次休眠唤醒，24 次锁屏输入未改动 Vim。人为中断图形连接后，tmux 内的 Vim 还能从 foot 接回 | 先在[可用的 Linux 会话](../comparison/README.zh-CN.md)里运行小项目，保存并检查文件，再验证锁屏、合盖、唤醒和退出 |
| iDroid 跑 iPadOS 和 macOS | [官方图形库和实验服务](reims/README.zh-CN.md)在 4 组安卓模拟器环境完成整屏读回与重连，另 2 组因 Vulkan 功能不足被拒绝 | 先保留应用自动选择。检查图标、圆角、静止画面、多窗口拖动和旋转。流畅度要按应用分别看 |
| HXNU 的 iOS 实验 | [GSI 预发布](https://github.com/oosexgang/hxnu-mainline-kernel/releases/tag/gsi-27.2-20270101)要求已解锁的 Bootloader。源码还要求 4 KiB 宿主页，直连 Mali 使用的 JM 与小米 CSF 不同 | 若扫描显示已锁定，停止这条预发布路线的部署评估。该条件不影响前面几个工具的离线检查 |

Linux 常规编辑实验每组 6 次休眠，两组共 12 次。故障恢复后每组另做 1 次。桌面靠 CPU 渲染，外围设备有模拟成分。这里没有把各自独立的实验合并算成真实平板的系统切换。

[启动锁和独立内核](uefi/README.zh-CN.md)解释了为什么模拟器里 Linux 可以运行到第一个用户程序，平板上仍需确认启动入口和硬件支持。

## 拿到平板的第一天

1. 按[只读扫描流程](../deploy/README.zh-CN.md#1-只读扫描)选定已获授权的设备，把 `device.json` 留在本地。已有文件时，可以断网复查。示例中的路径换成实际保存位置。

   ```sh
   python3 -B -m continuity --scan .work/first-scan/device.json
   ```

2. 在安卓应用里导出一份可丢弃的练习作品，按[备份与恢复说明](../deploy/README.zh-CN.md#2-另存作品先验证再试恢复)保存到电脑，在新目录试恢复。工具无法读取绘画应用内部未导出的内容。不要用唯一的画稿试验。
3. [Vulkan 核对工具](vulkan.zh-CN.md)会区分缺少信息、明确不符和读数矛盾。部署助手的精简记录只含其中两项可直接比较的读数。已授权的平板可运行 `python3 -B -m continuity.vulkan --device`，在内存里核对 82 个条件。也可以离线读取本地 `vkjson`。必要时用[单独查询探针](features/README.zh-CN.md)确认三处冲突及实际页大小。
4. 进入 Linux 后，先用 `tmux new -s code` 再开编辑器。若只是终端退出，原 Linux 会话仍在，用 foot 执行 `tmux attach -t code`。切换系统前保存文件并备份，重启会结束 tmux 会话。
5. 回到安卓，手动解锁至主用户，运行 `python3 -B -m continuity.android`。需要比对作品时按[说明](android.zh-CN.md)加 `--export` 和 `--backup`。检查失败先保留原件，定位是屏幕状态、账号、输入、连接还是文件差异。最后用原应用验证画稿。

这些记录不能替代平板上的温控、续航、手写笔、声音、外屏与长时间使用测试。分享结果时不要上传画稿、私人路径、原始诊断包、设备序列号或系统镜像。

## 从 HXNU 借用了什么

[HXNU 的 GSI 文档](https://github.com/oosexgang/hxnu-mainline-kernel/blob/63930c348c4f4274aa4d85f96084ba36cde1b33d/doc/gsi/gsi.md#L1-L10)说明 XNU 可以作为进程借用原设备的 Linux 内核。它和安卓应用内的 iDroid 是两种独立实现。对这台平板而言，最有用的做法是把图形服务拆出来，用已知输入逐层检查。

- [启动和触控](port/README.zh-CN.md)给出了主机页、Mali 接口、横竖屏缩放和四指输入实验。[条件说明](eligibility.zh-CN.md)列出两版固件倾向 4 KiB 的证据，也说明为什么仍要实测。
- [Vulkan 绘制](graphics/README.zh-CN.md)先证实原版服务在准备共享缓冲区时遇阻，再单独检查整屏、局部更新和半透明圆角。分两次画和一次画必须得到同样的结果。
- [Reims](reims/README.zh-CN.md)直接使用 iDroid v0.15.2 中的 ARM64 图形库。版本不配套时只在临时目录试验少数接口。没有发布可安装补丁、重打包 APK 或改动上游。

[公开实机报告 #5241](https://github.com/tiann/iDroid/issues/5241)有 79 项符合目标要求、3 项互相矛盾。这个结果来自他人的系统驱动记录。我们自己的模拟器验证探针和测试流程，真机的显示故障仍要逐项复查。

## 图形错误要分开看

[官方 v0.15.2 所含的 O3 修正](https://github.com/tiann/iDroid/blob/416b5ad430f1c04372f9f898c2e93a744d14bb53/gpu/patches/metal2vulkan/Runtime-avoid-optimal-color-compression-on-one-Mali-.patch#L193-L231)针对精确匹配的一版 Mali 驱动，调整部分颜色纹理的压缩策略。上游在 macOS 拖动重叠窗口时看到黑条减少。这项调整可能增加内存带宽需求。用[版本核对](../idroid/phase2/README.md)判断设备驱动是否命中，不能只看芯片型号。

[我们复现了 #5409 的内存选择逻辑](heap/README.md)。当一张 Private 纹理需要独占一份内存，或者无法使用原内存池的类型时，v0.15.2 的尺寸查询被拒绝。提案可以选择独立分配，但当模拟输入没有任何可用的内存类型时，它也会选这条路。因此还必须观察真机是否真的分到了显存、画面是否恢复。

iPadOS 的图标丢失、静止时钟消失和卡片黑角要分别复测。[官方的图标缓存处理](https://github.com/tiann/iDroid/blob/416b5ad430f1c04372f9f898c2e93a744d14bb53/app/src/dev/idroid/panel/IconCache.java#L37-L59)能让图标生成进程在重建时使用 CPU。[社区记录](https://github.com/tiann/iDroid/issues/5241)中调整部分 Vulkan 扩展后，侧栏改善的同时也出现过新的按钮错误。保留默认设置和原图，先记录问题发生在移动、静止还是重新显示后，再一次改变一个条件。

[后续实验](allocation/README.md)在软件 Vulkan 上实际分配、绘制和回读。36 次里有 12 次被尺寸检查拦住，其余 24 次共检查 2,457,600 个像素，旧图、半透明边缘和混色都符合预期。其中部分条件由实验注入。另做的 [IOSurface 同步实验](order/README.md)说明，即便两份图都能分配，如果读取早于写回，另一份仍可能显示旧画面。

## Linux 出图失败时从哪查

- **程序刚上传数据就停了**　[MaliBridge 的内存类型表](memory_types/README.zh-CN.md)来自另一台 O3 手机。平板要另查[每种资源允许的内存类型](maskprobe/README.zh-CN.md)。在六组模拟器中，满足设备本地属性的类型有两个，但七种资源都只允许其中一个。
- **图已交到桌面却导入失败**　[米粒 KWin 备用路径的参数对照](native_buffer/README.zh-CN.md)固定同一个有效缓冲区，传扩展标志的 168 次都失败，改传原生缓冲区目标的 168 次都能读回。真机还要检查句柄转换和是否走到这条路径。
- **转屏才错位**　先竖屏打开空白练习画布，再横屏打开同尺寸画布并转到竖屏。两次都点四角、中心和两侧中点，记录第一笔是否偏移。固定应用、缩放和输入方式。这个对照能区分初始布局和转屏时的变化，不能证明哪个组件出错。

## 怎么判断 macOS 拖窗是否流畅

[官方 v0.15.2](https://github.com/tiann/iDroid/releases/tag/v0.15.2)已有 [AImageReader 显示选项](https://github.com/tiann/iDroid/pull/6056)。[TeslaZY 的 #6338](https://github.com/tiann/iDroid/pull/6338)提出在这款平板的原厂 Vulkan 驱动通过完整检查、运行 macOS 时优先用它。上游仍在评审。[实际代码的 336 组对照](route/README.zh-CN.md)显示，官方版仍以 `auto` 开始，提案和固定的平板分支才对上述组合选择 `reader`。

[作者早期的同机对照](https://github.com/TeslaZY/iDroid/blob/31e3dabffc3c66d01e780ddb2f755d787cf554b0/docs/gpu/xring-o3-reader-comparison.md)在 1704 × 1136 HiDPI 的 Safari 跨窗拖动中，超过 20 毫秒的显示间隔占比由 27.24% 降至 14.86%。这能帮助设计验收。到手后固定版本、缩放和窗口内容，分别记录移动、停止后、旋转后及待机回来时的画面。也要看按钮、图标、圆角和文字清晰度。早期片段无法代表新版、其他应用或整机续航。
