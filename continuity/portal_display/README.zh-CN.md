# 米粒缓冲区能交给 Portal 的 Hyprland 后端吗？

**目前只能在已知布局的合成样例中转换。实机部署仍应拒绝直接对接。** [原始清单互测](../portal/README.zh-CN.md)已经确认两边条目大小不同。这里再问两个问题。缩短清单会丢哪些信息？如果桌面跳过一帧，米粒能否看出来？

## 哪些情况必须停

- [MilinOS v1.0](https://github.com/Ginhui/MilinOS/releases/tag/v1.0) 的 `native_consumer.c:393–423` 默认写入 `modifier=0`，也会按条件填入 Android 句柄数据。单凭零值无法确定显存布局。原型只接受自己创建、已知为线性 SDR 的单平面文件。每项 100 字节转为 28 字节再补零，必须逐字节还原。任何槽的扩展区非零、重复指向同一文件、偏移或尺寸异常，整批拒绝。
- 米粒 KWin 的 `anland_format.h:14–35` 把格式 1 映射为带透明度的 ABGR8888。[Portal 的 Buffer](https://github.com/Retrorerr/Portal/blob/638ecea323189b2ed322d6ad7e5391c19e4124db/patches/aquamarine/Anland.cpp#L454-L464) 把它视为不透明 XBGR8888。只接受全部可见像素 alpha 为 255 的文件，交付前再查一次。格式 2、HDR 和未知布局均停。
- [Portal 的 render](https://github.com/Retrorerr/Portal/blob/638ecea323189b2ed322d6ad7e5391c19e4124db/patches/aquamarine/Anland.cpp#L1008-L1048) 会区分已画和跳过。直接把两种无 FD 的消息分别交给米粒的 `refresh_done`，它都返回 −1、清掉待处理标记，且没有切到备用路径。只有已画的文件变了。原型一次只允许一帧，要求状态为 0、有对应的绘制记录、槽位和会话一致、收到唯一的预期管道 FD 且信号已到。无信号时等待，异常则关闭本次会话。绘制记录和会话编号由测试进程提供，线上消息缺少这样的逐帧凭据。

## 证据和边界

[旧版](https://github.com/Retrorerr/Portal/blob/6d30af524a2e46c4ea2dcfb30134e4eebc47b717/patches/aquamarine/Anland.cpp#L762-L802)及上述新版分别重放原始 FD 接收、建槽与渲染调度。米粒侧复用原始清单收发、选槽、刷新和完成函数。匿名 socketpair 真正传递 FD。CPU 在回调中写临时文件，管道代替唤醒与同步，未运行 Hyprland、Android、GPU 或原生栅栏。

[每版记录](evidence.json)含 1、2、8 槽和三种布局，共 9 场、66 帧。每帧逐字节核对所有槽，含行尾和文件尾。另有 20 个清单拒绝、21 个帧拒绝及两个直连对照。52 场前后 FD 0–255 集合一致。[新版 Rust 尺寸函数](https://github.com/Retrorerr/Portal/blob/638ecea323189b2ed322d6ad7e5391c19e4124db/src/android/anland/protocol.rs#L192-L204)对 1021×5、4096 字节行距分别得到 20 KiB 和 32 KiB。两版测试都取两者较大值。这条实验限制无法推断玄戒 GPU 的分配要求。

## 离线重放

按[上一轮输入说明](../portal/README.zh-CN.md#离线重放)准备同一组 8 个固定文件、SDK、协议头和三份源码包。在仓库根目录使用 Python 3.9+、Clang、Clang++ 及 Rust。Mac mini 上 Python 3.9.6 和 3.12.16 各重放一次，输出逐字节一致。

```sh
python3 -B -m continuity.portal_display --inputs "$INPUTS" --release "$RELEASE" \
  --sdk "$SDK" --upstream "$UPSTREAM" | cmp - continuity/portal_display/evidence.json
python3 -B -m unittest discover -s tests -p test_portal_display.py
```

第一条命令校验摘要、提取选定源码并在临时目录编译重放。第二条只检查记录和失败条件。没有安装入口。
