# 候选补丁与实验对照

这些文件是针对 [2027-01-01 实验快照](../RESULTS.md)的源码差异。它们没有提交到上游，不能当成可以安装到平板上的驱动。先保留原样对照，再在独立的源码副本上测试。

| 文件 | 作用范围 | 对照与限制 |
|---|---|---|
| [metal2vulkan-own-pixel.patch](metal2vulkan-own-pixel.patch) | 两版完成各自上游补丁序列之后的 `work/src/metal2vulkan` | 处理采样和第二平面尾段的索引偏移，约束可接受的使用方式，增加正反例。恢复两个测试，基准表仍有差异。[官方](../reports/shader-candidate-base.json) · [平板](../reports/shader-candidate-t15.json) |
| [reims-linear-layout-header.patch](reims-linear-layout-header.patch) | 两版的 `work/src/reims-vgpu` | 补上既有函数对应的 C 头文件声明。两个分支导出子集各 3/3，通过 C 与 C++ 编译链接。[结果](../reports/exports.json) |
| [t15-legacy-loopback.patch](t15-legacy-loopback.patch) | 仅平板分支根目录 | 调整旧式环回查询响应，补充无 MTU 的断言。依据 [Darwin 27.2 参考值](../reports/reference.json)，其他 Darwin 版本未测。 |
| [t15-vnode-test.patch](t15-vnode-test.patch) | 仅平板分支的测试 | 更新三种目录事件的期望，并补一项不延长文件的覆盖写入。不改事件实现。 |
| [threadinfo-page-alignment.patch](threadinfo-page-alignment.patch) | 两版的测试 | 根据主机页面大小对齐传给 pthread 的测试栈。[独立验证](../reports/thread-stack.json) |
| [locktest-page-padding.patch](locktest-page-padding.patch) | 两版的测试 | 依页大小调整预填充，让压力测试只剩一次补充空间，保留故意填多的失败对照。[独立验证](../reports/arena.json) |

[mode8-copy-test.patch](../fixtures/mode8-copy-test.patch) 模拟不支持直接导入的情形。[eager-preparation-only.patch](../fixtures/eager-preparation-only.patch) 比较提前计算的成本取舍。两者仅用于实验，均未放入上表的候选集。

## 检查适用范围

在准备好两版源码及其图形补丁后，从 `idroid` 目录运行以下只读预检。原版不需要应用平板分支特有的两个文件。

```sh
root="$PWD"
for variant in base t15
do
  tree="$root/.work/phase2/$variant"
  git -C "$tree/work/src/metal2vulkan" apply --check "$root/phase2/patches/metal2vulkan-own-pixel.patch"
  git -C "$tree/work/src/reims-vgpu" apply --check "$root/phase2/patches/reims-linear-layout-header.patch"
  git -C "$tree" apply --check "$root/phase2/patches/threadinfo-page-alignment.patch" "$root/phase2/patches/locktest-page-padding.patch"
done
git -C "$root/.work/phase2/t15" apply --check "$root/phase2/patches/t15-legacy-loopback.patch" "$root/phase2/patches/t15-vnode-test.patch"
```

`git apply --check` 仅说明文本能套用。对应的编译、运行和失败对照见[复现实验](../REPRODUCE.md)。

## 源码与许可

2027-01-01 制作。iDroid 主工程差异基于 [tiann/iDroid](https://github.com/tiann/iDroid/tree/666fa2a1caaedbe0404ad2f207abed73b1f880b3) 和 [TeslaZY/iDroid](https://github.com/TeslaZY/iDroid/tree/31e3dabffc3c66d01e780ddb2f755d787cf554b0) 的 GPL-3.0-or-later 源码。Copyright (C) 2026 the iDroid authors. [GPL 正文](../LICENSE)。

图形依赖原仓库提供 GPL-2.0-or-later 或 LGPL-3.0-or-later 选择，详见 [metal2vulkan 许可](https://github.com/steelbrain/metal2vulkan/blob/9d1c797cecca18753654ff53e7e088c65bd083f1/LICENSE) 和 [reims-vgpu 许可](https://github.com/steelbrain/reims-vgpu/blob/54088c083375e137b27a1cc341d1333e0948c391/LICENSE)。这里的差异基于已叠加 iDroid 补丁的工作树，按兼容的 GPL-3.0-or-later 分发。原项目及各自贡献者保留相应权利。没有在此重发完整依赖库或其二进制。
