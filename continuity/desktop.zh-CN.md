# 锁屏后还能继续写代码吗？

[English](desktop.md) · [stable 记录](evidence/desktop-stable.json) · [edge 记录](evidence/desktop-edge.json) · [图形路线对照](../comparison/README.zh-CN.md)

**在 ARM64 虚拟机里，两个版本都能接着编辑。** 当前建议把 `foot` 留作基础终端。即使 Venus 图形代理已经停止，它也能接着上次保存的文件工作。想用 Alacritty 时，先检查它能否持续显示画面，再决定是否使用客户端的软件显示选项。

| 在同一个 Hyprland 会话中依次进行 | 两组实验都观察到的结果 |
| --- | --- |
| Alacritty 加载 Zink / Venus，使用默认窗口显示方式 | 日志已经报出渲染器，但 Wayland 拒绝 `wl_surface.attach`，进程退出码为 1。 |
| 仅给上一步的客户端增加 `MESA_VK_WSI_DEBUG=sw` | Vim 跨三次锁屏和 `s2idle` 保留未保存的改动。保存 `print(6*7)`，核对 Git 暂存内容，Python 输出 `42`。 |
| 保存并关闭上一个终端，停止 Venus 测试服务，用 foot 重新打开同一文件 | 从 `7` 开始继续修改，再跨三次休眠，保存 `print(6*8)`，Python 输出 `48`。 |
| 服务保持停止，Alacritty 改用本地 llvmpipe | 新进程重新读到 `8`，画面、文件、Git 暂存内容和输出 `48` 一致。 |

每组完成 6 次休眠，内核失败计数增量为 0。这组实验在存盘后关闭图形代理，下节单独测试未保存时连接中断的情况。客机使用 CPU 软件渲染，无法据此判断玄戒 O3 的硬件加速、帧率、合盖行为、待机耗电或断电后数据是否还在。

## 如何确认编辑过程没有中断

- [客机脚本](guest/edit.py)用虚拟键盘向真实 Vim 输入替换命令及 `ZZ`。同一段编辑中，焦点必须回到原窗口，进程号必须相同。每一步都检查缓冲区内容、修改标志和磁盘旧文件。
- [Vim 观察脚本](guest/work.vim)按内容改变背景色。客机内的 `grim` 只在解锁时取样，每次从 768 个位置中至少找到 128 个目标色样本，允许每个颜色通道相差 6。每次唤醒先检查旧内容对应的颜色，再输入新数字并检查变色。公开记录不含屏幕截图。
- 解锁时先用 `r9` 验证按键有效。每次锁屏后，在休眠前和唤醒后各输入一次 `r9`。每组 12 次尝试都没有改变 Vim 内容。未收到锁屏通知、缺少解锁确认或出现延迟输入都会使实验失败。
- [内核计数器、RTC 中断和独立心跳](../mobile/clockcheck.py)共同确认休眠和唤醒。另核对 logind 通知、用户进程冻结、显示开关和桌面退出状态。背光、无线和触控外围设备由[客机模型](../mobile/sleep-init.sh)模拟。

## 如果还没保存就断掉图形连接

另一个[故障实验](guest/recovery.py)在 [stable](evidence/desktop-recovery-stable.json) 和 [edge](evidence/desktop-recovery-edge.json) 上各测了六个场景。实验先确认 Alacritty 里的 Vim 正显示未保存的 `print(6*7)`，再关闭虚拟机里的 Venus 服务。如果窗口仍有焦点，发送 `Ctrl-L` 请求重画。Alacritty 每次都自行收到 `SIGABRT`，Hyprland 仍可使用。这里的 `.swp` 是 Vim 的临时恢复文件，与 Linux 的内存交换分区无关。

| 保护方式 | 观察到的结果 |
| --- | --- |
| 无交换文件，也未执行 `:w` | 原文件保留 `0`，没有可用的交换文件。 |
| 禁用交换文件，先将 `5` 写盘，再改为 `7` | 磁盘上仍是最后明确保存的 `5`。 |
| 普通交换文件、手动 `:preserve`、更频繁地刷新交换文件 | 在终端退出后，三种场景的 `vim -r` 都把 `7` 恢复到另外的文件，原文件仍是 `0`。 |
| 在 tmux 中编辑，禁用交换文件 | 在 foot 中重新连接，保留原 Vim 进程和未保存的 `7`。又经历一次锁屏、休眠和唤醒后改成 `8`，保存并运行得到 `48`。 |

