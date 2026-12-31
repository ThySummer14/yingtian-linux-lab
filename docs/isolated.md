# One reader, four gestures

[中文摘要](#中文摘要) · [Saved measurements](../evidence/isolated.json) · [Build instructions](vm.md)

The [upstream review on #26044](https://github.com/omacom/omarchy/pull/26044#issuecomment-8250302055) raises a scope question. Does every program in the owner's session need access to raw touchscreen events for three- and four-finger workspace controls to work? This experiment tests a smaller grant in a synthetic ARM64 guest.

After the two kernel builds, run `python3 vm/experiment.py isolated`. The ordinary offline test suite also checks every possible single-byte value against the four supported actions.

## How it works

1. Start a fresh no-VT guest with the [follow-up code](https://github.com/omacom/omarchy/commit/cd2e3d7e39f04cfad82155fa186d61144ae9f937). The lab points its hardware setup at a dedicated, non-login test identity. The actual desktop user stays outside the touch and input groups. The installer fixture records systemctl requests. No service is deployed.
2. [The guest harness](../touch/devices.py) creates eleven synthetic devices. It checks read-only, write-only and read-write opens for the desktop user, a control account and the reader before and after recreating the devices. Only the reader should be able to read the intended panel.
3. [The supervisor](../touch/split_test.py) starts the two unprivileged processes with separate user IDs. An anonymous pipe passes from the reader's standard output to the dispatcher's standard input. The supervisor closes its copy of the read end. There is no network listener or public socket for gesture data.
4. [The reader](../touch/channel.py) runs the pinned Omarchy event loop and recognizer on one explicitly supplied virtual device. A callback translates recognized horizontal gestures into the four codes below. The reader checks that the session runtime directory and seatd socket are inaccessible.
5. The desktop dispatcher has neither the touch group nor seat socket access. It maps each allowed byte to fixed arguments for Omarchy's existing dispatch function. Unknown codes terminate the experiment. When the reader stops, the dispatcher receives EOF and exits. The harness sends another three-finger left swipe and verifies that the workspace and terminal stay put.

| Byte | Gesture | Expected action |
| --- | --- | --- |
| `1` | Three left | Focus next workspace |
| `2` | Three right | Focus previous workspace |
| `3` | Four left | Move window to next workspace |
| `4` | Four right | Move window to previous workspace |

The recorded stream starts with `3, 2` for the initial move and switch, then repeats `1, 4, 3, 2` for each of four display transforms. One- and two-finger controls produce no action byte. The channel includes no raw coordinates, timestamps, file descriptors or executable text. The occurrence and timing of gestures can still be observed by the receiver.

## What remains unresolved

The [next experiment](lifecycle.md) adds two lock cycles and two successive desktop identities under test supervision. It also tests a reader restart with fingers already down.

The test checks direct device access and message contents. It is not a complete privilege boundary or session manager. The compositor test harness uses a separate seat-enabled process context. We did not audit indirect access through the compositor or other processes. The dedicated reader is trusted and can access raw touches. The fixture starts it for one test session, with no support for user switching, locks, suspend, a panel disconnect during a gesture, or crash recovery. A real implementation would have to tie the reader's lifetime to the active unlocked session and define how it stops and restarts safely.

The run covers horizontal workspace actions only. It does not test vertical menu gestures, a production service unit, installer migration or the physical Xiaomi device. The existing PRs are unchanged by the experiment.

## 中文摘要

[后续实验](lifecycle.md#中文摘要)另外测试了两次锁屏和两个先后启动的账号，还检查了手指按在屏幕上时重启手势程序的表现。

这个实验回应了上游对触屏权限范围的担心。在虚拟机里，专用账号单独读取模拟触屏。普通账号下的接收程序只能收到四种固定动作，不接收原始坐标、设备句柄或命令。原来的 Omarchy 代码负责识别手势和执行桌面操作。

一指、两指没有触发动作。四个方向共 16 次三指和四指操作符合预期。停止读取进程后，接收程序正常退出，再滑一次没有切换工作区。实际打开设备的检查中，普通账号和对照账号都读不到面板。

这一组只验证了指定设备的直接读取和动作传递。读取程序本身依然能看到原始坐标，需要信任它。休眠唤醒、运行中重新连接面板以及桌面其他接口的权限边界尚未验证。实验没有修改上游 PR，也没有提供实机安装脚本。
