# Portal 的 Omarchy 可以直接借用米粒显示服务吗

**验证的两个版本都不能直接混接。** Portal 为 Hyprland 提供私有 Aquamarine 后端。它和 MilinOS v1.0 都使用 Anland 名称，但米粒每个缓冲区的描述有 100 字节，Portal 只认 28 字节。两边的原始接收函数都在读完消息头后拒绝对方的清单。即使单独处理长度，跳帧和笔输入还需要转换。

对照 [Portal 首次直连版本](https://github.com/Retrorerr/Portal/commit/6d30af524a2e46c4ea2dcfb30134e4eebc47b717)、[本次核对的新版](https://github.com/Retrorerr/Portal/tree/638ecea323189b2ed322d6ad7e5391c19e4124db) 和 [MilinOS v1.0](https://github.com/Ginhui/MilinOS/releases/tag/v1.0)。[测试记录](evidence.json)来自 ARM64 Mac 上的离线程序，未启动平板、Hyprland 或 Android。两版 Portal 的原始 Rust 测试分别通过 15 项和 16 项。

## 逐层对照

| 环节 | 每个 Portal 版本的结果 |
| --- | --- |
| 控制消息 | 对照编号 2、7、9、10 和 16 字节屏幕信息。用米粒的发送函数与 Portal 的接收函数传递 5 个匿名管道端点，逐个回读成功。未运行完整 broker。 |
| 缓冲区清单 | 各测 1、2、8 个槽位。两套配对组合共 6 次通过，双向混接共 6 次全部拒绝。每次拒绝时，清单正文仍完整留在套接字里。实验关闭该连接，丢弃已收描述符。 |
| 帧完成 | 分开测试通知通道。Portal 发出 0 表示绘制、1 表示跳过。无栅栏时，米粒的 `refresh_done` 两次都返回 -1，已清除等待标记，未进入回退状态。带管道模拟的栅栏时能收到 FD。 |
| 手指与笔 | Portal 的 4 条手指记录和 2 条分帧标记能按米粒结构读回。另取 Portal 事件 13–16，各从空白会话单独送入米粒笔采样器，4 条都返回 -1。 |
| 方向与取消 | 四种 Android 方向提示配合预旋转，Portal 的 `uprightSize` 均恢复 1200×800。另在两个触点、笔尖与一个侧键按住时，连续两次调用抽出的断开处理语句，只产生一次对应的释放。 |

**以上各项独立注入。** 正常混接走不到后面的输入和绘制阶段。FD 只承载匿名管道，未测 GPU 图像导入或真实同步栅栏。方向测试核对宽高，未测画面朝向和笔尖是否对齐。取消测试替换了信号接收端和定时器，未运行真实桌面事件循环。

两边输入包都有 20 字节正文，以下编号的用途却不同。可对照 [Portal 的编码](https://github.com/Retrorerr/Portal/blob/638ecea323189b2ed322d6ad7e5391c19e4124db/src/android/anland/protocol.rs#L35-L66) 和米粒 KWin 源码包的 `kwin-source/anland/common/protocol.h` 第 104–122 行。

| 编号 | Portal | 米粒 |
| --- | --- | --- |
| 13 | 触控板滚动 | 笔的工具类型与能力 |
| 14 | 滚动结束 | 笔的位置与压力 |
| 15 | 笔的倾斜和距离 | 指定工具的倾斜和距离 |
| 16 | 笔的位置、压力、按键 | 提交该工具的一组采样 |

Portal 还用 19 传递显示变换。米粒 KWin 则在 `anland_backend.cpp` 第 609–647 行按输出变换反算逻辑坐标。不能仅凭触点数字相同判定旋转一致。另见 [Portal 的跳帧判断](https://github.com/Retrorerr/Portal/blob/638ecea323189b2ed322d6ad7e5391c19e4124db/src/android/anland/consumer.rs#L3594-L3603)、[发送实现](https://github.com/Retrorerr/Portal/blob/638ecea323189b2ed322d6ad7e5391c19e4124db/patches/aquamarine/Anland.cpp#L1023-L1040)和米粒消费端源码 `libdisplay_consumer/display_consumer.c` 第 423–467 行。真实混用的显示后果仍未知。

## 对玄戒 O3 的判断

- Portal [会话脚本](https://github.com/Retrorerr/Portal/blob/638ecea323189b2ed322d6ad7e5391c19e4124db/assets/portal-omarchy-session.sh#L36-L71)检查私有 `libaquamarine.so.15`。[GPU 脚本](https://github.com/Retrorerr/Portal/blob/638ecea323189b2ed322d6ad7e5391c19e4124db/assets/portal-omarchy-gpu.sh#L26-L51)依赖 KGSL 与 Freedreno。仅替换为适配米粒的消息格式，仍缺 Mali 可用的图形路径。
- [anZxKr 的 Fedora 45 工作流](https://github.com/anZxKr/anland-backends-builder/blob/70a93eea29da994459f89a6c324e8d2822415692/.github/workflows/hyprland-anland-fedora45.yml#L20-L42)取 [NEURAX-FX 的 legacy 分支](https://github.com/NEURAX-FX/anland/blob/d0e2769f4ba2f3f6b382de0b9ee6cde60c2e678b/common/protocol.h)，另有 [PanVK 暂存补丁](https://github.com/anZxKr/anland-backends-builder/blob/70a93eea29da994459f89a6c324e8d2822415692/patches/hyprland/hyprland-anland-gpu-staging.patch)。其基础头与 [SuperTurtleDev 的头文件](https://github.com/SuperTurtleDev/anland/blob/37638a307b64c85ae3d6e53b182e160efb570e3e/common/protocol.h)经编译核对，都采用 28 字节清单和米粒式笔编号。只验证了基础头，未构建 Fedora 补丁或验证 PanVK。
- 部署工具应把该组合列为**需要配套后端**。下一步可用米粒 SDK 的完整结构适配 Aquamarine，保留原生句柄信息，在接收画面前确认协议版本、笔事件和跳帧语义。实际导入还要通过 [Mali 的 EGL 检查](../milin_graphics/README.zh-CN.md)。

## 离线重放

在实验仓库根目录使用 Python 3.11+、Clang、Clang++ 和 Rust。本次用 Python 3.12、Apple Clang 21、Rust 1.101 nightly。无需 Cargo 下载依赖或安装 Portal。

1. 用 `python3 -B -m continuity.portal --urls` 列出 8 个固定的原始文件。将其按首列相对路径置于 `INPUTS`，保留原始字节。
2. 按[米粒实验的本地输入说明](../milin_wire/README.zh-CN.md#本地命令)准备 `SDK`、`UPSTREAM`、`RELEASE`。这里复用同一组经过核验的 C 头文件、收发函数和最小上下文。本项不需要 NDK。
3. 执行完整重放和记录检查。

```sh
python3 -B -m continuity.portal --inputs "$INPUTS" --sdk "$SDK" \
  --upstream "$UPSTREAM" --release "$RELEASE"
python3 -B -m unittest discover -s tests -p test_portal.py
```

重放先核验摘要，随后在临时目录提取[选定函数和语句](__main__.py)，编译自有测试程序。只在进程内创建匿名 `socketpair`，不连接桌面服务。记录检查单独验证测试覆盖与拒绝条件，不重新编译源码。
