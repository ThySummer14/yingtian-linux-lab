# 让固件自己找到 Linux 启动盘

**在 ARM64 Mac 的 QEMU virt 上，我们从全新的 EDK II 变量环境启动 Arch Linux ARM，保存一份双图层测试画稿，再用不同内存页大小的 Linux 重新打开。** 全程没有运行 Android 用户空间。未使用小米启动加载器、平板硬件或真实分区。

[结果](observed.json)来自 11 次相互独立的冷启动。每次都从只读 FAT 卷的 `EFI/BOOT/BOOTAA64.EFI` 开始。[启动程序](loader.c)让固件从同一卷加载内核 `LINUX.EFI`，通过 [Linux EFI stub](https://docs.kernel.org/admin-guide/efi-stub.html) 传入 `INIT.GZ`。QEMU 不传 `-kernel`、`-initrd`、`-append` 或外置平板设备树。固件代码只读，变量只在单次快照内变化。

| 检查 | 实测 |
| --- | --- |
| 缺少内核、A72 配 16 KiB 内核、根盘标识错误 | 分别在 EFI 加载、CPU 页粒度检查和挂载系统盘之前停止 |
| A72 配 4 KiB、max 配 16 KiB | 两个 TCG 对照都进入最小 Linux 的 PID 1 |
| 建立磁盘 | 初始程序在隔离虚拟机中校验两份新建普通文件的标识、容量和全零内容，分别创建 3 GiB 系统盘和 128 MiB 画稿盘 |
| 五次进入桌面 | 系统盘只读。第一次用 4 KiB 内核保存 `layers.ora`，随后用两种内核各在 1200 × 800 和 3408 × 2272 读回。四次读回只挂只读盘，初始内存盘也没有画稿副本 |

[普通用户会话](session)使用 systemd、seatd、Sway、foot、Pixman 和虚拟显卡，UID 为 65534。串口、来宾状态和显示事件分开传送。[主机](screen.py)等到完整画面与参考一致才发虚拟按键 `n`，第二幅通过才发 `q`，终端关掉才发 F12。10 个整帧均验证通过。显卡刷新事件只用来触发读取，单个像素一致无法判定成功。传入 `--frames` 时额外校验整份 PPM，并把合成测试画面写入新目录。十次画面检查不代表平板刷新率。

[72 次性能对照](performance.zh-CN.md)区分固件菜单、串口和整帧核对的时间。观测仍保留随机源、固件模块、TPM、libbpf 与 EFI 分区标识等提示。后续的[原厂内核实验](../ufs/README.zh-CN.md)复用同一批虚拟盘。

## 复现

默认离线。重新实跑需 Apple 芯片 Mac、[Linux 6.18.71 两份内核](../stub/README.zh-CN.md)、[固定 Arch 归档和 QEMU 11.2.0](../../docs/vm.md)、[NDK r30](../panel/README.zh-CN.md) 及 [EDK II 固件](../uefi/README.zh-CN.md)。将同版本的 [变量模板](https://github.com/qemu/qemu/blob/v11.2.0/pc-bios/edk2-aarch64-vars.fd.bz2) 放在 `.work/uefi/`，与 `edk2-aarch64-code.fd.bz2` 并列。输入均按固定摘要核对。临时磁盘只存在于本次运行期间。

```sh
python3 -B -m continuity.boot
python3 -B -m unittest discover -s tests -p 'test_boot*.py'
python3 -B -m continuity.boot --run --output .work/boot-run.json --frames .work/boot-frames
python3 -B -m continuity.boot --verify .work/boot-run.json
```

可用 `--vm`、`--kernels`、`--firmware`、`--ndk`、`--qemu-root` 指定目录。输出使用新文件名。仓库仅含构建与实验代码、输入摘要和观测记录。
