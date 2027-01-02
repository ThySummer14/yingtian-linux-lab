# Portal 切到竖屏后，笔尖还对得上吗？

**GNOME 竖屏启动和运行中转屏要分开测。** [新增 Mutter 补丁的版本](https://github.com/Retrorerr/Portal/commit/6f2af3c2ee21c4ab08139e09f86830f571fe5b60)与[紧接着的窗口修正](https://github.com/Retrorerr/Portal/commit/e82680ff0bdaa26f3780369db493b6ed45c80449)各重放了 13 组。下表取方向提示 90°、目标窗口 2272×3408，上一帧如有则为正向 3408×2272。

| 条件 | 交给 Mutter 的缓冲区 | 显示事件 19 的值 | 超出模拟逻辑画布的笔尖 |
| --- | --- | --- | --- |
| 旧版冷启动 | 3408×2272 | 3 | 1/7 |
| 新版 GNOME 冷启动 | 2272×3408 | 0 | 0/7 |
| 新版 GNOME 原窗口宽高恰好互换 | 3408×2272 | 1 | 1/7 |
| 同一互换，模拟设置 `prerotate=0` | 2272×3408 | 0 | 0/7 |

[新版的窗口函数](https://github.com/Retrorerr/Portal/blob/e82680ff0bdaa26f3780369db493b6ed45c80449/src/android/anland/consumer.rs#L552-L645)先为 GNOME 选正向。若旧窗口宽高恰好互换，它又会套用上次的 90° 或 270° 预旋转。收完缓冲区后不能换宽高，便暂时保留这个方向。换成 2272×3392 的普通缩放就没有触发。[Mutter 会跟随缓冲区更新显示尺寸](https://github.com/Retrorerr/Portal/blob/6f2af3c2ee21c4ab08139e09f86830f571fe5b60/patches/mutter/anland-48.7/0001-anland-paint-at-the-display-s-ticks-only-when-and-wh.patch#L738-L743)，[收到非零变换只给出警告](https://github.com/Retrorerr/Portal/blob/6f2af3c2ee21c4ab08139e09f86830f571fe5b60/patches/mutter/anland-48.7/0004-anland-touchpad-scrolling-pinch-pen-event-times-poin.patch#L302-L312)。

这里复用[米粒输入记录](../portal_input/README.zh-CN.md)的七点、笔压、侧键和 Portal 编码器，按[窗口坐标](https://github.com/Retrorerr/Portal/blob/e82680ff0bdaa26f3780369db493b6ed45c80449/src/android/app/run.rs#L536-L573)重放，独立编译 [Mutter 坐标换算](https://github.com/lfdevs/mutter/blob/543cedba4129f9ecaf3ab605f981cd6993fdd57d/debian/patches/anland/0009-backends-anland-Map-input-to-logical-output-coordinates.patch#L39-L76)和笔事件处理。手指与笔的位置相同，仍可能一起偏离画布。模拟画布为缓冲区的一半，原点 (13, 29)。首点 (426, 2769) 映到 (226, 1413.5)，横向缓冲区的画布下边界只有 1165。统计截至虚拟设备接收，未验证后续裁剪、实际画面或绘画软件。

**尚不能断言错位会持续。** 将模拟窗口设为就绪，按[源码](https://github.com/Retrorerr/Portal/blob/e82680ff0bdaa26f3780369db493b6ed45c80449/src/android/anland/consumer.rs#L2273-L2320)在模拟时钟 400、800 毫秒处复查。窗口查询返回目标尺寸时，第二次请求重建，重新调用尺寸函数得到正向。返回已分配的横向尺寸时，没有请求重建。这两种返回值是测试条件。真机应对照冷启动、原窗口转屏、窗口重建，记录窗口查询、首次缓冲尺寸和恢复后的首笔。未启动 Android、GNOME、KWin 或 GPU，也未接笔。此项没有解决[米粒和 Portal 直接混接的限制](../portal/README.zh-CN.md)。

## 本地候选补丁，待真机验证

[这处条件改动](gnome-window.diff)只在宽高互换时判断是否还需要猜方向。已选择 GNOME 且能找到 `gnome-shell` 时跳过猜测，显式 `prerotate=2` 保留原行为。只在临时目录编译候选函数，没有改设备设置、安装程序或提交上游。

[原版记录](evidence.json)保留不变。[候选版对照](candidate.json)中，4 组交换窗口从 1/7 越界变为 0/7，其余 9 组输出不变。另固定上一帧为正向横屏，组合两次各 4 种方向提示、2 种历史方向、3 种桌面选择和 3 种调优值。288 对中，默认 GNOME 的 32 对全部恢复正向，另外 256 对的窗口结果和输入包逐字节一致。覆盖默认、`0`、`2`，未测运行中改设置或文件读取失败。

## 重放

仓库根目录下前三条命令只需 Python 3.9+。完整重放还需要 Rust 2021、Clang 及 `--urls` 列出的 11 份原文件，按首列相对路径保存在 `INPUTS`。程序先验摘要，再在临时目录编译选定函数。无需联网、安装系统或运行上游脚本。

```sh
python3 -B -m continuity.portal_orientation
python3 -B -m continuity.portal_orientation.candidate
python3 -B -m unittest discover -s tests -p test_portal_orientation.py
python3 -B -m continuity.portal_orientation --urls
out=$(mktemp -d)
python3 -B -m continuity.portal_orientation --run "$INPUTS" --output "$out/original.json"
python3 -B -m continuity.portal_orientation.candidate --run "$INPUTS" --output "$out/candidate.json"
cmp "$out/original.json" continuity/portal_orientation/evidence.json
cmp "$out/candidate.json" continuity/portal_orientation/candidate.json
```

[完整记录](evidence.json)的 `parent` 和 `gnome` 指两个源码版本。`missing_shell` 和 `plasma` 只对照桌面选择逻辑，仍输入相同的 Mutter 接收器，未验证 Plasma。ARM64 Mac 上 Python 3.9.6 与 3.12.16 重放结果逐字节一致。
