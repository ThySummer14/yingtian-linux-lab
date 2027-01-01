# 拿已有的扫描记录核对 HXNU GSI

**如果记录显示 Bootloader 已锁定，就不满足 [HXNU Darwin 27.2 GSI 这次预发布](https://github.com/oosexgang/hxnu-mainline-kernel/releases/tag/gsi-27.2-20270101)的条件。** 未锁定也无法据此判定能否启动。上游提示部分设备会循环重启，测试系统的 USB 调试权限很高，请勿放入个人账号和密码。这些结论只针对本次 GSI，不改变 [iDroid App 和 Omarchy 的规划](../deploy/README.zh-CN.md)。

## 离线使用

在仓库根目录用 Python 3.9 或更高版本运行。无需平板、ADB 或联网。前两条用内置示例，最后一条把路径换成部署助手 `scan` 保存的 `device.json`。

```sh
python3 -B -m continuity.eligibility --demo
python3 -B -m continuity.eligibility --demo limited
python3 -B -m continuity.eligibility .work/first-scan/device.json
```

[核对工具](eligibility.py)复用[部署助手的记录校验](../deploy/plan.py)，只读文件并向终端输出，可加 `--json`。程序退出码 `0` 只表示已生成核对结果，`2` 表示参数或文件有误。演示记录即使从文件读入也会注明来源。文件可能过时或被编辑，格式校验无法证明它来自手中这台平板。机型不符、机型未知和模拟器都会单独提示。

| 检查项 | 怎么看 |
| --- | --- |
| 启动锁 | 读 `locked`。已锁定不满足要求，未知就保留为待确认，未锁定仅表示这一项符合说明。 |
| Android | [Android 12 对应 API 31](https://developer.android.com/about/versions/12/setup-sdk)。更早版本不满足要求。 |
| 空间 | 按 `free_kib` 的整数值判断。低于 27 GB 明确不足。达到 27 GB 但未到 27 GiB 时，单列单位差异。27 GiB 约为十进制 29 GB。即使空间充足，还要核实厂商系统能否用 DSU 启动该镜像，并为数据区 `userdata` 分配至少 24 GB。两项不能直接相加作为总门槛。 |
| 处理器和 Linux | 按这次发布说明，需 ARMv8.2-A，宿主 Linux 至少 5.4，支持指针认证时至少 5.13。扫描未包含完整指令与内核信息，不能把 ABI、单项 LSE、芯片名称或截图当作确认。 |

## 4 KiB 和 16 KiB 怎么看

这里的页大小指安卓宿主内核管理内存的基本单位。[扫描代码](../deploy/device.py)读取 `getconf PAGE_SIZE`。[小米的公开配置](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/b0fd01e5735d1c276e360a7b68480d9f4309d43c/xring-configs/6.18/kleaf/xring_build.bzl#L144-L150)允许不同的构建选项，单看机型无法确认零售系统采用哪一种。

在核对的两个固定提交中，[启动器](https://github.com/oosexgang/hxnu-mainline-kernel/blob/63930c348c4f4274aa4d85f96084ba36cde1b33d/gsi/host/launcher.c#L976)读取宿主页大小，[内存映射代码](https://github.com/oosexgang/hxnu-mainline-kernel/blob/94eea72791a46ef45beed8cf144c044858704dd1/osfmk/gsi/gsi_mmu.c#L40)设为 4096 字节，[启动检查](https://github.com/oosexgang/hxnu-mainline-kernel/blob/94eea72791a46ef45beed8cf144c044858704dd1/osfmk/gsi/gsi_start.c#L264-L268)遇到不符会停止。

因此，`page_size=4096` 仅符合这项源码条件，`16384` 或 `65536` 表示这份源码会在启动早期退出，缺失或异常读数保留为未知。工具将这点单列为 `fixed_source`。没有证据证明预编译镜像和上述组合完全相同，也不能用 iDroid 在 16 KiB 模拟器上的表现推断 HXNU 的结果。

## yingtian 很可能使用哪种页大小

[OS4.0.16.0](https://xmfirmwareupdater.com/hyperos/yingtian/stable/OS4.0.16.0.XBMCNXM/) 与 [OS4.0.21.0](https://xmfirmwareupdater.com/hyperos/yingtian/stable/OS4.0.21.0.XBMCNXM/) 的第三方固件记录和一份 [M367FC 用户运行日志](https://github.com/Era-Nova/oronix/issues/22)显示相同的 `6.18.21-android17-5-g805aa6adea19-abogki565292102-4k`。小米公开的 [4 KiB 编译配置](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/b0fd01e5735d1c276e360a7b68480d9f4309d43c/build/kernel/kleaf/impl/defconfig/arm64_4k_defconfig#L1-L4)添加这个后缀，[16 KiB 配置](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/b0fd01e5735d1c276e360a7b68480d9f4309d43c/build/kernel/kleaf/impl/defconfig/arm64_16k_defconfig#L1-L5)清空它。

因此这两版较有可能使用 4 KiB 页。构建名称、APK 对齐和 GPU 的页单位都不能代替设备读数。工具只接受本次扫描报告的 `page_size`。也可用[独立探针](features/README.zh-CN.md)交叉核对。系统更新后应重新读取。
