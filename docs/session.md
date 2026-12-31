# Checking an existing Linux session

[中文说明](#在已有的-linux-会话里核对) · [Lab results](../evidence/live.json)

This optional check is for an authorized, **already running** Linux user session with sysfs, udev and Python 3.9+. Run it from an ordinary terminal on the Linux system under test. It has no setup step, uses no network, reads no touch events and makes no changes to user groups. Do not use sudo. It does not install Linux or test a remote tablet from a different computer.

```sh
python3 -B session_check.py --local
```

The script looks at input device metadata, reads udev classifications for potential panels and checks file access with `os.access`. It reports aggregate counts. It never opens the event device. Treat these numbers as a preliminary check. Device policies can still prevent an actual open, and a separate login session may have different permissions.

| Field | Interpretation |
| --- | --- |
| `tty1` | The session can see a tty1 character device. This alone does not show that an owner service or greeter will run. |
| `seat_socket` | The session sees a seatd socket. The script does not connect to it. |
| `matched` | Count matching the panel name, modalias prefix and touchscreen classification, excluding tablet and keyboard hybrids. |
| `excluded` | A matching name and modalias failed the input classification. |
| `unknown` | Some input metadata could not be read. A zero match in a container may reflect missing metadata. |
| `readable`, `writable` | Among matched nodes, the counts accessible to this process for reading or writing. These do not describe every device-specific control. |

For a single intended panel, the targeted permission model predicts `matched=1`, `readable=1` and `writable=0` after a fresh login. Multiple matches, missing tags or write access merit investigation before drawing conclusions. In this lab, the comparison uses real opens **only on synthetic devices inside QEMU**.

If you already have a disposable installation, compare an existing session and a fresh login without reconnecting the panel between observations. A change in the number of matches suggests a different question from a change in readability. If you try gestures, use an empty desktop and a harmless terminal. Check one and two fingers first, then four to move the terminal and three to return. Avoid entering passwords during any gesture test. Record the exact software revision and whether the display actually changed. Keep personal logs, screenshots, raw input, device identifiers and account information private.

For full GPU, `s2idle`, backlight, external display and standby checks on a retail tablet beyond touch permissions, see the [retail test runbook](retail-runbook.md) and [scripts/yingtian-collect-summary.sh](../scripts/yingtian-collect-summary.sh).

## 在已有的 Linux 会话里核对

只在你有权测试、已经进入 Linux 桌面的环境里，用普通账号执行上面的命令。无需 root。脚本不刷机、不修改权限、不打开触屏事件设备，也不会上传数据。在 Mac 里执行无法替平板检测。

先看 `matched`。等于 1 代表当前可见设备中有一个符合规则。再看 `readable` 和 `writable`。按这里的只读方案，重新登录后预期分别为 1 和 0。如果出现多个匹配，或 `unknown` 不为 0，需要先核实设备信息。容器里看不到 udev 数据时，也可能匹配不到。

`tty1` 只表示能看到虚拟终端。`seat_socket` 只表示能看到 seatd 的接口。它们都不能单独证明能成功登录。脚本用系统报告的文件访问权限作初筛，真实打开可能还有其他限制。普通文件写入被拒绝，也不能证明所有设备控制操作都被拒绝。

已有可用的测试机时，可保持屏幕连接，分别在原会话和重新登录后记录结果。用空窗口试一指、两指，再用四指移动窗口、三指返回。记录系统版本、软件提交和实际现象即可。测试时不要输入密码，不要公开原始日志、设备标识或个人截图。
