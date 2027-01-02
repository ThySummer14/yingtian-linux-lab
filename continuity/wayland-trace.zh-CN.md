# 单个 Wayland 应用把什么交给了窗口

应用可能为光标或辅助表面创建共享内存缓冲区，同时给主窗口提交 DMA-BUF。桌面显示正常，也不能保证每个应用都走同一条路径。部署助手的 `linux-buffers` 读一份本地日志，分别统计创建请求、提交请求与可归到顶层窗口的提交。

## 使用

在 Linux 桌面用普通用户测试一个原生 Wayland 应用。使用空白文档或测试场景，只给该次启动设置 `WAYLAND_DEBUG=client`，把标准错误单独保存到此前不存在的本机私有文件。短暂操作后退出，等日志停止写入。不要对整个桌面开启调试，不要混入其他进程、服务端或以前的运行记录。

**原始日志可能含窗口标题、路径、输入内容和剪贴板数据。请勿上传或提交到仓库。** 只在本地检查自己的文件。任选一种方式运行，便携助手也可以选菜单 17。

```sh
python3 yingtian.pyz linux-buffers client.log
python3 -m deploy linux-buffers client.log --json
```

命令仅读本地普通文本文件，最多 64 MiB、50 万行，每行最多 64 KiB，同时跟踪至多 65,536 个对象。拒绝文件链接。只输出固定标签和计数，不显示文件路径、应用名、对象编号、参数、时间或日志片段。它不会启动程序、读设备或连接 Wayland 服务。

## 判断范围

- `buffers` 统计 `wl_shm_pool.create_buffer` 和 DMA-BUF 的立即创建请求、异步创建请求、创建事件、失败事件。创建共享内存池不算创建缓冲区。异步创建要等到**同一个**参数对象收到 `created`。立即创建也可能收到迟发的 `failed`，这时整体结论保留为未知。[Linux DMA-BUF 协议](https://wayland.app/protocols/linux-dmabuf-v1)
- `attach` 与 `commit` 是客户端请求次数。`submissions` 按同一表面配对，只计提交前最后一次非空挂接。空挂接可取消前一个，重复提交不会重算。缓冲区收到 `release` 后可以再次使用，在提交前销毁则来源标为未知。相同编号再次分配时不会继承先前对象的缓冲或窗口关系。[Wayland 核心协议](https://wayland.freedesktop.org/docs/html/apa.html)
- `window_submissions` 只计通过 `wl_surface → xdg_surface → xdg_toplevel` 明确关联的直接顶层表面。子表面、弹窗、光标和其他角色不自动算入主窗口。有些工具包把主要内容画在子表面，仍需单独核对。[XDG Shell 协议](https://wayland.app/protocols/xdg-shell)
- `state` 概括这份记录里的顶层提交。`dmabuf` 和 `shm` 各表示观察到一种路径，`mixed` 表示两种都出现过。查看 `windows` 可区分两个窗口各用一种路径和同一窗口混用。缺少配对证据或发现风险时返回 `unknown`，详见 `warnings`。

一款应用也可能同时建立几条连接。对象编号只在一条连接内有效，事件队列名和线程号无法可靠地区分连接。发现编号冲突、关键消息方向或格式异常、协议错误时，工具将三组配对统计置为 `null`，保留独立请求计数。未见冲突无法证明日志完整或来自单一连接。支持 libwayland 常见的 `@`、`#` 编号格式，无法认证日志真伪或识别所有裁剪、混合和改写。[libwayland 日志格式](https://github.com/wayland-mirror/wayland/blob/f2ecaa61a3a82944ae069de5413104ab7ba2109f/src/connection.c#L1559-L1661)

## 验证结果

这里参考了 [XRing O3 Droidspaces 项目的应用窗口实测](https://github.com/collegeming/xring-o3-droidspaces-package/blob/6a61f397004fb9dfd47be5f7fc94a4111cbe2d51/README.md#L130-L147)，进一步跟踪缓冲区是否被请求提交。在独立的 ARM64 Ubuntu 来宾中，使用 Weston 软件渲染和测试场景，分别采集四份客户端日志。下表仅代表这一次测试。

| 应用 | 共享内存缓冲创建 | attach / commit | 共享内存挂接并提交 | 直接顶层窗口的共享内存提交 |
| --- | ---: | ---: | ---: | ---: |
| weston-simple-shm | 1 | 31 / 32 | 31 | 31 |
| weston-simple-egl | 2 | 33 / 34 | 33 | 33 |
| Blender | 7 | 13 / 16 | 13 | 10 |
| Krita | 4 | 6 / 7 | 编号冲突 | 无法归属 |

四份记录均未出现 DMA-BUF 创建请求。DMA-BUF、失败、对象重用和混用等情况另外用合成日志覆盖，可在仓库根目录运行 `python3 -m unittest discover -s tests -p test_wayland_trace.py`。

在平板上还要单独核对应用实际渲染器、合成器是否导入缓冲、Android 消费端及恢复后的画面。[米粒的适配说明](https://github.com/Ginhui/MilinOS/blob/817ca748d4f0e8cfbce370f33eede49b8b4c4e31/porting/README.md#L47-L55)给出了合成器到显示端的核对方法。看到 DMA-BUF 提交请求不能证明硬件加速、端到端零拷贝、实际显示或帧率。只看到共享内存也不能断定应用内部完全使用 CPU 渲染。
