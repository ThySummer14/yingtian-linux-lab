# 小米平板 9 Pro Max 的 Apple 系统项目索引

[交互索引](index.html) · [手机预览](phone.png) · [100 个仓库 CSV](data/repositories.csv) · [机器可读 JSON](data/repositories.json) · [驱动怎么选](../phase2/README.md) · [实验结果](../phase2/RESULTS.md)

**同一款平板上有社区作者运行 macOS 和 iPadOS 的记录。** 目前有直接证据的路径是 Android 应用 iDroid。其他机型的刷机教程、同一颗芯片的折叠屏视频和在 QEMU 中启动的命令行，不能证明零售版平板已独立启动完整 Apple 桌面。这里汇总的是 2027-01-01 的公开资料。我们没有在平板上复测。

打开本地 `index.html`，可按项目、芯片、分支或关键词筛选。页面的图表、搜索和切页可以离线使用。打开 CSV 或跳转到仓库内其他文档时请保留目录结构。打开作者页面需要网络。

[![交互索引的桌面预览](preview.png)](index.html)

## 四个起点

| 想看什么 | 从哪里开始 |
|---|---|
| 初次使用和上游能力 | [tiann/iDroid v0.15.1](https://github.com/tiann/iDroid/tree/666fa2a1caaedbe0404ad2f207abed73b1f880b3) 与[官方设备检查](../phase2/RESULTS.md#android-里真正跑了什么) |
| 这台平板的显示和帧率 | [TeslaZY 平板分支](https://github.com/TeslaZY/iDroid/tree/31e3dabffc3c66d01e780ddb2f755d787cf554b0) 与[作者的 58 份技术记录](data/xring-notes.csv) |
| iPadOS 主屏、图标与笔压 | [同机型报告 #5241](https://github.com/tiann/iDroid/issues/5241)、[另一份报告 #5637](https://github.com/tiann/iDroid/issues/5637) 和[图形提案 #5409](https://github.com/tiann/iDroid/pull/5409) |
| 独立启动进度 | [UniXNU-XRING](https://github.com/Iristar16/UniXNU-XRING)、[UniXNU 登记目录](https://github.com/UniXNU/UniXNU/blob/259c9acd044f58fecffc9ff9d530de89bfdf34a5/devices.toml)和[本仓库的虚拟机实验](../../docs/native-macos-and-subsystems.zh-CN.md) |

## 行为和数据要对应

**macOS 的流畅度取决于场景。** [15 组数据](data/macos-display.csv)保留了原场景、版本、限制和来源。举例说，作者在[早期 v0.14 的 A 组](https://github.com/TeslaZY/iDroid/blob/595a6b50062eaae84825f508bcba97b9d4be811c/docs/gpu/xring-o3-s12-v014.md)记录了 Safari 空白页拖窗 101.19 FPS 和科学计算器拖窗 27.88 FPS。两个场景的刷新档位和画面内容有差异。它们不构成 v0.15.1 的统一成绩。

**iPadOS 的日志记录交帧。** #5241 的完整记录含 2,440 个区间，原始 623 个区间已经包含在内。#5637 两份附件内容相同，去重后另有 120 个区间。在 0.95 到 1.05 秒的样本中，两组峰值分别为每秒 117 和 121 帧。样本混有静止与等待，记录的是交给 Android 应用的画面，不能据此给出持续实显帧率或笔延迟。[逐段数值](data/ipad-handoff.csv) · [统计与附件哈希](data/ipad-evidence.json)

**折叠屏和平板分开看。** ZyGame 的[演示](https://www.bilibili.com/video/BV1XCSgz4EJ2/?t=171)展示了 iPhone Duo。关于页为 1511，后来的 1536 是另一个版本。[30 个发行标签](data/foldora-releases.csv)对应九套图形补丁目录。两个发布文件的哈希来自作者声明。本轮没有下载或安装网盘 APK。平板分支与这些版本的源码差异见[八个版本对照](../README.md)。

## 检索范围

从 [12 个起点](data/scope.json) 检索了 4,132 个可读取的派生仓库和 31,323 个分支名。初筛结合中英文机型名、`yingtian`、`M367FC`、`Q81A`、玄戒、Mali、iDroid、UniXNU 等关键词，再查提案、分支、提交、锁文件和文档的引用。最终索引收录 100 个仓库，覆盖同机型、同芯片、依赖库、其他平板的对照方案及外接显示。每个条目保留固定提交、证据链接和许可线索。

这些计数仅代表当时能读到的内容。没有逐行审阅每个分支，也无法覆盖私有仓库、未公开的修改、已删除的分支和受限接口。部分项目没有明确许可，列为公开线索不会赋予再分发权。仓库可见、有人登记设备、启动过一次、可以日常使用分别需要独立证据。

| 数据 | 统计口径 |
|---|---|
| [初筛](data/queries.csv) 与[补查](data/supplemental-searches.csv) | 119 与 24 条检索记录。返回数量可能受接口限制，结果之间有重叠。 |
| [型号相关 PR](data/device-prs.csv) 与[显示及外设 PR](data/display-prs.csv) | 21 条加 8 条，#6338 重复，去重后为 28 条。前一组有 14 条已进入官方 v0.15.1 的历史。 |
| [图形库锁定版本](data/gpu-locks.csv) 与[补丁文件差异](data/gpu-patches.csv) | 25 项依赖记录、345 个跨分支文件差异。图形库相同不代表处理逻辑相同。 |
| [UniXNU 目录](data/unixnu-devices.csv) | 共 555 条登记，允许同机型多个项目。含 6 条玄戒 O1，没有查到明确的 O3 条目。独立的 O3 项目仍需单独追踪。 |

## 如何复算

从仓库根目录执行。默认完全离线，仅使用 Python 标准库，核对索引、设备目录、网页内嵌数据、PR 去重、应用交帧区间与本地链接。

```sh
python3 -B idroid/survey/verify.py
```

可选的 [inspect_public_logs.py](inspect_public_logs.py) 只读取本地已有的四份公开附件，按 #5241 原附件、补充附件、#5637 第一份、第二份的顺序输入。先按快照核对大小和 SHA-256，匹配后在内存里提取预定义字段。文件名可以不同。工作区不需要保留原始 ZIP。

```sh
python3 -B idroid/survey/inspect_public_logs.py 5241.zip 5241-followup.zip 5637-a.zip 5637-b.zip | python3 -B idroid/survey/verify.py --observed -
```

如已持有 1511 或 1536 文件，可以用 `python3 -B idroid/survey/verify.py --apk FILE.apk` 与作者公布的 SHA-256 比较。命令只读取文件。哈希匹配不能证明签名可信、源码与安装包对应或本机能够运行。

## English

This dated index covers 100 public repositories, 28 unique iDroid proposals, 555 UniXNU device entries and 58 O3 notes. Search the local [viewer](index.html) or read the [CSV](data/repositories.csv). Scope includes related devices and dependencies. Device registration does not establish a successful boot. The macOS measurements come from community reports. A frame handed to an Android app may never reach the screen. Run `python3 -B idroid/survey/verify.py` from the repository root to check the saved evidence offline.

本目录新增程序采用 [GPL-3.0-or-later](../phase2/LICENSE)。引用的仓库、说明和测试结果归各自作者，许可请以链接中的原项目为准。这里没有保存原评论账号、设备原始日志或第三方应用包。
