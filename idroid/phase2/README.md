# 小米平板 9 Pro Max 上的 iDroid 应该怎么选 GPU

**初次体验先用官方 v0.15.1，GPU 驱动保持「自动」。** 两条分支在本次模拟的 O3 新装条件下都先试系统自带的 Vulkan 驱动。想要原生尺寸桌面、比较拖动窗口时的停顿，再用 TeslaZY 的 O3 平板分支做同场景对照。无须事先下载一堆驱动。

[交互指南](iDroid-GPU.html) · [手机预览](screens/viewer-mobile.png) · [实验详情](RESULTS.md) · [复现步骤](REPRODUCE.md) · [全部候选补丁](patches/README.md) · [8 个版本的筛查](../README.md) · [English](../README.en.md)

2027-01-01 快照。实验在 Apple Silicon Mac mini 上完成，使用 Android 模拟器、Linux ARM64 测试环境和源码。**没有零售平板参加，没有启动 macOS 或 iPadOS 客体。** 仓库不分发安装包、Apple 系统、驱动二进制或 SDK。

## 先看一眼

把 [iDroid-GPU.html](iDroid-GPU.html) 下载到电脑或从克隆的仓库直接打开。GitHub 文件页显示源码。单文件已内嵌数据和截图，可断网使用。选择系统、驱动偏好和历史状态，查看可能的尝试顺序。页面也能在本地检查诊断文本和 Vulkan 信息。

[![离线指南的电脑视图](screens/viewer-desktop.png)](iDroid-GPU.html)

这个页面演示 16 GiB 输入、包内具备完整备选组件的情况。改变选择只会更换示例，实际设备还要通过驱动探测。完整矩阵还包括 6、8、12 GiB 和不同打包方式。

## 它需要虚拟机吗

按 [iDroid 的说明](https://github.com/tiann/iDroid/blob/666fa2a1caaedbe0404ad2f207abed73b1f880b3/README.md#L92-L106)，平板继续运行 Android。iDroid 是普通应用，利用两边都用 ARM64 的条件，让 Apple 系统的用户程序直接在处理器上执行。`ikernel` 在应用里处理这些程序原本交给 XNU 的请求，图形组件把 Metal 操作转给 Vulkan。默认体验无须刷掉 Android、解锁启动加载程序或获取 root。

这条路径没有启动一台完整的虚拟 Mac。我们另外使用 Android 模拟器和 QEMU 检查各组件，能验证驱动选择、部分渲染结果和系统接口。它们无法重现平板上的 Mali 驱动、原厂屏幕或真实桌面负载。

## 什么时候值得手动选

| 你看到的情况 | 建议 |
|---|---|
| 首次使用，或刚更新系统和应用 | 先让「自动」跑完设备检查。设置项在「设置 → 显示与图形 → GPU 驱动」。部分构建没有打包其他选项。 |
| 能进桌面，想更清晰或拖窗口更稳 | 保持相同分辨率、驱动和刷新率，先比较两版的默认画面传递方式。再单独测试原尺寸。 |
| 画面黑条、闪烁、崩溃或检查失败 | 留下应用版本、系统版本、当前驱动摘要和具体动作。核实机器实际用了哪条路径，再考虑对照。 |
| 已排除设置和版本差异，包中有 PanVK | 可以额外做一次 PanVK 对照。记录它是否真的启动成功，异常时切回「自动」。Turnip 面向高通 Adreno，O3 的 Mali 不建议手动选它。 |
| 只有缓存记录或别人机器的截图 | 先确认记录是否属于本次安装。历史偏好、通过探测、真正启动和流畅度是四件事。 |

「自动」会尝试启动图形服务，并记住成功的选择。它不会把所有驱动跑一遍再按帧率排名。安装时间、系统构建指纹或模式改变后，旧选择不能直接沿用。PanVK 自动参选还取决于打包情况以及 `/dev/mali0` 或 `/dev/mali` 能否被应用看到。手动选择也可能回退。macOS 上次出现特定设备丢失记录时，代码还能提前尝试包内的 Turnip。这不代表它适合 Mali。[探测](https://github.com/TeslaZY/iDroid/blob/31e3dabffc3c66d01e780ddb2f755d787cf554b0/app/src/dev/idroid/panel/Gpu.java#L403-L439) · [备选顺序](https://github.com/TeslaZY/iDroid/blob/31e3dabffc3c66d01e780ddb2f755d787cf554b0/app/src/dev/idroid/panel/Gpu.java#L575-L673) · [缓存条件](https://github.com/TeslaZY/iDroid/blob/31e3dabffc3c66d01e780ddb2f755d787cf554b0/app/src/dev/idroid/panel/Gpu.java#L741-L775)

## 平板分支到底改了什么

- **驱动顺序相同。** 对比 [官方 2,880 行](reports/matrix-base.csv) 和 [平板分支 2,880 行](reports/matrix-t15.csv)，同一输入所得尝试顺序全部相同。这里比较的是两个固定版本、指定的输入组合。
- **部分画面走另一条路。** 1,008 组的首选画面传递标记有差异。平板分支识别 `yingtian` 或 `M367FC`，在 macOS、系统驱动和完整图形能力同时满足时优先走 Reader。Reader 负责交付画面，不用另装。iPadOS 和降级路径不触发这条特例。[原代码](https://github.com/TeslaZY/iDroid/blob/31e3dabffc3c66d01e780ddb2f755d787cf554b0/app/src/dev/idroid/panel/Gpu.java#L108-L126)
- **少数修正依赖精确版本。** 作者记录的 O3 系统驱动在两版都命中 `OptimalColorAfbc`，平板分支还命中 `SeparateBgraLoad`。只看到 `r56p0` 无法确认。系统更新后条件可能变化，无需为匹配实验保留旧系统。[11 组版本判断](reports/profile.json)
- **高刷新率要看实际交出的帧。** 作者早期 S10 的 Safari 跨窗片段中，Reader 与 AHB 直送分别为 56.88 和 52.48 FPS，超过 20 ms 的间隔占 14.86% 和 27.24%。同一轮屏幕采样是 120 Hz。其他应用可明显更慢。这是[作者的特定场景](https://github.com/TeslaZY/iDroid/blob/31e3dabffc3c66d01e780ddb2f755d787cf554b0/docs/gpu/xring-o3-reader-comparison.md)，不能据此推断本次两版的真机帧率。

## 自己复核

从仓库根目录执行。前两条只需 Python 标准库。第三条用 JDK 21 编译提取的 Java 方法，实际重新计算 5,760 组选择。第四条用两段合成数据演示同样 60 FPS 如何产生不同的卡顿感。

```sh
python3 -B idroid/verify.py
python3 -B idroid/phase2/verify.py
python3 -B idroid/phase2/replay_matrix.py
python3 -B idroid/phase2/frame_check.py --demo
```

[macOS 设备检查截图](screens/mac-host-8192.png) · [iPadOS 设备检查截图](screens/pad-host-8192.png) · [驱动、诊断 ZIP 和帧间隔工具](REPRODUCE.md) · [需要真机确认的问题](RESULTS.md#还需要真机确认)

测试里也有失败。[原始结果和复测](RESULTS.md)都保留了。保存的记录通过一致性校验，只说明数据符合这次实验的观察。任何候选补丁都还不能据此推断会消除真实平板的黑块。
