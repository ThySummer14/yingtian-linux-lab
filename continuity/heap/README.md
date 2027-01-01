# iDroid 的 Private 纹理能否改走独立分配？

**在这两类合成输入下，[v0.15.2](https://github.com/tiann/iDroid/releases/tag/v0.15.2) 拒绝尺寸查询，[#5409](https://github.com/tiann/iDroid/pull/5409) 选择了独立分配。** 两类输入分别要求专用分配、排除堆使用的内存类型。这里执行到选路为止，没有向 GPU 申请显存。黑屏、时钟静态快照、圆角和图标仍需逐项验证。

2027-01-01 读到的 `main` 与 v0.15.2 都是 [416b5ad4](https://github.com/tiann/iDroid/tree/416b5ad430f1c04372f9f898c2e93a744d14bb53)。用 [PR 基线](https://github.com/tiann/iDroid/tree/cbbd0319d09d1d1a7431fda25e5653d49c6e210e)、[PR 提交](https://github.com/tiann/iDroid/tree/fe8aa808880ce4274829775bb6dc4c1706758d42)、官方版做相同测试。两套补丁队列前 108 和 68 项分别相同，基线和官方抽取的运行时代码散列及本次结果完全一致。已合入的 [#4513](https://github.com/tiann/iDroid/pull/4513) 处理 Shared。类似的 [#5216](https://github.com/tiann/iDroid/pull/5216) 仍在讨论，设备是小米 18 Fold。

## [实测记录](evidence.json)

| 输入 | 基线及官方 | #5409 |
|---|---|---|
| 兼容的普通 Private 纹理 | 走堆内存 `Heap` | 相同 |
| 专用分配或内存类型不兼容 | 查询拒绝 | 逻辑尺寸 4096 字节、对齐 256，选 `HeapOwn`。严格查询仍拒绝 |
| 上述独立分配请求偏移错位或越界 | 查询先拒绝 | 通过尺寸查询，位置检查拒绝 |
| Shared 排除 Shared 类型但接受 Private | 选 `HeapOwn` | 相同 |
| 尺寸为零、内存类型仍兼容 | 返回尺寸 0，测试跳过放置 | 返回 Vulkan 错误 |
| 相同请求第一次获明确拒绝，第二次可成功 | 问 2 次，第 2 次成功 | 问 1 次，第 2 次沿用拒绝 |
| 第一次参数无效或无应答，第二次可成功 | 问 2 次，第 2 次成功 | 相同 |

脚本从校验过的源码临时抽出 [运行时函数和 7 个上游测试](https://github.com/tiann/iDroid/blob/fe8aa808880ce4274829775bb6dc4c1706758d42/gpu/patches/metal2vulkan/Runtime-give-unfit-Private-heap-textures-separate-ba.patch#L204-L488)，给定合成内存需求、块、设备类型和描述符，运行真实的尺寸、缓存、位置检查和资源来源选择函数。每版跑 11 组输入。Rust 测试 7/7 通过。三版均用原始 C++ 序列化器及 [上游查询测试](https://github.com/tiann/iDroid/blob/fe8aa808880ce4274829775bb6dc4c1706758d42/gpu/patches/reims-vgpu/bundle-cache-heap-texture-size-refusals-and-keep-IPC.patch#L263-L309) 的模拟应答器，通过各自的测试，另跑 4 组相同请求。Rust 和 C++ 分开执行。解码器如何映射错误、内部视图是否先做严格查询，仅做源码核对。

注意 `empty_mask` 也会选 `HeapOwn`，此时没有任何可用的内存类型。选路成功无法证明分配成功。两块独立分配的纹理即使放置区间重叠也不能靠该区间共享字节。若首次拒绝被误判为持久拒绝，缓存还会延迟恢复。

## 离线复现

本次使用 Apple Silicon、Python 3.12、Git、独立 rustc 1.101.0-nightly 和 Apple clang++ 21。已有缓存时，将三份 tar.gz 和两个补丁按 `--urls` 输出的文件名放进同一目录，直接运行后半段。脚本只读取这些输入，临时构建结束后自动清理。

```sh
cd continuity/heap
inputs="$(mktemp -d)"
python3 -B probe.py --urls | while read -r name url; do
    curl -fsSL -H 'Accept: application/vnd.github.raw+json' "$url" -o "$inputs/$name" || exit 1
done

# rustup 用户可指定 RUSTC="$(rustup which rustc)"，避免临时 HOME 改变工具链选择。
python3 -B probe.py "$inputs" > "$inputs/run.json" && cmp evidence.json "$inputs/run.json"
```

没有 Apple SDK 时可用 `--host-only` 只跑 Rust，跳过 C++ 后无须和完整 JSON 比较。脚本不下载依赖，也不运行上游构建脚本。

## 拿到平板后

在同一 O3 驱动、同一 iPadOS 版本和相同图标配置下，只换 PR 基线与完整的两份补丁，重放相同的壁纸切换、时钟停动和浅色圆角场景。单独记录 `HeapOwn` 实际命中与分配成功数、`HeapTexture` 拒绝、无效资源、每次呈现的额外复制字节和固定区域的画面差异。丢日志标为缺测。[最终提交的平板冒烟](https://github.com/tiann/iDroid/pull/5409#issuecomment-8186040798) 未采集完整诊断。[图标问题](https://github.com/tiann/iDroid/issues/5241) 另按 CPU/GPU、冷/热缓存交叉验证。
