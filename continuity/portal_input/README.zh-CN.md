# 把米粒的一笔送到 Portal 的 Hyprland 后端

**这是一份不能直接安装的研究原型。** 已知输入一定来自 MilinOS v1.0，压力、倾角、距离三项齐全，且双方屏幕坐标已对齐时，原型能把一笔转换到两个 Portal 版本的 Aquamarine 事件处理代码。没有连接真实手写笔、触屏、显示服务或绘画软件。[原先的显示缓冲区和跳帧不兼容问题](../portal/README.zh-CN.md)仍在。

## 这一笔是怎样验证的

1. 从 [MilinOS v1.0](https://github.com/Ginhui/MilinOS/releases/tag/v1.0) 的 `anland-consumer-source.tar.gz` 取出 `TabletInput.java` 和 `MainActivity.java` 第 3665–3675 行的坐标换算。用 [Java 样本](Trace.java)模拟悬停、下笔、七个笔划点、两枚侧键、抬笔、离开、橡皮擦和取消。
2. 用 `native_consumer.c` 第 1735–1760、1837–1907 行的原发送逻辑组包。JNI 环境由[宿主测试](native.c)替代，原始收发函数通过进程内匿名 `socketpair` 传递事件。
3. [转换代码](adapter.hpp)只接受本次发送器使用的 **工具 → 位置 → 倾角 → 提交** 顺序，逐条交给米粒的 `anland_tablet_feed`。四条必须属于同一个工具，收到完整提交才向下游发送。手指同样要等到分帧标记，允许在两次完整笔采样之间穿插手指操作。
4. 调用 Portal 的 [Rust 编码器](https://github.com/Retrorerr/Portal/blob/638ecea323189b2ed322d6ad7e5391c19e4124db/src/android/anland/protocol.rs#L329-L472)，把笔轴、毫秒时间和工具状态送进另一个匿名通道。用 [6d30af5](https://github.com/Retrorerr/Portal/blob/6d30af524a2e46c4ea2dcfb30134e4eebc47b717/patches/aquamarine/Anland.cpp#L639-L715) 与 [638ecea](https://github.com/Retrorerr/Portal/blob/638ecea323189b2ed322d6ad7e5391c19e4124db/patches/aquamarine/Anland.cpp#L823-L960) 的输入读取、手指与笔事件分支，以及原笔状态处理函数验证。最终的桌面信号由[记录器](recorder.hpp)接收，未运行窗口管理器。

## 结果和限制

[两版记录](evidence.json)一致。每版测了四组 Android 方向提示，每组 12 个米粒笔样本，产生 11 次轴更新、4 次笔尖开关和 6 次按键开关。最后一次取消只释放状态。两个手指同时按下，其中一个移动、另一个抬起，取消时释放剩余手指。

下图按接收端归一化坐标在 16×16 网格连线，省略空白边缘。七个点的压力依次从 1/8 增至 7/8。两种画布尺寸为 768×512 与 512×768，测试覆盖缩放偏移和自动拉伸。方向提示 0°、90°、180°、270° 对应 Portal 的预旋转显示编码 0、3、0、1。**方向来自测试条件，米粒笔包本身无法证明方向。** 轨迹只核对逻辑坐标，未测 GPU 像素、实际面板旋转或笔尖偏移。

```text
########
#       #
#        #
#        #
#        #
#       #
########
#
#
#
#
```

每版还有 **32 组中断与异常控制**。先按住一支笔、侧键和两根手指，再引入缺帧、错误工具、时间倒退、旋转、窗口尺寸变化或混杂事件。所有控制都要求只释放一次并停用原会话。另有两组在开始前因方向未确认或几何尺寸不符而被拒绝。

- 不能按事件编号猜来源。Portal 的滚动和滚动停止与米粒笔事件共用 13、14。实验显式指定来源，拒绝 Portal 和未知来源，也拒绝了两条故意错标的滚动样例。实际接入仍需可信的通道绑定。
- 米粒的取消位与 Portal 的橡皮擦位恰好同为 4。代码分开处理取消和工具类型。取消时执行断开清理，普通离开时由测试显式触发离开回调。没有测量定时器延迟。
- 原型只支持单支活动笔。目标会同时发送三类轴信息，源缺任意一项就停止。真笔是否提供距离等数据尚未验证。手指包不含采样时间，记录器用 0 标记缺失。未验证掌拒、笔刷效果、窗口拖动、触摸取消后的绘画撤销或未保存文件恢复。

## 离线复现

沿用[上一轮的固定输入](../portal/README.zh-CN.md#离线重放)。把其中的 8 份源码根目录设为 `INPUTS`，并提供米粒的 `SDK`、`UPSTREAM` 和 `RELEASE`。本轮额外要求 `java` 和 `javac`。复现环境为 ARM64 macOS、OpenJDK 21、Python 3.12、Apple Clang 21、Rust 1.101 nightly。仅在临时目录编译选定源码，无需 ADB、root、Android SDK、安装包或联网。

```sh
python3 -B -m continuity.portal_input --inputs "$INPUTS" --sdk "$SDK" \
  --upstream "$UPSTREAM" --release "$RELEASE"
python3 -B -m unittest discover -s tests -p test_portal_input.py
```

第一条命令会重跑整条合成测试。第二条只检查已存记录，遇到方向、压力、按键或异常处理覆盖变化会失败。
