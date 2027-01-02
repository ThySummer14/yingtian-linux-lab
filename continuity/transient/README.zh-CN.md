# 临时图像能否复用上一张的内存？

**能，但要看图像和驱动允许什么。** 在 mini 的 Lavapipe 软件 Vulkan 驱动上打开上游测试的惰性分配模拟后，连续 30 次清屏中，[iDroid v0.15.2](https://github.com/tiann/iDroid/tree/416b5ad430f1c04372f9f898c2e93a744d14bb53) 的独立纹理分配计数为 30，追加 [#6441 的固定补丁](https://github.com/tiann/iDroid/blob/c3b5af027210f4c0a579426b639aa06bdd161264/gpu/patches/metal2vulkan/Runtime-keep-a-transient-image-s-memory-for-the-next.patch) 后为 1。两版都在 CPU 上执行。没有玄戒硬件结果，也没有测帧率。

| 单张图像的像素尺寸 | 正式版，模拟开启 | 补丁版，模拟开启 | 模拟关闭，两版相同 |
|---|---|---|---|
| 3408 × 2272 | 30 | 1 | 0 |
| 2272 × 3408 | 30 | 1 | 0 |
| 2560 × 1706 | 30 | 1 | 0 |

选择这三种尺寸是为了对照[面板设置实验](../panel_size/README.zh-CN.md)。每组都新建 30 张 RGBA8 `Memoryless` 图像，每轮清屏后丢弃内容，等命令结束再开始下一轮。表中只计运行时的 `texture_allocations.count`。Lavapipe 没有可用的原生惰性内存类型。关闭模拟后都回到普通内存池，0 只说明没有增加这类独立分配。模拟开启时，测试用设备本地内存代替惰性内存，并核对每张图像的 `TRANSIENT_ATTACHMENT` 标志。这个开关无法模拟 Mali 的带宽、驱动开销或热限制。

## 额外检查

- [#6441](https://github.com/tiann/iDroid/pull/6441) 的三项原有测试通过，覆盖内存类型和尺寸选择、1170 × 2532 图像保留和逐次释放的 1 对 30 次分配、主动回收。驱动要求专用分配的图像不适用这条复用路径。
- [附加测试](lab.rs)让 33 张 16 × 16 纹理同时存活，拿到 33 个不同的内存句柄。全部释放后缓存保留 32 个。测试时钟推进到 249,999,999 ns 时仍有 32 个，再推进 1 ns 后为 0。这里观测的是可复用列表，未测系统实际收回内存的耗时。
- 两版都通过上游多重采样解析测试。**另一项上游原地读取测试在两版都失败了**，停在 `ineligible device must stay pooled` 断言，尚未走到回读。其判断只看 `feedback_loop=1` 和 `tile_image_color_read=0`。同一驱动还报告 `raster_order=1`，运行时选择 `use_inputs=1`，实际创建了临时图像。[原有补丁](https://github.com/tiann/iDroid/blob/416b5ad430f1c04372f9f898c2e93a744d14bb53/gpu/patches/metal2vulkan/Runtime-let-transient-colours-read-in-place-share-an.patch)涉及这条路径。两版在同一位置失败，无法归因于 #6441，也无法据此推断平板黑屏。

## 独立回读能否得到正确的颜色？

**两版各回读 36 张 8 × 8 的 RGBA32Uint 图像，共核对 4,608 个像素，四个通道都符合预期。** [独立测试](pixels.rs)沿用该上游用例的 AIR 着色器文本，保留原用例和断言。它另外调用运行时的 `use_inputs(1)` 和 `transient_reads` 判断读取路径，核实图像标志，再提交自己的绘制命令。

每次把临时图像清零，向每个像素的四个通道分别加 1、2、3、4。依次执行 1、3、2 轮，每次都用另一个着色器把结果写到预填 99 的可读目标。Rust 检查每个像素，Python 再独立核对原始字节和次序。两版还各验证了以下三组行为。

| 条件 | 回读次数 | 触发备用图像的次数 |
|---|---|---|
| 原始 Lavapipe 能力 | 12 | 0 |
| 模拟惰性分配 | 12 | 0 |
| 模拟惰性分配，并把可原地读取的颜色附件限制在前 4 个 | 12 | 6 |

每组都测附件序号 1 和 4，以及声明和不声明着色器读取用途。限制开启时，序号 4 的六次回读都用到备用图像。另有单字节错误、漏图、重图和错误回退的负向测试。这里的 8 × 8 是像素验证尺寸，表首三种大图只执行清屏与分配检查。原用例后续的内存不足、扩展色域等分支仍未通过该用例验证。

## 复现

在仓库根目录用 Python 3.9 以上离线核对[记录](evidence.json)。退出成功表示记录与观测一致，包含前述失败。

```sh
python3 -B -m continuity.transient
python3 -B -m unittest discover -s tests -p test_transient.py
```

重建使用 Apple Silicon、Python 3.12、Git、Rust nightly 1.101、LLVM 21 的 `llvm-as`、Android Emulator 37.3.10 自带的 Lavapipe 和 Khronos 验证层。将实际的 `cargo`、`rustc` 和 `llvm-as` 放入 PATH。准备与[锁文件](../../idroid/phase2/locks/metal2vulkan.lock)匹配的离线 Cargo 缓存。下面前三个下载命令只取公开源码，已有相同文件可跳过。

```sh
inputs=$(mktemp -d)
url=https://codeload.github.com
patch=Runtime-keep-a-transient-image-s-memory-for-the-next.patch
curl -fsSL "$url/tiann/iDroid/tar.gz/416b5ad430f1c04372f9f898c2e93a744d14bb53" -o "$inputs/idroid.tar.gz"
curl -fsSL "$url/steelbrain/metal2vulkan/tar.gz/9d1c797cecca18753654ff53e7e088c65bd083f1" -o "$inputs/metal2vulkan.tar.gz"
curl -fsSL -H 'Accept: application/vnd.github.raw+json' "https://api.github.com/repos/tiann/iDroid/contents/gpu/patches/metal2vulkan/$patch?ref=c3b5af027210f4c0a579426b639aa06bdd161264" -o "$inputs/$patch"
python3 -B -m continuity.transient --run --inputs "$inputs" --cargo-cache "${CARGO_HOME:-$HOME/.cargo}" \
    --vulkan "$ANDROID_SDK_ROOT/emulator/lib64/vulkan" --output "$inputs/result.json"
python3 -B -m continuity.transient --verify "$inputs/result.json"
```

[运行器](replay.py)在临时目录复用[现有构建逻辑](../allocation/build.py)，校验归档与补丁，复制 Cargo 的 index 和 cache，依次重建正式版的 128 个补丁及叠加 #6441 的版本。只向测试模块追加探针，保留原有测试断言和运行时代码。运行时只选择 CPU 设备，不启动 Android 模拟器或苹果系统。实测记录绑定本次驱动能力；若另一版本驱动改变读图路径，应先核对变化再更新基线。
