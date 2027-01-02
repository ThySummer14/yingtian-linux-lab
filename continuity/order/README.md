# 两份 IOSurface 副本何时读到新画面？

[#6343](https://github.com/tiann/iDroid/pull/6343) 的读写等待需要主机配合。把补丁单独应用到 [基线](https://github.com/tiann/iDroid/tree/6f3c0a6fb2c441aaaad75e03e4f7aa39dda46127)，默认路径和补丁前行为相同。这个问题涉及另一份副本何时可读，与 [#5409 是否能分配纹理](../allocation/README.md) 分开测试。

## [测到的行为](evidence.json)

在 macOS 的匿名 IOSurface 上用两个独立的 CPU 可访问 MTLBuffer 表示两份进程私有副本。Apple Metal blit 写完新帧后，先让读线程尝试上传，写线程随后才把新帧写回 IOSurface，更新 seed 并结束登记。每次取样再用 Metal 复制到独立读回缓冲，检查全部 4,096 字节。每行重复 8 次。

| 条件 | 首次获取 | 写回后重读 |
|---|---|---|
| 基线或 PR 默认能力 | 旧帧 | 新帧 |
| 测试回调提供同步 | 等待后得到新帧 | 新帧 |
| 回调拒绝登记或读取 | 旧帧 | 新帧 |
| 回调拒绝写回 | 等待后仍是旧帧 | 仍是旧帧 |

随后 CPU 重写同一表面，各组均读到新值。模拟命令失败只传入失败状态。同步回调装载时保留 CPU 值，默认路径仍复制写入端内容。记录中的 17、84、152、230 分别代表旧帧、新帧、CPU 改写和失败状态下的待写内容。

[客机补丁](https://github.com/tiann/iDroid/blob/8adfd849c9955a5249e666018f68f7fea1a560fc/gpu/patches/reims-vgpu/Order-reads-of-private-IOSurface-copies-after-write-.patch) 仅在 kext 功能位 36 有效时安装回调。[主机功能表达式](https://github.com/tiann/iDroid/blob/416b5ad430f1c04372f9f898c2e93a744d14bb53/gpu/host/gpu-host.cpp#L2287-L2302) 即使打开所有可选输入也得到 86100530，缺少该位。[回放内核](https://github.com/tiann/iDroid/blob/416b5ad430f1c04372f9f898c2e93a744d14bb53/kernel/gpu.cpp#L2608-L2614) 该字段为零。[基线到发行版的差异](https://github.com/tiann/iDroid/compare/6f3c0a6fb2c441aaaad75e03e4f7aa39dda46127...416b5ad430f1c04372f9f898c2e93a744d14bb53) 未改这两处。

实验临时编译原上传、写回、seed、登记和回调门控代码。测试夹具提供数据字段、简化日志、显式调度及模拟同步服务。基线和补丁均通过原版读写锁、读取和持有测试。三个改动的 Objective-C++ 文件语法检查通过，RgfxMetalDevice.mm 两边均有 counterSets 属性警告。仅测单进程双线程、一个表面和一对读写方，未运行完整命令调度、真实跨进程服务或苹果客机。提前读取旧帧并不能单独证明真实应用发生了错误。

## 复现

使用带 Metal 的 Mac、Python 3.12、Git 和 Apple clang++。从仓库根目录运行。已有三个校验输入可跳过下载。

~~~sh
inputs="$(mktemp -d)"
python3 -B -m continuity.order --urls | while read -r name url; do
    curl -fsSL -H 'Accept: application/vnd.github.raw+json' "$url" -o "$inputs/$name" || exit 1
done
python3 -B -m continuity.order "$inputs" > "$inputs/order.json"
cmp continuity/order/evidence.json "$inputs/order.json"
python3 -B -m unittest discover -s tests -p test_order.py
~~~

不同 SDK 的编译警告数可能不同。比对时先检查功能位与每组像素值。
