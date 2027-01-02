# 用小米更新包内核进入只读 Arch 桌面

**未修改的 yingtian Linux 6.18.21 内核能在 QEMU virt 上读虚拟 UFS，启动 Arch Linux ARM 并打开双图层画稿。** 这次没有启动 Android 用户空间、加载外部模块、调用小米引导程序或连接平板。虚拟机的 UFS、USB、串口与玄戒 O3 的实际控制器不同。

[前置实验](../boot/README.zh-CN.md)先用自编内核创建两块临时虚拟盘并写入测试画稿。再用[同版 OTA 中核对过的 ARM64 Image](../stock/README.zh-CN.md)替换虚拟 FAT 卷上的实验内核，仍由 EDK II 从同卷启动。固件能读启动卷，进入 Linux 后却缺少已加载的 virtio 块设备驱动。我们用原厂内核内置的 PCI UFS 驱动访问 [QEMU UFS 模拟器](https://www.qemu.org/docs/master/system/devices/ufs.html)，以 LUN 0 和 1 分别提供只读系统盘与画稿盘。

| 五次开机 | 预期和观测一致 |
| --- | --- |
| 无引导配置 | 测试用 PID 1 发现没有自己的标记，主动停止。没有声称内核必须依赖此标记才能启动 |
| 只有 virtio 存储 | 没有匹配的 UFS 控制器，也没有可用的 virtio 根盘 |
| 互换两块 UFS 盘 | 系统盘容量不符，挂载前停止 |
| 拔掉画稿盘 | 缺 LUN 1，挂载前停止 |
| 两盘正常 | 只读 ext4 进入 systemd、Sway 和 foot，虚拟键鼠操作画稿，检查两帧后关机 |

[初始程序](init)要求 QEMU 专用标记、虚拟机设备树和 EFI 环境，核对运行中配置及 [bootconfig](https://docs.kernel.org/admin-guide/bootconfig.html)。该内核不提供 devtmpfs，来宾用临时文件系统与 mdev 建立设备节点。挂载前按 PCI 路径、LUN、只读位、容量和块大小识别磁盘。USB 注册由内核事件通知。内核启动时和程序退出时都检查模块列表为空。系统报告的虚拟时钟默认值、缺失的 efivarfs、autofs4、libbpf 等提示保存在[记录](observed.json)中。

## 画稿检查

1. 普通用户通过虚拟 USB 键盘在终端按 `n`。只读画稿是自编内核保存的 41,959 字节 `layers.ora`，初始内存盘只含预期摘要。
2. [查看器](paint.py)解析两层并合成。鼠标点击隐藏彩环，然后按 `q` 退出。每次通过 [grim](https://man.archlinux.org/man/grim.1.en) 从 Sway 取回 960 × 640 的 RGB 帧，核对头、总长度和全部像素。主机另核对独立的[参考图摘要](../../tests/test_ufs.py)，匹配后才发送下一次输入。
3. 这是无物理显示输出的 Wayland 软件合成，未验证真机显示、GPU、触笔、Krita 或 Omarchy 日用。虚拟显卡的屏幕截图属于前置的自编内核实验。

一次 Mini 来宾微测对每幅相同的 1,843,200 字节 RGB 内容各交替比较 40 次。完整检查长度和头之后，用字节串 `endswith` 比较全幅，中位数 26.8 与 26.2 微秒。原来用 `memoryview` 逐项比较约 1,157 微秒。两种方式均不切片复制像素。此计时只含相等比较，内存可被重复使用，不含渲染、取帧和摘要计算。

## 复现

先准备[前置实验输入](../boot/README.zh-CN.md)。前两条只读本地记录，第三条会在临时目录重跑 11 次前置启动和 5 次原厂内核启动。`--parts` 指向[三份已核验片段](../stock/README.zh-CN.md)，也可以换为 `--fetch` 重新请求这三段。输出仅为摘要，不生成刷机包。

```sh
python3 -B -m continuity.ufs
python3 -B -m unittest discover -s tests -p test_ufs.py
python3 -B -m continuity.ufs --run --parts .work/stock --output .work/ufs-run.json
python3 -B -m continuity.ufs --verify .work/ufs-run.json
```
