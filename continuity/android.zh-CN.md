# 返回安卓后，画稿还在吗？

[部署助手](../deploy/README.zh-CN.md) · [只读检查](android.py) · [模拟器实验](android_lab.py) · [实验记录](evidence/android-return.json)

先保留导出的画稿和备份。在平板上退出 Linux，回到 HyperOS 后手动解锁，打开安卓主用户。电脑上的检查会告诉你系统是否连续多次报告亮屏、允许接收输入，以及指定导出目录的文件是否和备份相同。最后还要亲手打开画稿、缩放、试笔，确认触控和压感。

## 用自己的平板

在仓库根目录运行，使用 Python 3.9 以上版本与已获授权的本机 ADB。真机入口只接受 ARM64 的 Xiaomi `yingtian`。便携版 v0.2.0 也可执行 `python3 yingtian.pyz return-check`，参数与下面的只读检查一致。两种入口都未经过零售平板验证。它们不会唤醒或解锁屏幕、点击、重启、安装应用、改设置或写入画稿。

```sh
python3 -m continuity.android
python3 -m continuity.android --require-network
python3 -m continuity.android --export "Documents/画稿导出" --backup "Yingtian/first-copy"
```

- 第一条默认允许离线。第二条额外要求 Android 每次都报告默认网络具备互联网能力，未暂停，已通过联网验证。
- 第三条沿用[部署助手的备份格式](../deploy/README.zh-CN.md)。将两个示例目录换成自己明确导出的安卓子目录与对应的电脑备份。它会先核验本地清单和文件，等状态稳定后再对比安卓端的目录结构、相对路径、文件大小与 SHA-256。加一个文件也会产生差异。应用内部、尚未导出的画稿不在检查范围内。请在核验时暂停修改文件。检查结果只反映读取时看到的内容。
- 多台设备同时连接时，先用 `python3 -m deploy devices` 查看临时编号，再给上面的命令加 `--transport 3`，将 `3` 换成对应编号。连接中断后检查会停止。重新连接后，再次选择设备并运行。
- 默认间隔一秒采样三次。`--samples 5` 可以改为五次，可选 2 到 10 次。读取导出目录后会额外检查一次。用 `--json` 查看逐次判断。退出码 `0` 表示所选检查均通过，`1` 表示有项目未通过或无法确认，`2` 表示连接、输入参数或读取出错。

系统服务存活、主用户的存储可读和当前没有锁屏是三件事。检查要求应用和桌面服务都已启动，主用户存储已解锁，电源状态稳定，窗口策略报告屏幕开启、允许交互且锁屏已解除，输入分发已启用且未冻结。关键读数缺失或重复时不会放行。显示屏实物、输入硬件和绘画软件仍需真机测试。

## 默认网络与隐私

检查只读取 [Android 系统服务的诊断状态](https://developer.android.com/tools/dumpsys)，不发起外网请求。在设备端只匹配当前默认网络，[按 Android 的联网验证标志](https://developer.android.com/develop/connectivity/network-ops/reading-network-state)区分已验证、未验证、连接受限、没有默认网络和状态未知。另一条网络可用、Wi-Fi 已打开或旧日志显示成功，都不足以认定当前默认网络可用。具体应用仍可能受限。厂商输出格式不同或缺少 `awk` 时，联网状态可能未知。

系统状态在设备端筛选。指定导出目录时，电脑会经 ADB 读取目录名称、文件大小和摘要到内存。程序没有复制画稿正文。终端和 JSON 只显示检查结果，不含账号、设备序列号、IP、Wi-Fi 名称、文件名或摘要。

## 在 mini 上复核

隔离实验使用 Apple Silicon Mac mini 和 Android 37.2 的 ARM64 AOSP 模拟器，页大小 4 KiB。使用专属 ADB 服务和普通 shell 用户。实验才会在临时系统里创建合成文件、发送休眠唤醒按键和重启该模拟器。它没有启动 Linux、HyperOS 或苹果系统，也没有验证 Linux 切回安卓的动作。

| 实验 | 本轮观察 |
| --- | --- |
| 初始状态 | 两次连续检查及读取后复检都通过，导出内容和备份匹配 |
| 关屏待机 | [原有服务比较](../deploy/plan.py)仍返回 `services=true`。两次采样都显示输入分发和用户存储可用，屏幕已关，锁屏生效。新检查未通过，跳过了画稿读取 |
| 唤醒 | 重新确认窗口允许交互，导出内容与备份一致。隔离网络未获安卓验证，要求联网时未通过 |
| 同大小对照 | 电脑上另做一份备份，文件名和大小不变，4 KiB 数据只差一个字节。两份备份本身都有效，内容对比能发现差异 |
| 重启 | 在模拟器内确认启动计数增加一次，旧连接被拒绝。使用新连接后连续检查通过，原导出内容仍与重启前的备份相同 |

[本轮记录](evidence/android-return.json)包含 14 次实际采样。另用 8 组人工构造的数据测试 Android 自带的 `awk`，覆盖联网成功、其他网络已经验证、需登录门户、网络暂停、无默认网络、历史记录、重复记录和格式未知。人工输入仅验证判断逻辑，没有实测外网可达性。

离线复核使用标准库，单元测试会检查已保存的状态和判定结果，无需连接设备。

```sh
python3 -B -m unittest discover -s tests -p test_android_return.py
```

完整重跑需要已按[模拟器实验环境](../deploy/lab/README.md)准备好的 SDK、`android-37.2/default/arm64-v8a` 镜像与可用的主机图形后端。运行时不接实体设备，使用新输出路径。

```sh
export ANDROID_HOME="$PWD/idroid/.work/phase2/tools/android"
export PATH="$ANDROID_HOME/platform-tools:$PATH"
python3 -B -m continuity.android_lab --output .work/android-return-run.json
```

模拟器启动速度会影响网络从“无默认网络”变为“未验证”的时机，两者都不会通过联网检查。
