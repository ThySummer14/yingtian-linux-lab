# 玄戒 O3 串口、时钟和复位的 Linux 6.18.71 编译对照

小米公开源码里的 **6 个完整模块可以单独链接**。全组 11 个目标里，原版有 9 个能生成 ARM64 的 `.o` 对象，适配后 11 个都能生成。完整模块组仍有 10 处引用缺少 9 个符号，阻塞在内核模块的链接检查。还没有在平板上启动 Linux、验证串口输出或测试休眠。

这里的 `.o` 表示编译器和链接器可以把一组源文件合成对象。`.ko` 还需通过 Linux 的 MODPOST 检查，引用的内核和同组模块符号必须能找到。即使模块已经生成，启动顺序、时钟、复位、引脚和硬件状态也会影响设备能否工作。

## 为什么选这条串口

[公开 Q81A 合并树](../board/README.zh-CN.md)的 `serial1` 指向硬件 UART5，频率为 38.4 MHz，两个时钟编号依次为 150、148，复位编号为 63。[UART 设备树](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/b0fd01e5735d1c276e360a7b68480d9f4309d43c/xring-dts/xring_o3/soc/xring_o3_uart.dtsi)和 [O3 时钟驱动](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/b0fd01e5735d1c276e360a7b68480d9f4309d43c/xring-modules/drivers/clk/platform/xring_o3/clk-xring-cfg.c#L1296-L1327)能对上。时钟经过 UART4 共享的分频路径，最后追到 `clkin_sys`。静态树没有指定 `/chosen/stdout-path`。没有依据推断外接线位置。

[驱动](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/b0fd01e5735d1c276e360a7b68480d9f4309d43c/xring-modules/drivers/uart/xring_uart.c#L1858-L2002)用别名取到逻辑编号 1，对该编号申请硬件锁并使用名为 `VOTER_DOZAP_UART6` 的电源投票项。设备名、别名和投票名各自有含义。原始路径需要实机确认时钟频率有效、硬件锁申请成功、串口已注册，不能只检查驱动探测的返回值。

## 复现实验

默认只读核对 [结果](observed.json)和本仓库程序指纹。

```sh
python3 -B -m continuity.bringup
python3 -B -m unittest discover -s tests -p test_bringup.py
```

重编需要仓库的 [ARM64 实验 VM](../../docs/vm.md) 和 [内核编译依赖](../../kernel/inputs.json)已缓存，在支持 HVF 或 KVM 的 ARM64 主机运行。准备 [MiCode 固定提交](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/tree/b0fd01e5735d1c276e360a7b68480d9f4309d43c) 中 [158 个文件](sources.txt)，并使用 `continuity.board --run` 的 `--save-dtbs` 输出。环境变量分别指向源码根目录、设备树输出目录和已有的临时工作目录。结果文件必须是新文件。

```sh
python3 -B -m continuity.bringup --run --micode "$MICODE" \
  --dtb "$DTBS/pad-merged.dtb" --work "$WORK" --output "$WORK/result.json"
```

按 [yingtian 产品配置](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/b0fd01e5735d1c276e360a7b68480d9f4309d43c/xring-configs/6.18/o3_yingtian/BUILD.bazel) 读取 O3、平板和串口配置，用本仓库生成的 Kbuild 选择 49 个 C 编译单元。只读取 DDK 声明，不执行厂商构建脚本。这里使用自行选定的 [内核配置](kernel.config)，没有复刻 Android GKI 环境。4 核、5.5 GiB 的断网客体内用 GCC 16.1.1 编译 Linux Image 和模块，取本次生成的 4,885 条内核导出记录。核查方法参考 [Linux 外部模块文档](https://docs.kernel.org/kbuild/modules.html)。临时 5 GiB 编译盘随实验清理，主机只保留摘要。

## 已解决的编译问题与剩余依赖

- 原版时钟有五条错误。两个时钟文件改用带上下文的 Linux syscore 回调和注册对象，保留原有的 s2idle 函数和时钟保存、恢复调用，补齐卸载时的反向注销。这里只验证编译和外部调用。
- `xr_pm_comm` 依次缺少 Android 的 `linux/wakeup_reason.h` 和 `trace/hooks/cpuidle_psci.h`。单独验证第一处后，再对两条 include 使用 `__has_include`。保留调用和跟踪依赖，`set_sr_keypoint` 仍缺提供者。
- `xr_uart`、`xr_hwspinlock`、`xr_doze`、`xr_timestamp`、`securelib` 和 `xr_vote_mng` 在两组中都能单独生成 `.ko`。这里的 `securelib` 提供字符串及内存函数。将串口软依赖从 `xring_hwspinlock` 对齐到 `xr_hwspinlock` 后，两次串口模块的 `.text` 摘要相同。[MiCode 的启动清单](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/b0fd01e5735d1c276e360a7b68480d9f4309d43c/xring-configs/6.18/o3_udp/modules/vendor_boot.base.kolist#L83-L90)和独立核查的原厂 vendor_boot 默认片段（modules.load 第 32、34 行）都把硬件锁排在串口之前，拼写差异本身不足以说明出厂系统会失败。doze 的软依赖仍包含组外的 `xr_pm_comm`。
- 完整组中 `xr-clk` 缺三项诊断接口、两项 PMIC 接口和一项 FF-A 调用，`xr_ip_reset` 也引用同一项 FF-A 调用，`media-dvfs` 缺两项 DDR 接口，另有上述电源跟踪依赖。逐项名称见 [结果](observed.json) 的 `adapted_object_imports`，已与 MODPOST 报错逐条比对。这里只能确定本次构建的提供者集合不完整。
- 原版串口比较表达式和部分模块缺说明的警告保留在结果里。没有屏蔽诊断、填充假实现、加载小米模块或导出第三方二进制。
