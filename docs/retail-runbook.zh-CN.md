# 零售 `yingtian` 真机验收手册

[English](retail-runbook.md) · [后续补丁对照](followup.zh-CN.md) · [触控权限检查](session.md#在已有的-linux-会话里核对)

使用 [scripts/yingtian-collect-summary.sh](../scripts/yingtian-collect-summary.sh) 在运行 Linux 的零售 Xiaomi Pad 9 Pro Max（`yingtian`）上采集紧凑脱敏摘要。脚本**零 sysfs 写入、零凭证读取**，并自动过滤 IPv4/IPv6、MAC、UUID 与序列号。

**使用 BoomJY 容器时，请先看[手动切换与合盖检查](../comparison/README.zh-CN.md#拿到平板后先做什么)。** 下文的 systemd 服务和 DPMS 操作针对 Omarchy 上游路线。BoomJY 通过背光控制熄屏，跳过下文主动关闭 DPMS 的步骤。容器没有同名的 systemd 服务，单凭这一点无法判断图形加速失败。

## 前置准备

记录 HyperOS 固件号、Omarchy 提交号（如 `854aa42` 或已合入[三批后续补丁](../third_party/omarchy/README.md#proposed-follow-up-patches)）、启动方式（原生解锁 / 锁 BL 容器）以及是否已合入补丁。准备一个可持续运行并记录应用层 `DOWN`/`UP` 事件的硬件加速测试窗口。

## Phase 0：基线身份与渲染器

```sh
./scripts/yingtian-collect-summary.sh --phase baseline > baseline.json
```

核对 `platform.dt_compatible` / `platform.mali_gpuinfo` 为 `yingtian` / `Mali-G2-Ultra-NX`；确认 `vulkan.deviceName` 与 `opengl["OpenGL renderer string"]` **不是 `llvmpipe`**；确认 `venus_socket.is_socket` 为 `true` 且 `loa-venus.service` 为 `active`。

## Phase 1：单次 DPMS `Off -> On` 背光裁决

通过 SSH 执行（避免黑屏后无法操作本机终端）：

```sh
hyprctl dispatch 'hl.dsp.dpms({ action = "off" })'
sleep 2
cat /sys/class/drm/card0-DSI-1/dpms
hyprctl dispatch 'hl.dsp.dpms({ action = "on" })'
sleep 1
./scripts/yingtian-collect-summary.sh --phase post > dpms-check.json
```

肉眼或实拍确认背光是否真实点亮。若仍黑屏，先测 `±1` 亮度轻推，再测 `bl_power` `4 -> 0` 加亮度写入，记录具体是哪一步点亮屏幕。

## Phase 2：连续 3 轮真实 `s2idle`

建议测试 2 轮合盖（`SW_LID`）与 1 轮电源键：

1. 测试窗口显示清晰可辨的状态 A。
2. 执行 `./scripts/yingtian-collect-summary.sh --phase pre > cycle1-pre.json`。
3. 挂起并静置至少 15 秒后唤醒。
4. **不重启应用与 Vulkan 连接**：确认物理背光已亮、**同一窗口**更新到状态 B，且醒后**第一次**点按产生完整的 `DOWN` + `UP`。
5. 执行 `./scripts/yingtian-collect-summary.sh --phase post > cycle1-post.json`。

## Phase 3：待机耗电与外接显示器（`DP-out`）

- **不插电待机**：先跑 `--phase pre`，固定 Wi-Fi/BT 状态合盖静置至少 1 小时，醒后跑 `--phase post` 计算 `%/h` 或 `mW`。
- **外接屏**：插入 USB-C/DP 扩展坞后运行 `./scripts/yingtian-collect-summary.sh --phase dp > dp-out.json`，记录 `DP-*` 状态、模式及合盖外接模式（`HandleLidSwitchDocked=ignore`）表现。

## 判定标准

| 验收项 | 通过 | 失败 |
| --- | --- | --- |
| 真 GPU 加速 | 含 `Mali-G2-Ultra-NX` 且 GL 渲染器非 `llvmpipe` | 回退 CPU 或无输出 |
| 真 `s2idle` | `suspend_stats.success` `+1`、`fail` `+0`、`pm_wakeup_irq` 有效 | 计数不变或 `-EBUSY`/`-EAGAIN` |
| 物理背光恢复 | 每次醒后肉眼/实拍发光且 `dpms == "On"` | 有帧无光或 `dpms` 卡在 `Off` |
| 同窗口换帧 | 不重启窗口或 `loa-venus` 即从状态 A 变到 B | 卡死、黑/白屏、客户端退出或 `NRestarts` 增加 |
| 首次点按 | 第 1 次点按即收到完整 `DOWN` + `UP` | 首触失灵或需重启 `loa-thp` |

## 分享前脱敏核对

- 仅分享摘要 JSON 与现象结论，不上传完整 `journalctl`/`dmesg`、个人截图或视频。
- 确认输出中不含序列号、用户名、SSID/MAC、IP 或密钥。

## ARM64 虚拟机冒烟回执

采集脚本与 `loa-venus.service` 门控已在 ARM64 CPU `llvmpipe` 虚拟机完成冒烟校验（`3.9s`，归档 `20,480` 字节，SHA-256 `f86557b5b1534001a7b94d38ec0b0e30fa4b2f4888498c8dd00b0edb5f63e868`），详见 [sleep-ab.json](../evidence/sleep-ab.json) 中的 `phases.verify_kit`。该回执仅验证脚本与服务顺序，不等价于零售 `yingtian` 硬件验收。
