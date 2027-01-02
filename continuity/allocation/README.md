# Private 纹理选路之后，旧画面还能正确混色吗？

能，在这组软件 Vulkan 实验里可以。[上次实验](../heap/README.md) 只测到分配决策。这次实际创建 Vulkan 图像、绑定内存、执行渲染与复制命令、读取纹理。用自写的 [Metal 着色器](overlay.metal) 经 Apple 编译器生成 AIR，再由完整的 `metal2vulkan-runtime` 转译并绘制。宿主是 Apple Silicon，渲染端是 Android Emulator 随附的 Mesa llvmpipe CPU 驱动，启用 Khronos 校验层。没有启动 Android 或苹果系统，也没有使用玄戒驱动。

## [结果](evidence.json)

[PR 基线](https://github.com/tiann/iDroid/tree/cbbd0319d09d1d1a7431fda25e5653d49c6e210e)、[#5409 的 fe8aa808](https://github.com/tiann/iDroid/blob/fe8aa808880ce4274829775bb6dc4c1706758d42/gpu/patches/metal2vulkan/Runtime-give-unfit-Private-heap-textures-separate-ba.patch)、[v0.15.2](https://github.com/tiann/iDroid/blob/416b5ad430f1c04372f9f898c2e93a744d14bb53/gpu/patches/metal2vulkan/series) 分别应用 108、109、128 个补丁。每个条件启动三个独立进程。

| Private 条件 | 基线和 v0.15.2 | #5409 |
|---|---|---|
| 兼容 | 在堆内绑定 | 相同 |
| 首次尺寸全零再重试 | 首次报不支持，重试恢复 | 首次报 Vulkan 错误，重试恢复 |
| 强制专用分配 | 尺寸查询拒绝 | 两张图各自绑定，独立分配合计 80 KiB |
| 查询返回不兼容内存类型 | 尺寸查询拒绝 | 两张图改用池中空间，实际占位 80 KiB，整块 64 MiB |

36 次里 12 次在尺寸查询阶段停止，未计作绘制成功。其余 24 次各做 10 次 128×80 读回，合计 2,457,600 像素，颜色和 alpha 全部符合预期。两个非重叠位置分别放动态画面和旧帧快照。先移动带半透明圆角的卡片，再释放动态纹理，在原偏移重建。旧帧仍逐字节相同，白底和黑底的预乘 alpha 混色也正确。每次都另做一次关闭混色的反例，白底有 6,352 个像素出错，包含 80 个半透明边缘像素。

- [注入点](observed.rs) 只对目标纹理生效。专用条件同时收紧查询和分配要求。不兼容条件仅替换尺寸查询的类型位。驱动只提供一种内存类型，真正绑定时始终使用驱动允许的类型。未模拟玄戒物理内存布局、压缩或 IOSurface。
- 内存增量在取得同一个 128 KiB 堆块后、创建中转图前采样。64 MiB 是运行时持有的池块大小，不代表实机常驻内存。每条完成的正常路径 `bytes_copied` 都是 901,120 字节，含上传和回读，排除程序显式 blit，不能当作总带宽。
- `wait_idle` 后有 7/24 次全设备纹理字节计数尚未清零，含中转纹理。再观察至多一秒，24/24 已清零。拆除设备后所有进程的纹理及内存块跟踪计数均为零。延迟释放次数可能随调度变化。

还需在平板上确认应用实际命中的分支、图像是否能绑定、切换前后台及锁屏后是否保留快照，并比较峰值内存。此实验没有复现或修复 [#5241](https://github.com/tiann/iDroid/issues/5241) 的系统界面问题。

## 复现

本次使用 Python 3.12、Git、Rust nightly 1.101、Apple Metal 编译器和 Vulkan 1.4.363。让实际的 `cargo`、`rustc` 和 `metal` 出现在 PATH 中。需要与 [锁文件](../../idroid/phase2/locks/metal2vulkan.lock) 配套的独立离线 Cargo 缓存。每次会在临时目录复制其 `registry`。从仓库根目录运行，已有三个校验过的输入可直接指定目录跳过下载。

```sh
inputs="$(mktemp -d)"
python3 -B -m continuity.allocation --urls | while read -r name url; do
    curl -fsSL -H 'Accept: application/vnd.github.raw+json' "$url" -o "$inputs/$name" || exit 1
done

python3 -B -m continuity.allocation --inputs "$inputs" \
    --cargo-cache "$CARGO_HOME" --vulkan "$ANDROID_SDK_ROOT/emulator/lib64/vulkan" \
    --repeats 3 > "$inputs/allocation.json"
python3 -B -m unittest discover -s tests -p test_allocation.py
```

实验按版本串行构建，每次限两个编译任务。渲染子进程只接受已开启校验层的 llvmpipe。复跑时比较 `shared_readbacks` 和各组绑定、内存增量及拒绝阶段，`release_samples` 保留每次观测值。单元测试独立检查漏帧、错误混色、缺失校验层及提前结束的记录，无需编译或设备。
