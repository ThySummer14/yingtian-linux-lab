# When should a gesture stop?

[中文摘要](#中文摘要) · [Saved measurements](../evidence/session.json) · [Build instructions](vm.md) · [Isolated reader](isolated.md)

**Three fingers are down when the reader starts. Should sliding them change workspaces?** On an unlocked simulated tablet the pinned tracker accepted the rest of that motion. The experimental reader waits until all the fingers lift. The first fresh swipe then works. This matters when a service restarts, a lock ends or a different user gets a new desktop.

## Reproduce it

Run `python3 replay.py` from the repository root with Python 3.9 or later. No device, desktop, network or extra package is required. [The replay](../replay.py) takes a synthetic snapshot of ten Linux multitouch slots. It feeds the same motion to the pinned tracker and to a small [wrapper](../touch/contacts.py). All 16 combinations cover two finger counts, two directions and four screen transforms. Each comparison must show the original action, suppression of the continued motion and success on a fresh gesture.

After [building the two kernels](vm.md), run `python3 vm/experiment.py session` for the ARM64 guest test. The guest uses a single virtual display, software rendering, a synthetic type-B panel, seatd, a kernel without VT and two successive Hyprland 0.57.2 processes. Only this lab's own passwordless test lock is acquired and released. No host display or input device is attached.

## What moved

The [record](../evidence/session.json) contains 27 samples. `focus` is the number of the visible workspace. `window` is where the terminal lives. `panel_fds` counts open descriptors to the synthetic panel in this trial's reader processes. Hyprland itself has a separate seat connection.

| Action | Focus and terminal | What the test isolates |
| --- | --- | --- |
| Start with three fingers down, continue left | (1, 1) → (2, 1) | The unguarded control must dispatch. A broken input path cannot pass as successful suppression. |
| Repeat with the wrapper | (1, 1) → (1, 1) | The old motion is ignored. A fresh four-finger left swipe then moves both to 2. |
| Stop the pair, lock the desktop, try three left and four right | (2, 2) stays (2, 2) | The panel is closed before the request. Both swipes occur while a test lock is held. |
| Put three fingers down during the lock, release the lock and continue left | (2, 2) stays (2, 2) | A new three-finger right swipe then switches focus to 1, leaving the terminal on 2. |
| Start a second lock without first telling the reader | (2, 2) stays (2, 2) | The notification wakes the idle reader. Both processes exit without a stop request. A swipe after that acknowledgement does nothing. |
| Hold four fingers through sign-out and the next user's desktop startup | Second desktop stays (1, 1) | A fresh left swipe moves both to 2 and a fresh right swipe returns both to 1. |
| End the lock observer while the panel is idle | (1, 1) stays (1, 1) | EOF also stops the pair. A new observer and a new channel restore the next fresh swipe. |
| Exit the second desktop with the last reader still running | Hyprland exits with 0 | The new observer detects its display connection closing. The reader stops on that notification and the dispatcher reaches EOF. |

The [guest supervisor](../touch/session_trial.py) checks seven separate reader processes, seven dispatchers and seven different anonymous gesture pipes. Each dispatcher reports its account and exits at EOF. The test records only fixed action codes, aggregate observations and test markers. The [access probes](../touch/devices.py) check both desktop identities before sign-in. Neither can open the panel directly.

## Why two lock paths matter

- **Planned lock.** The supervisor shuts down the reader, waits for the dispatcher and only then requests the lock. The session test waits for each fixed horizontal command to finish. The original helper normally starts these children asynchronously. No pending lab command is intentionally carried into the next desktop.
- **Lock started elsewhere.** An independent observer subscribes to [Hyprland's lock notifications](https://github.com/hyprwm/hyprland-protocols/blob/5c2317e086324053d97f5e0aa8a5132dfef5e013/protocols/hyprland-lock-notify-v1.xml#L46-L94). The reader's event loop also watches that pipe. Any transition or EOF stops it, even when no touches arrive. The supervisor reads notifications only after the reader has exited. [The protocol](https://wayland.app/protocols/hyprland-lock-notify-v1) reports the transition after it occurs. This path cannot guarantee zero exposure during the transition. The test sends no gestures in that interval.
- **Restart.** A newly subscribed client can receive an immediate locked event. There is no matching initial unlocked event. The observer completes a Wayland round trip before the test checks the [Omarchy probe](https://github.com/omacom/omarchy/blob/854aa42cf152c425b29e6eb726f00012027e9c99/bin/omarchy-hyprland-session-locked#L6-L26) and monitor data. Probe status 0 means locked, 1 means unlocked, 2 means unknown. The test admits only 1 with usable monitor data. A deliberately unavailable IPC endpoint returns 2. The lab controls the active identity and the decision to reopen.
- **Touch already down.** Linux [type-B slots](https://docs.kernel.org/input/multi-touch-protocol.html) preserve current contacts. The [pinned recognizer](../third_party/omarchy/after.py.txt) reads them on startup. The wrapper suppresses gestures until every old slot is up. An unreadable snapshot stops that reader. [Offline tests](../tests/test_contacts.py) also cover partial lifts and [SYN_DROPPED](https://docs.kernel.org/input/event-codes.html) resynchronization.

[The fixture](../touch/lock_fixture.c) waits for an [ext-session-lock-v1](https://wayland.app/protocols/ext-session-lock-v1) locked event and a frame callback on its opaque surface. It releases only its own lock and waits for a Wayland round trip. The early observer, an observer started while locked and Omarchy's monitor probe must agree. The client is a test instrument with a supervisor control pipe. Never use it as a screen locker.

## Boundaries

This uses the lab's own supervision and [the follow-up Omarchy sources](https://github.com/omacom/omarchy/commit/cd2e3d7e39f04cfad82155fa186d61144ae9f937). The [shipped gesture unit](https://github.com/omacom/omarchy/blob/854aa42cf152c425b29e6eb726f00012027e9c99/default/android/xiaomi-yingtian/etc/systemd/user/loa-touch-gestures.service) belongs to the graphical session. These controls are experimental. The reader identity retains its group membership and is trusted. Stopping the process closes its open descriptors. The test cannot prove that a compromised desktop, reader or compositor cannot interfere.

The guest runs a minimal desktop profile. [Omarchy Tiny](https://github.com/omacom/omarchy/blob/854aa42cf152c425b29e6eb726f00012027e9c99/bin/omarchy-system-lock#L8-L14) normally logs out on a lock request. Here the supervisor starts a new compositor under another UID only after the first has exited. It also exercises the lock protocol independently. This does not exercise the full [shell lock UI](https://github.com/omacom/omarchy/blob/854aa42cf152c425b29e6eb726f00012027e9c99/shell/plugins/lock/Service.qml#L976-L1011), PAM, uwsm logout, two simultaneous sessions, real active-seat selection, system suspend or the retail tablet. A production service still needs a trusted session owner, a pre-lock stop hook and handling for lost or stale state.

## 中文摘要

手指已经按在屏幕上时，手势服务刚好重启，剩下的滑动会怎样？在同一个虚拟桌面上，原识别逻辑把这段三指滑动当成了新手势，切到了桌面 2。实验程序等所有手指抬起后再接收手势，同样动作留在桌面 1，下一次完整滑动正常。普通电脑运行 `python3 replay.py` 就能复现 16 组对照。

在 ARM64 虚拟机里，我们锁住了 Hyprland 测试桌面，也先后启动了两个不同账号的桌面。按计划锁屏时先停掉读取程序。其他程序发起锁屏、监听程序退出或第二个桌面先关闭时，读取程序也能自行停止。两次锁屏共 7 个检查点，读取程序打开的模拟触屏文件数均为 0。跨解锁和跨账号的半截滑动都没触发桌面动作。

这里的切换是先退出旧桌面，再启动新桌面。实验只用模拟触屏，测试锁不处理密码。锁屏通知到达前仍可能有短暂的读取窗口。生产环境如何提前通知程序停读、可靠辨认当前账号，以及平板休眠唤醒后能否恢复，仍然需要单独验证。
