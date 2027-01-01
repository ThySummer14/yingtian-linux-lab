# 用两份公开源码重建 Reims 头文件

这一步为 HXNU 和 iDroid 的图形通信实验准备编译输入，只需要 Python 3.9 以上版本和 Git。无需编译完整的 Reims、运行安装脚本、连接安卓、准备 APK 或苹果系统镜像。

## 准备源码

将下表中两份原始压缩包放到仓库的 `.work/reims-inputs/`，文件名按表中填写，保留压缩格式。已有 [phase2 缓存](../../idroid/phase2/reports/gpu-sources.json)时，第一份可以直接复用 `idroid/.work/phase2/deps/reims-vgpu.tar.gz`。

| 本地文件名 | 固定来源 | SHA-256 |
| --- | --- | --- |
| `reims-vgpu.tar.gz` | [steelbrain/reims-vgpu，54088c08](https://codeload.github.com/steelbrain/reims-vgpu/tar.gz/54088c083375e137b27a1cc341d1333e0948c391) | `4bad5c475aaa24264a6e463b1a575d8e7cdbd2326ef102816fe8ad20dec3612b` |
| `idroid.tar.gz` | [tiann/iDroid v0.15.2，416b5ad4](https://codeload.github.com/tiann/iDroid/tar.gz/416b5ad430f1c04372f9f898c2e93a744d14bb53) | `a217e8f073f54ac78830506f913cfe46e2727d4dee701953f36029bc14e762be` |

## 断网重建

从仓库根目录运行。选择尚不存在的输出目录。输入归档的大小或摘要发生变化时，[脚本](inputs.py)会停止，不会自动下载或替换文件。

```sh
python3 -B - <<'PY'
from pathlib import Path
from continuity.reims.inputs import prepare

prepare(Path(".work/reims-inputs"), Path(".work/reims-headers"))
PY
```

[iDroid 锁定的 Reims 版本](https://github.com/tiann/iDroid/blob/416b5ad430f1c04372f9f898c2e93a744d14bb53/gpu/sources.lock)与此前实验相同。从编译器的依赖清单提取 15 个文件名，在独立临时目录按[官方补丁顺序](https://github.com/tiann/iDroid/blob/416b5ad430f1c04372f9f898c2e93a744d14bb53/gpu/patches/reims-vgpu/series)重放涉及它们的 12 份补丁，`git apply --include` 只修改所选路径。全部文件都与[记录的 SHA-256](headers.json)相符后才复制到目标目录。

## 与两次旧编译对照

mini 复现得到 15 个文件，共 677,342 字节。相对原始 Reims 只有 `reims_vgpu.h` 和 `reims_graphics_wire.h` 发生变化。下表只比较这 15 个文件。

| 对照 | 字节差异 |
| --- | --- |
| [官方 v0.15.1](https://github.com/tiann/iDroid/blob/666fa2a1caaedbe0404ad2f207abed73b1f880b3/gpu/patches/reims-vgpu/series) | 全部相同。v0.15.2 保留前 73 份补丁，新增的第 74 份未改动这些头文件。 |
| [TeslaZY 平板分支的固定版本](https://github.com/TeslaZY/iDroid/blob/31e3dabffc3c66d01e780ddb2f755d787cf554b0/gpu/patches/reims-vgpu/series#L74) | 仅 `guest/kext/src/RgfxUserClientABI.hpp` 多 380 字节，涉及私有表面同步的方法、操作和能力标志。 |

`headers.json` 的 `different_sha256` 仅列出各对照组中内容不同的文件及该组摘要。头文件一致只说明可以还原这组编译输入，仍需单独验证运行时通信、绘图结果和真机性能。