**看到 `.swp` 还不能证明最新内容已经写入。** 在最后一次操作后等待 400 毫秒，复制一份交换文件，再模拟图形连接中断。Vim 默认的 `updatecount=200`、`updatetime=4000` 产生的早期副本缺少数据块，恢复报 `E309`。执行过 `:preserve` 或使用 `updatecount=1`、`updatetime=250` 的副本都能直接恢复到 `7`。这是小文件的对照实验，频繁写入对速度和耗电的影响还需实测。

建议先在 `tmux new -s code` 里启动编辑器。图形终端退出时，若原来的 Linux 会话仍运行且桌面可用，可从 foot 执行 `tmux attach -t code`。切换系统前先用 `:w` 保存到自己的项目目录，再把重要文件备份到另一个设备。tmux 无法让进程跨系统重启继续运行。[tmux 文档](https://github.com/tmux/tmux/wiki/Getting-Started)

保留 Vim 的 `swapfile`。如需保留未完成内容又暂时不想覆盖原文件，可以执行 `:preserve`。确认旧编辑器已经退出后，对自己项目中可信的交换文件执行 `vim -r demo.py`，把恢复结果用 `:write recovered.py` 写到新文件并核对差异。交换文件可能包含未公开的内容，别把它提交到公共仓库。[Vim 恢复文档](https://vimhelp.org/recover.txt.html)

## 复现与范围

从仓库根目录运行。这些命令只读已保存的记录，用 Python 3.9 以上版本即可离线执行。

```sh
python3 -m continuity.desktop
python3 -m continuity.desktop_recovery
python3 -m unittest discover -s tests -p test_workbench.py
```

重跑时先按[对照实验](../comparison/README.md#rebuilding-the-linux-tests)准备 ARM64 客机和两组图形包。另需 [Linux 缓存](../deploy/lab/README.md#linux-transaction)中的 `alacritty-0.17.0-1-aarch64.pkg.tar.xz`，`--pool` 指向存放该文件的目录。故障实验还需要同一缓存中的 `tmux-3.8_b-1` 和 `libutempter-1.2.3-1` 两个 ARM64 软件包。工具校验 SHA-256，每次在 `.work/results/` 下新建目录。不要在宿主机或平板直接执行 `guest/` 下的脚本。

```sh
python3 -m continuity.desktop --track stable --pool .work/deploy/linux-cache
python3 -m continuity.desktop --track edge --pool .work/deploy/linux-cache
python3 -m continuity.desktop_recovery --track stable --pool .work/deploy/linux-cache
python3 -m continuity.desktop_recovery --track edge --pool .work/deploy/linux-cache
```

两组固定了 [BoomJY 的客户端参数](https://github.com/BoomJY/MiPad9_PM_Omarchy_InBLLock/blob/aa31162033b2742ee28d9b587c0bdc806160958c/scripts/o3-drm-session#L278-L307)、Omarchy 的[平板](https://github.com/omacom/omarchy/blob/854aa42cf152c425b29e6eb726f00012027e9c99/default/android/xiaomi-yingtian/usr/lib/systemd/system-sleep/loa-sleep.sh)和[芯片](https://github.com/omacom/omarchy/blob/854aa42cf152c425b29e6eb726f00012027e9c99/default/android/xring-o3/usr/lib/systemd/system-sleep/xring-sleep.sh)休眠脚本，使用同一个本地 llvmpipe 合成器。stable 使用 Mesa 和 virtio 客户端 `26.3.1-1` 及[发行版兼容链接](https://github.com/BoomJY/MiPad9_PM_Omarchy_InBLLock/blob/aa31162033b2742ee28d9b587c0bdc806160958c/scripts/build-rootfs-inner.sh#L167-L170)，edge 使用 `26.3.1-8`。`LIBGL_ALWAYS_SOFTWARE=1` 允许在这台纯 CPU 客机上进行对照。实验仅使用虚拟硬件和临时工作目录，尚未验证小米平板或 Android 图形服务切换。
