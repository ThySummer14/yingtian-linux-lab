# 后续补丁对照、`virglrenderer` 复现与 OTA 加固

[English](followup.md) · [图形和休眠唤醒](gpu-power.zh-CN.md) · [真机验收手册](retail-runbook.zh-CN.md) · [开源对照](references.md) · [实验数据](../evidence/)

在基础图形与挂起实验之后，我们在同一台无网络的 ARM64 macOS 宿主机（HVF、QEMU 11.2.0、Linux `6.18.71` 临时来宾、CPU `llvmpipe`）上补齐了四组 A/B 与复现实验：定位了 Omarchy `854aa42cf152c425b29e6eb726f00012027e9c99` 的多处休眠与外设缺陷，验证了三批互不冲突的模块补丁，用公开源码复编了 `virglrenderer-android`，并实测了 Android `super` / `ext4` OTA 加固。

**零售真机仍未验证。** 这里证明的是软件编排、协议行为、交叉编译可复现性和文件系统机制；不代表 `yingtian` 零售机上 Mali-G2-Ultra-NX 渲染性能、物理背光恢复、USB-C 外接屏或整夜待机掉电。

## 断网核验

在仓库根目录用 Python 3.9+ 运行（不需要启动虚拟机）：

```sh
python3 verify.py --followup
python3 -m unittest discover -s tests -v
```

`verify.py --followup` 会核对 [followup.json](../third_party/omarchy/followup.json) 锁定的补丁与采集脚本 SHA-256，并严格校验四份脱敏 A/B 报告。

## 1. 休眠时序、`SW_LID` 与 `loa-venus.service` 启动门控

报告：[sleep-ab.json](../evidence/sleep-ab.json) · 补丁：[proposed-sleep-wake-fixes.patch](../third_party/omarchy/proposed-sleep-wake-fixes.patch)（6 个文件，7,130 字节）

| 检查项 | 未打补丁（`854aa42`） | 合入第 1 批补丁后 |
| --- | --- | --- |
| `user.slice` 冻结期间调用 `power-profile.sh` | 2 次并发调用卡住（`3.07s` / `8.11s`） | 冻结期提前返回（`0.01s`），DPMS `On` 后补执行 1 次（`0.12s`） |
| 无 watcher 时 DPMS `On` 后 KTZ8866B 硬件寄存器归零 | `sysfs=2048`，`hw_reg=0`（黑屏缺陷） | 执行 `2049 -> 2048` 轻推后恢复 `hw_reg=2048` |
| 恢复后 DPMS 卡在 `Off` | 仅发 1 次 `dpms on`，无 stderr 告警 | 重试 3 次 `dpms on` 并输出 stderr 告警 |
| `tp_debug/switch_state` 延迟 `6.5s` 出现 | `backlight-watch.py` 5 秒超时 | `timeout=12` 正常完成（`6.53s`），写出 `tp-suspend-off` |
| 缺少 `Xiaomi_Touch_Input_0` | 静默 `exit 0` | `exit 0` 并输出 stderr 告警（`10.47s`） |
| `loa-venus.service` 启动顺序 | 缺 `Before=loa-desktop.service` 与 socket 等待 | 清理残留文件，等待延迟 socket 就绪（`0.935s`），`ActiveState=active` |

其余两项基线实测：

- **`SW_LID=1` → `s2idle` → `autorotate`**：默认 udev 标记了模拟 `xiaomi-hall` 且 `systemd-logind` 实际监听。合盖触发真实 `s2idle` 并由 PL031 闹钟唤醒，两帧可见且收到 `down`/`up` 点按；`autorotate.py` 跨睡存活，可转回 `0` 并在 `tablet_mode=0` 时重新锁定。
- **Venus 服务端崩溃恢复**：强杀服务端（`-9`）会连带杀死存量客户端（清醒态 `-6`、跨 `s2idle` `-13`）；重启服务端后 Hyprland 仍存活，**新建**窗口可正常显示两帧并收到点按。

## 2. 外设服务审计与 A/B 验证

报告：[peripherals.json](../evidence/peripherals.json) · 补丁：[proposed-peripheral-service-fixes.patch](../third_party/omarchy/proposed-peripheral-service-fixes.patch)（10 个文件，17,037 字节，与第 1 批零文件重叠）

