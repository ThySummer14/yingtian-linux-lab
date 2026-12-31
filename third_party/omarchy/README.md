# Omarchy fixtures

The two helper files come from the same path, `default/android/xiaomi-yingtian/usr/lib/loa/touch-gestures.py`. The extra `.txt` suffix keeps them out of Python import paths. The bytes are unchanged.

| Fixture | Source |
| --- | --- |
| [before.py.txt](before.py.txt) | [Omarchy Android branch at 854aa42](https://github.com/omacom/omarchy/blob/854aa42cf152c425b29e6eb726f00012027e9c99/default/android/xiaomi-yingtian/usr/lib/loa/touch-gestures.py) |
| [after.py.txt](after.py.txt) | [Candidate at 439286f](https://github.com/ThySummer14/omarchy/blob/439286f53e524efd14ce5a84a89a3145840cecb6/default/android/xiaomi-yingtian/usr/lib/loa/touch-gestures.py) |
| [26041.patch](26041.patch) | Four-file diff between those commits, corresponding to [PR #26041](https://github.com/omacom/omarchy/pull/26041) |
| [LICENSE](LICENSE) | [Original Omarchy license](https://github.com/omacom/omarchy/blob/854aa42cf152c425b29e6eb726f00012027e9c99/LICENSE) |

The MIT notice here applies to the Omarchy material. A VM run verifies the archive and patch before boot, then verifies all four updated files in the guest. See [inputs.lock.json](../../vm/inputs.lock.json) and [replay.py](../../replay.py). The lab never installs the patch on your computer.

## Follow-up

[PR #26044](https://github.com/omacom/omarchy/pull/26044) retains the original commit as the parent of [cd2e3d7](https://github.com/omacom/omarchy/commit/cd2e3d7e39f04cfad82155fa186d61144ae9f937). [26044.patch](26044.patch) is the incremental GitHub commit diff. It changes the live installer and its shell tests. [refresh.json](refresh.json) records the parent, patch digest and hashes of both updated files. The follow-up guest applies both diffs in order. The Omarchy notice above covers this material too.

## Proposed follow-up patches

Three modular diffs target the pinned Omarchy Android branch base `854aa42cf152c425b29e6eb726f00012027e9c99`. [followup.json](followup.json) records their byte sizes, SHA-256 digests and the digest of the read-only diagnostic collector [yingtian-collect-summary.sh](../../scripts/yingtian-collect-summary.sh).

| Patch | Files | Scope |
| --- | --- | --- |
| [proposed-sleep-wake-fixes.patch](proposed-sleep-wake-fixes.patch) | 6 | Suspend/resume ordering, `setpriv` invocation, DPMS-On retry and post-wake backlight/touch/profile sequence, `thp-wake.sh` warning, `backlight-watch.py` deadline and `loa-venus.service` socket gate |
| [proposed-peripheral-service-fixes.patch](proposed-peripheral-service-fixes.patch) | 10 | `loa-mtk-uart` ordering and chardev guard, `bt-bridge` EOF/backpressure/SIGTERM, `usb-gadget` persistence and `i2c` udev reload, `autorotate` UID/freeze handling, OSK retry, Wi-Fi power-save dispatcher, `touch-gestures` signal drain and `ext4 -o ro,noload` |
| [proposed-ota-hardening-fixes.patch](proposed-ota-hardening-fixes.patch) | 2 | `loa-lpmap.py` metadata slot bounds and backup geometry/metadata fallback, plus `import-vendor.sh` slot/hash fingerprint, stale `.ko` pruning and manifest-tracked firmware refresh |

All three apply cleanly individually and stacked in order (`1 -> 2 -> 3`) against `854aa42cf152c425b29e6eb726f00012027e9c99`, as well as alongside `26041.patch` and `26044.patch`. The MIT notice in [LICENSE](LICENSE) covers this Omarchy material. None of these patches are installed on your host machine.
