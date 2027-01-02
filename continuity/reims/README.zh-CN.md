# 让 HXNU 的图形服务和 iDroid 的 Reims 库互发命令

**在四组模拟器配置中，我们用实验版图形服务完成了分配、绘制、整屏读回和重新连接。另外两组在建图形设备时被拒绝。** 这有助于把启动问题和显示问题分开。实验没有启动 XNU、iDroid 应用、iPadOS 或 macOS，完全不需要 Apple 固件。

[实验记录](../evidence/reims.json) · [上游 Reims 后端](https://github.com/oosexgang/hxnu-mainline-kernel/blob/63930c348c4f4274aa4d85f96084ba36cde1b33d/gsi/gpud/reims.cpp) · [iDroid 的依赖锁](https://github.com/tiann/iDroid/blob/416b5ad430f1c04372f9f898c2e93a744d14bb53/gpu/sources.lock) · [另一条 Vulkan 实验](../graphics/README.zh-CN.md)

## 接通了哪一段

```text
自写 ARM64 客户端 → 本地套接字和共享内存 → 实验版 darwin-gpud
                                            ↓
                             iDroid v0.15.2 的 libreims_vgpu.so
                                            ↓
                               Android 模拟器提供的 Vulkan
```

[构建器](build.py)先对照未经改写的 `reims.cpp` 与 [15 个头文件](inputs.zh-CN.md)。固定 NDK 下编译出现 7 条错误，涉及 6 个接口名及 1 条连带的重复分支诊断。这是两个独立项目的版本差异。不能据此推断作者自己的构建环境也失败。

[适配代码](adapter.py)只在临时副本中工作。它为单个释放线程补参数，按[小块分配规则](https://github.com/steelbrain/reims-vgpu/blob/54088c083375e137b27a1cc341d1333e0948c391/guest/kext/src/RgfxIdChunks.hpp)申请 16 个资源编号，去掉缺失的 `CpuPats` 分支与 `MANAGED_AT_OFFSET` 功能位，选择现有的普通 ARM64 客户端类型。客户端核对服务确实协商了小块分配。没有验证 iOS 专有类型、所有选择器、真实地址空间布局、多个并发进程或 Apple 客户端的 ABI。不能将这个副本装到平板上。

[测试客户端](handshake.cpp)开两条本地通道，检查 `HELLO`、共享区描述符、协议和设备信息版本 3。服务报告的 1 GiB 是映射窗口大小。测试只映射自己申请的缓冲区。客户端在[命令队列](blit.hpp)上完成以下操作。

1. 三次填充 65,024 字节，每次核对头尾共 512 字节没有改动。
2. 分别写入 3408 × 2272 和 2272 × 3408 的 BGRA 图案，先上传纹理，再清空读回区，然后以另一种行跨度读回。逐个比对 7,742,976 个像素和每行的填充字节。
3. 在同一张纹理上开始渲染通道，清成指定颜色并保存、读回。两次连接覆盖半透明红棕、不透明红、全透明和青色。这里只测清屏与保留颜色，未运行 Apple 着色器。
4. 销毁队列、释放缓冲区并关闭客户端。小缓冲区版本在同一服务进程里新建第二个客户端，用新图案再走一次，核对能重新取得从 1 开始的编号。没有模拟服务崩溃或系统休眠。

下一步的[合成实验](composition.zh-CN.md)使用相同的协议和库，加入自写 Metal 着色器、保留纹理与 Android 接收端。可直接运行 `python3 -B -m continuity.reims --compose` 检查保存的 64 帧交付记录。

## 如何看结果

| 模拟器图形后端 | 4 KiB 和 16 KiB 各自的结果 |
| --- | --- |
| Apple Silicon 宿主图形转发 | `compact` 和 `double` 均完成。两种故意出错的测试被拦下。 |
| lavapipe 软件渲染 | 结果同上。能正确读回不等于适合日用。 |
| SwiftShader 软件渲染 | `compact` 在 `HELLO` 前被库的最低功能要求拒绝。日志明确列出 `shaderInt64`、`shaderInt8`、`shaderInt16`、`shaderImageGatherExtended`、`tessellationShader` 等缺项。 |

`double` 使用 256 MiB 客户端预算、64 MiB 共享块，上传与读回占不同区间。`small` 将预算降到 64 MiB，已有 16,777,216 字节占用，再申请 66,846,720 字节时明确触发上限。`compact` 保持该预算，改用 32 MiB 块并顺序复用同一位置，连续两个客户端均成功。这些数字只描述合成实验中的预算，不能推算平板需要多少内存。

`corrupt` 在读回之后翻转竖屏右下角像素的一个比特。[检查器](checks.py)只接受在相应步骤发现的错误。超时、其他错误、漏测第二次连接或漏掉某种渲染器均无法通过。公开结果只保留选定事件、版本、源码摘要及失败分类。

## 复现

在仓库根目录运行 `python3 -B -m continuity.reims` 即可离线核对已存记录。完整复测需要以下输入。

- 按[图形实验准备步骤](../graphics/README.zh-CN.md#准备运行环境)准备 SDK、NDK 和 `gsi.tgz`，本实验不需要 `metal.tgz`。
- 按[头文件说明](inputs.zh-CN.md)准备两个固定归档，脚本会自行重建。
- 将[官方 v0.15.2 APK](https://github.com/tiann/iDroid/releases/tag/v0.15.2)放进本地部署缓存。构建器校验[锁定的安装包摘要](../../deploy/catalog.json)和[库的独立摘要](../../deploy/evidence/idroid-release.json)。只在临时目录取出 ARM64 图形库，不安装 APK。使用上游代码前请阅读各自的许可。

```sh
python3 -B -m continuity.reims --sources .work/hxnu \
  --headers .work/reims-inputs --apk .work/deploy/cache/iDroid-v0.15.2.apk \
  --image-16k "$image16" --output .work/reims-run.json
python3 -B -m continuity.reims --verify .work/reims-run.json
```

`--output` 仅写到新文件。省略 `--image-16k` 只测 4 KiB，回看自己生成的这份结果时加 `--only-4k`。脚本只向自己新建的临时模拟器发送测试程序，不接收真机参数。它不会把实验服务、应用、库或日志放入便携包。