| 子系统 | 未打补丁（`854aa42`） | 叠加第 1+2 批后 |
| --- | --- | --- |
| `loa-mtk-uart` 启动竞态 | 早于 `loa-modules` 完成启动，把 `/dev/wmtWifi` 写成了内容为 `"1"` 的普通文件 | 等待 `loa-modules`、校验字符设备缺失时拒绝写入；存在合法字符设备时写入 `"1"` |
| `bt-bridge.py` EOF 死循环 | 遇 EOF 不退出（`0.357s` 内 `407,274` 次 `select`，`exit 0`） | 立即以 `1` 退出（`1` 次 `select`）并记录 EOF |
| `bt-bridge.py` 管道背压丢包 | 管道填满时丢包（`filler_bytes=180224`，`received_len=0`） | 有界 `write_all` 完整送达 `259` 字节，无写错误 |
| `bt-bridge.py` 等待期 `SIGTERM` | 被 `-15` 直接终止 | 捕获信号干净退出 `0` |
| `usb-gadget` 与 `i2c` udev | 安装器漏掉 `enable` 与 `i2c` udev 重载；脚本仅调 `start` | 安装器启用受门控服务并触发 `i2c` udev；脚本先 `start` 再 `enable` |
| `autorotate.py` 非 1000 UID 与冻结态 | 缺少 UID 1000 时连不上（`final_transform=0`），遇 `EAGAIN` 关 socket | 动态发现 `/run/user/*/hypr/*/.socket.sock`（`final_transform=1`），`EAGAIN` 保留连接，冻结期跳过 |
| OSK 守护与切换竞态 | 仅尝试 1 次（`active=false`）；切换仅调用 1 次 `SetVisible` 失败 | 有界重试第 2 次拉起；切换重试 4 次成功 |
| Wi-Fi 省电与 `ext4` 挂载 | 缺少 NM dispatcher；`import-vendor.sh` 仅用 `-o ro` | 新增 `90-xring-wifi-powersave`（`dev wlan0 set power_save off`）；改为 `-o ro,noload` |

两组补丁均通过上游 `test/shell.d/android-tablet-services-test.sh`（29 行）。

## 3. WSI 根因、`virglrenderer-android` 复编与 Opcode `39`

报告：[venus-repro.json](../evidence/venus-repro.json)

### 公开可复现交叉编译

在 ARM64 Arch 来宾内依据 `omacom/omarchy-pkgs` `80a2e27da5f64311fdc5c251ab5d399f621395a2`、固定校验的 `android-ndk-r28c` sysroot 与 Arch `clang 23.1.7` / `LLD 23.1.7` 编译完成（耗时 **`6.12s`**）：

- **字节数**：**`2,854,936`** vs 官方缓存 **`2,854,936`**（**`size_delta_bytes=0`**）。
- **ELF / ABI**：解释器 `/system/bin/bootstrap/linker64`、`DT_NEEDED`（`liblog.so`、`libdl.so`、`libc.so`，无 glibc 依赖）、`PT_LOAD` `16384` 对齐及三项特征串全部一致。
- **SHA 差异**：非逐比特一致（`83214faaf1c3...` vs `ab2be5354c4b...`）；`.comment` 显示 rolling Arch 工具链由 `clang 23.1.5` 升至 `23.1.7`。

同时仅提取 5 个 Linux 兼容 hunk 编出原生 glibc 版 `virgl_test_server_linux_op39`（`149,384` 字节，`7.54s`），补上 `VCMD_RESOURCE_IMPORT_BLOB`（opcode `39`）。

### 合成器与 WSI 隔离结果

| 探针 | 原版 `virglrenderer 1.3.0-2` | 补上 Opcode `39` 后 |
| --- | --- | --- |
| Hyprland + `mesa-venus-android` + `LIBGL_ALWAYS_SOFTWARE=1` | `booted=false`，`exit=134`，报 `VTEST_CLIENT_ERROR_COMMAND_ID` | **`booted=true`**，`vtest_command_id_error=false`；CPU 代理下仍受阻于 `drmPrimeFDToHandle`（`grim_bytes=0`） |
| Hyprland 移除 `LIBGL_ALWAYS_SOFTWARE=1` | 未测 | `booted=false`，`exit=134`（Zink 拒绝选用 CPU `llvmpipe`） |
| 纯 Vulkan Venus WSI 探针 | `exit=20`，`wl_error2=22` | `exit=20`，`wl_error2=22`（并非缺 Opcode `39` 导致） |
| Zink + Venus 默认 / `norp` | `exit=-6`（`create_blob` 错误） | `exit=-6`（`create_blob` 错误） |
| Zink + Venus `MESA_VK_WSI_DEBUG=sw` | `exit=0` | `exit=0` |

