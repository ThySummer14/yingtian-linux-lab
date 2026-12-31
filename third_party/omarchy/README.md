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
