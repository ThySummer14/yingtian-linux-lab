# 小米平板 9 Pro Max 的 iDroid 离线实验

[English](README.en.md) · [100 个仓库和社区证据](survey/README.md) · [GPU 选择指南](phase2/README.md) · [完整结果](phase2/RESULTS.md) · [复现命令](phase2/REPRODUCE.md)

2027-01-01 · 在 Mac mini 上复现 · [8 个源码版本](evidence/matrix.csv) · [源码提交](experiments/versions.json) · [30 个 Foldora 标签](experiments/foldora-tags.json) · [选取的 8 个上游 PR](experiments/current-prs.json)

**如果目标是先体验 macOS，基准选官方 v0.15.1，第二组对照选 TeslaZY 的平板分支。** 如果目标是定位 iPadOS 黑块，再单独比较 #5409。ZyGame 的视频适合确认分支、版本和折叠屏行为。它展示的是 iPhone Duo。没有零售平板参加本实验。

**第二阶段已在 Mac mini 上编译和运行。** 平板首次使用建议把 GPU 驱动留在「自动」。可直接打开[离线驱动指南](phase2/iDroid-GPU.html)，对照[官方 APK 的设备检查页](phase2/screens/mac-host-8192.png)，或查看[两条分支的完整实测与补丁](phase2/README.md)。这一阶段运行了 Gradle、Rust、ARM64 Linux 测试系统和临时 Android 模拟器。没有下载 Apple 系统固件，也没有在零售平板上启动 macOS 或 iPadOS。

## 第一阶段的版本筛查

[源码核验](evidence/sources.json)覆盖 8 个固定提交，逐个比对归档与 GitHub 目录中的 18,626 个文件条目，含跨版本重复。只解出研究所选的文本。少数版本的 `gradlew.bat` 遵照仓内属性用 CRLF 导出，归一化到 LF 后才与 Git blob 一致。第一阶段未执行 Gradle、安装应用或拉取 Apple 系统文件。