### 长期路线简析

- **短期主栈**：Venus/Zink 仍是 PR `#22206` 桌面主路径，且 `virglrenderer-android` 已验证完全公开可复编。
- **实验备选**：社区 `freefrank/mali-g2-panvk` Preview 5（直连 `/dev/mali0` kbase `r56p0`）可去 Bionic 与 Opcode `39` 分叉，但仍处预览阶段，暂不宜替代系统级 Hyprland 驱动。
- **上游 Mesa PanVK**：当前快照尚不支持 Valhall v15（`mali_kbase`）。

## 4. `liblp` / 脏日志 `ext4` / HyperOS OTA 加固

报告：[ota-hardening.json](../evidence/ota-hardening.json) · 补丁：[proposed-ota-hardening-fixes.patch](../third_party/omarchy/proposed-ota-hardening-fixes.patch)（2 个文件，6,959 字节，与第 1、2 批零 hunk 重叠）

在 `6.18.71` 来宾内核内用真实 64 MiB 二进制 Android `liblp` `super.img`（含主/备几何头、`_a`/`_b` 槽及 `debugfs` 置脏日志的 `ext4` 分区）验证：

| 校验项 | 未加第 3 批补丁 | 叠加第 1+2+3 批后 |
| --- | --- | --- |
| 冷启 `slot _a`（`6.18.21-k1`） | `exit 0`，`nvdata` 只读，排除 `16k-mode` | `exit 0`，保持 `vendor-imported` = `$K`，新增 `vendor-imported-meta` 与 `vendor-firmware.manifest` |
| 脏日志 `vendor_b` 只读挂载 | `-o ro` 失败（`exit 32`） | `-o ro,noload` 成功（`exit 0`） |
| 同内核 OTA（`6.18.21-k1`，`_a -> _b`） | 滞留旧 `KO_V1` | 升至 `KO_V2`，清除已移除 `.ko`，刷新 `FW_V2`，保留 Arch `ARCH_ORIG` |
| 新内核 OTA（`6.18.22-k2`，`_a -> _b`） | `cp -an` 滞留旧 `FW_V1` | 刷新为 `FW_V2`，保留 Arch `ARCH_ORIG` |
| 同内核同槽位重复启动 | 仅核对版本号标记 | 幂等跳过（`exit 0`） |
| `loa-lpmap.py` `md_slots=1` 查 `_b` | 越界读返回 `rc=0` | 拒绝越界（`rc=1`） |
| `loa-lpmap.py` 主元数据 / 主几何头损坏 | 直接失败（`rc=1`） | 自动回退备份元数据与备份几何头（`rc=0`） |

三批补丁叠加后仍通过 `test/shell.d/android-tablet-services-test.sh`（29 行）。

## 在临时副本上校验补丁

可在不改动本地 Omarchy 仓库的情况下核对叠加应用：

```sh
git -C /path/to/omarchy archive 854aa42cf152c425b29e6eb726f00012027e9c99 | tar -x -C /tmp/omarchy-check
cd /tmp/omarchy-check
git apply --check /path/to/yingtian-linux-lab/third_party/omarchy/proposed-sleep-wake-fixes.patch
git apply /path/to/yingtian-linux-lab/third_party/omarchy/proposed-sleep-wake-fixes.patch
git apply /path/to/yingtian-linux-lab/third_party/omarchy/proposed-peripheral-service-fixes.patch
git apply /path/to/yingtian-linux-lab/third_party/omarchy/proposed-ota-hardening-fixes.patch
```

核对完成后删除 `/tmp/omarchy-check`。

## 下一步

剩余硬件空白需要零售 `yingtian` 平板配合[只读真机验收手册](retail-runbook.zh-CN.md)和 [yingtian-collect-summary.sh](../scripts/yingtian-collect-summary.sh) 补齐。