| 固定版本 | 支持本实验中的原尺寸选项 | 精确驱动黑条规则 | 本机自动优先 Reader | #5409 直接试套未通过 / 三方合并仍有冲突的文件数 |
|---|---|---|---|---:|
| [官方 v0.15.1](https://github.com/tiann/iDroid/tree/666fa2a1caaedbe0404ad2f207abed73b1f880b3) | 无 | 有 | 无 | 2 / 1 |
| [TeslaZY O3 v0.15.1](https://github.com/TeslaZY/iDroid/tree/31e3dabffc3c66d01e780ddb2f755d787cf554b0) | 有 | 有 | 有 | 4 / 3 |
| [TeslaZY O3 v0.14](https://github.com/TeslaZY/iDroid/tree/595a6b50062eaae84825f508bcba97b9d4be811c) | 有 | 有 | 有 | 3 / 2 |
| [TeslaZY O3 v0.13](https://github.com/TeslaZY/iDroid/tree/a3b4ed7d4594cd256a052f1613b988fa22d11755) | 有 | 有 | 有 | 5 / 3 |
| [O3 1511](https://github.com/zygame/iDroid_o3/releases/tag/o3-1511) | 无 | 无 | 无 | 4 / 3 |
| [Foldora O3 1536](https://github.com/zygame/iDroid_o3/releases/tag/o3-1536) | 无 | 无 | 无 | 5 / 3 |
| [#5409 原分支](https://github.com/yk5fp2w9bf-commits/iDroid/tree/fe8aa808880ce4274829775bb6dc4c1706758d42) | 无 | 有 | 无 | 0 / 0，移除末项再重放的阳性对照 |
| [PadDesk 38](https://github.com/stephenwzl/PadDesk/tree/f8c6eb45932aeb63636f97bbbc65da99e6f77c78) | 无 | 无 | 无 | 6 / 6 |

“无”仅指该处没有同一实现。PadDesk 另有自己的显存兼容策略。Reader 是 Android 的一种画面交付路径，缺少本机优先选择规则并不排除底层自动选用。#5409 一共涉及 11 个文件，表中计算有冲突的文件数，未按文件内冲突段数相加。

## 为什么平板分支和折叠屏分支值得分开试

**看清晰度需要两步。** 先运行各分支完整的 `MacDesktop.java`，给出 3408 × 2272 的输入和测试密度参数 320。自动选择均得到 2560 × 1706，指定宽度 1920 则得到 1920 × 1280。只有三个 TeslaZY 快照有本次检查的原尺寸选项，返回 3408 × 2272。[Java 输出](evidence/desktop.json) · [分支代码](https://github.com/TeslaZY/iDroid/blob/31e3dabffc3c66d01e780ddb2f755d787cf554b0/app/src/dev/idroid/panel/MacDesktop.java#L328-L364)

再把上一步的尺寸送入各自的 Go 模式函数，按上游测试的“最接近目标逻辑宽度”算法选候选。平板分支原尺寸模式能选到 1704 × 1136 逻辑桌面，底层 3408 × 2272。官方与两版 Foldora 以自动输入算到 1200 × 800、底层 2400 × 1600。仅在绕过第一步、直接提供 3408 × 2272 时，它们才得到 1680 × 1120 的候选。**这是程序给出的候选，真实桌面还会受系统保存的设置、屏幕参数和 CoreDisplay 决策影响。** 320 用于重放上游用例，并非实测物理像素密度。PadDesk 缺同一对 Go 函数与测试，未套用此算法。[Go 结果](evidence/scales.json) · [上游原始测试](https://github.com/tiann/iDroid/blob/666fa2a1caaedbe0404ad2f207abed73b1f880b3/tools/fwprep/launchd_test.go#L4324-L4381)

**检测能否启用 GPU。** [策略测试](evidence/policy.json)保留各提交原有的纯方法及上游 `checkAttempts`、`checkDriverOrder` 和存在时的 `checkReaderDefault`。提取了原方法，将周边 Android 资源和枚举表示简化为测试所需字段，没有运行整套 `GpuDriverTest`。给定系统驱动与 PanVK 都可选，首次自动选择先尝试系统驱动。旧记录有效时可优先尝试 PanVK。三个 TeslaZY 版本各跑 1,512 种模拟组合，只有 3 种命中 Reader，分别对应代号、型号及大小写变体，均须 macOS、系统驱动且完整探测通过。这个数量不代表用户命中概率。官方已有[显式路径能力](https://github.com/tiann/iDroid/pull/6056)。

**检查黑条修复。** 按各版本锁定的 metal2vulkan 源文件，顺序重放涉及驱动表和对应测试的补丁。只识别 [#4580](https://github.com/tiann/iDroid/pull/4580) 的完整驱动字符串、厂商、版本范围和 `OptimalColorAfbc`，同一驱动名上的 `SeparateBgraLoad` 单独记录。Rust 测试文件随补丁重放，没有编译执行。Foldora 30 个标签对应 9 种补丁目录，1513 保留该规则，1514–1536 在第 100 项撤回。1511 和 1536 的额外区别是，后者已有 [#4850](https://github.com/tiann/iDroid/pull/4850) 的客体窗口表面偏好函数。它与上述 GPU 驱动规则作用不同。[精确规则](evidence/afbc.json) · [30 版重放](evidence/foldora.json)

**检查平板图形补丁。** 从 [#5409](https://github.com/tiann/iDroid/pull/5409) 提取两份原始补丁。核验 3 对依赖版本涉及的 32 个不同源文件内容，按本地各分支顺序重放所有触及这 11 个路径的更改。先用 `git apply --check` 逐个和整组试套。再以 PR 原分支应用前为共同基线，对每个文件以 `git merge-file -p --diff3` 仅读取输出。官方版唯一手工冲突在缓存的 `RUNTIME_VERSION`，官方为 2753，PR 的基线 2747 改到 2749。不能倒退覆盖官方缓存版本。Foldora 两版仍有设备和纹理代码冲突。没有替上游分配缓存号、写回合并文件、编译 GPU 或把补丁打进 APK。[逐文件试套](evidence/heap.json) · [三方对照](evidence/overlap.json)

**检查帧率浮层。** 1536 的 [CadenceRates](https://github.com/zygame/iDroid_o3/blob/157f153bc2d954e9d4f2ac7f9baeada8d9cc1bcf/app/src/dev/foldora/o3/CadenceRates.java) 和 PerformanceOverlay 纯计算方法，在一组虚拟计数下同时显示 Begin 120、Glass 60、Deliv 120 和 Mode 120 Hz。缺失呈现信号时显示横线，跨面板或计数回退跳过样本。启动路径的额外计数受 Duo 条件限制。另用上游 `present.py` 读取重叠窗口、重复缓冲区和未完成的呈现信号，在 120 Hz 的相同周期下正确区分 120、60、30 FPS。窗口不相接和周期变化都被拒绝。[浮层实验](evidence/overlay.json) · [模拟与原测试](evidence/host.json)

## 补查的 8 个 PR

以下是独立的上游提案，快照时均未合并。它们与相似功能的本地分支用不同提交，不能当作一次共同发布。[核对的源码与提交](experiments/current-prs.json) · [运行结果](evidence/pulls.json)

| PR | 本次在 mini 上检查了什么 |
|---|---|
| [#6281](https://github.com/tiann/iDroid/pull/6281) 与 [#6342](https://github.com/tiann/iDroid/pull/6342) | 两种原尺寸方案的 Java 测试、Go 启动模式模型均通过。#6342 还涉及独立外屏，未接显示器。 |
| [#6338](https://github.com/tiann/iDroid/pull/6338) | Reader 纯方法与上游目标测试通过，1,512 种组合中命中同样的 3 种，方法文本与平板 v0.15.1 相同。 |
| [#6339](https://github.com/tiann/iDroid/pull/6339) | 模拟低交帧 1,750 ms 后内屏请求从 120 降到 60 Hz，输入或恢复动画后回到 120。外屏和 30 Hz 限额按预期保留。未测实际耗电。 |
| [#6341](https://github.com/tiann/iDroid/pull/6341) 与 [#6344](https://github.com/tiann/iDroid/pull/6344) | 原始焦点、手势分类和键盘状态测试通过。未连接外设、建立 ADB 会话或修改权限。 |
| [#6340](https://github.com/tiann/iDroid/pull/6340) 与 [#6343](https://github.com/tiann/iDroid/pull/6343) | 核对 GPU 裁剪和 IOSurface 写回顺序的原补丁、路径与哈希。只做源码核对。 |

## 复核第一阶段

以下命令以仓库的 `idroid` 目录为工作目录。只关心怎么选驱动时，可直接在仓库根目录执行 `python3 -B idroid/phase2/replay_matrix.py`，仅需 Python 和 JDK 21。

只读保存的快照即可校验。第一阶段实验已在Mac mini 上以 Python 3.12、Git 2.54、JDK 21 和 Go 1.26 运行。工具和缓存都在项目的 `.work` 下，运行原理不依赖 Android SDK、ADB、Apple 账号或设备系统镜像。

```sh
python3 -B verify.py
```

在已备好缓存的目录重跑离线实验。使用普通 Python 模式以保留断言。执行时会重新生成当前快照的 JSON 结果。

```sh
python3 -B experiments/run.py
python3 -B verify.py
```

全新目录可先用 `python3 -B experiments/run.py --fetch`，另需 curl、网络及可用的 GitHub API 配额。首次取数是通过 GitHub 连接器、公开 API 和 GitHub 归档组合完成。没有在第二台空白机器上从零验证下载全过程。遇到受限接口可保留已核对的缓存再重试。

第一阶段统计只含选择过的主机测试，跨版本重复计数。8 个快照有 91 次 Java 测试类运行、92 个 Python 用例，另有 19 次 GPU 策略方法检查。Python 排除了改变临时文件权限的 `test_unreadable_file`。独立 PR 头另外运行 6 个 Java 测试类和 #6338 的策略检查。Go 取未改写的两个纯函数和上游启动测试，用独立输入补充验证。第一阶段没有完整运行项目 CI、Android ART、Rust 引擎、固件制备、系统启动、温度、耗电、手写或游戏实测。

## 许可和范围

`idroid/` 下新增实验代码采用 [GPL-3.0-or-later](phase2/LICENSE)。第三方材料保留上游许可，见[源码说明](phase2/vendor/README.md)与[补丁来源](phase2/patches/README.md)。本目录不改变仓库其他部分的授权。实验中的版本记录、测试截图和诊断摘要仅用于核对结果。请把个人设备导出的资料留在本地。
