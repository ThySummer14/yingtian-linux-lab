# 玄戒 O3 的上传缓冲区为什么找不到可写内存？

MaliBridge 给 Linux 应用看的内存类型表与 Android 驱动的表不同。**同一组手机数据下，较新的代码给上传和间接缓冲区增加了一个 CPU 可见的候选项，图像没有增加。** 这解释了为什么图像能分配、数据上传却可能卡住。还需要平板逐资源的查询与回读，才能判定它能否用好这个候选项。

## 先分清三份数据

- [小米 18 Fold 的上报](https://github.com/ASEbrahim/MaliBridge/issues/1#issuecomment-6289737723)来自玄戒 O3 手机、Mali r56、Android 17，使用带诊断的 v0.5.1 客户端。报告者说本地增加共享候选后，手机自检从 10/13 提高到 13/13。[摘录](reported.json)只保留公开型号、版本、属性与掩码。按明细表取驱动类型 1 的属性为 `0xb`，按评论末段改为 `0x7` 重跑，5 组结果都没变。
- [iDroid #5241](https://github.com/tiann/iDroid/issues/5241) 的公开 `vkjson-xring-o3.json` 中，首个 Vulkan 设备的 22 项 `propertyFlags` 与手机明细逐项相同，堆号也与上游模型一致。前 21 项在堆 0，末项在堆 1。这份静态表没有给出下面四个资源的可用掩码，不能凭它识别机型。[双摘要](../limits/README.zh-CN.md)已核对，原附件没有入库。
- [上游自带的 XRing 测试模型](https://github.com/ASEbrahim/MaliBridge/blob/47ec18eaa9d9f83c359d56ba412a17d61ba59a66/server/server_memory.c#L1302-L1418)由代码预测掩码。[本次结果](observed.json)将预测单列为 `upstream_synthetic_model`，下表则把固定的手机掩码直接交给各版本客户端，避免用模拟值替换实测输入。

## 两张表如何对应

驱动属性 `0x7` 表示设备本地、CPU 可见且一致，`0xb` 表示设备本地、CPU 可见且有缓存。[资源掩码](https://docs.vulkan.org/refpages/latest/refpages/source/VkMemoryRequirements.html)中第 n 位指向当前表的第 n 项。比如 `0x1040` 对应驱动类型 6、12，`0x800` 对应客户端类型 11。两者的位号不能混用。

| 资源 | 手机上报的驱动掩码 | [v0.5](https://github.com/ASEbrahim/MaliBridge/blob/56c8c3a234a8c2a5ebbe3e192537c856373412ff/client/physdev.c#L104-L280) 客户端 | [v0.5.1 / v0.5.2 标签](https://github.com/ASEbrahim/MaliBridge/blob/c65062b6346ce594223afa9067bce7420fe161cc/client/physdev.c#L104-L294) 客户端 | [v0.5.3](https://github.com/ASEbrahim/MaliBridge/blob/aa09d5bbfff5653af22fd31b38a8819210488294/client/physdev.c#L283-L344)、[套件固定版](https://github.com/ASEbrahim/MaliBridge/blob/47ec18eaa9d9f83c359d56ba412a17d61ba59a66/client/physdev.c#L283-L344)、[主线快照](https://github.com/ASEbrahim/MaliBridge/blob/faae0c1e86d694b44fbff98472f103105a048b92/client/physdev.c#L283-L344) 客户端 |
|---|---|---|---|---|
| 图像 | 0x1040 | 0x1 | 0x1 | 0x1 |
| 普通缓冲区 | 0x4100 | 0x200 | 0x804 | 0x804 |
| 上传缓冲区 | 0x3 | 0 | 0x2 | 0x802 |
| 间接缓冲区 | 0x1040 | 0x1 | 0x1 | 0x801 |

两个 Git 标签都指向 `c65062b6`。[v0.5.2 发布说明](https://github.com/ASEbrahim/MaliBridge/releases/tag/v0.5.2)当时写明源码待发布，表中不能据此断言对应发布包的行为。2027-01-01 UTC 核对的主线快照为 `faae0c1e`，同 v0.5.9.1。

1. [服务端选取](https://github.com/ASEbrahim/MaliBridge/blob/c65062b6346ce594223afa9067bce7420fe161cc/server/server_memory.c#L2320-L2366)的设备本地类型为 6、8、0，合计 `0x141`。客户端前三项映射到驱动 6、0、8，只标 `0x1`，没有 CPU 可见属性。重建的 12 项客户端表与上报逐项吻合。v0.5 只有一项普通设备本地类型，表更短，共享候选位号也不同。
2. 按上报推定共享类型为驱动 14、客户端 11，客户端标记为 `0xf`。[新缓冲区分支](https://github.com/ASEbrahim/MaliBridge/blob/faae0c1e86d694b44fbff98472f103105a048b92/client/memory.c#L559-L684)只在驱动原有 CPU 可见类型、转换后缺少它、缓冲区允许共享且有共享候选时补位。禁止共享时，上传和间接分别回到 `0x2`、`0x1`。去掉一致性标记后，候选掩码不变，但没有一项同时满足 `0x7`。
3. **要验证的缺口在绑定。** 新增位映射回驱动 14，即 `0x4000`，它落在上传和间接原始掩码之外。记录的 `extra_driver_mask` 标出这个差异。[客户端分配映射](https://github.com/ASEbrahim/MaliBridge/blob/faae0c1e86d694b44fbff98472f103105a048b92/client/memory.c#L862-L875)不能证明实际分配及绑定成功。[Vulkan 01035](https://docs.vulkan.org/refpages/latest/refpages/source/vkBindBufferMemory.html)要求实际内存类型落在对应缓冲区允许的范围内。真机应以相同用途和外部句柄条件重新查询，核实最终分配类型，再检查合规绑定和读回。这里没有尝试越界绑定。

## 为什么还要记下用途和外部句柄

另跑了四版上游模型的 22 项表、图像和 5 种缓冲区用途各有无外部句柄的组合。[旧标签模型](https://github.com/ASEbrahim/MaliBridge/blob/c65062b6346ce594223afa9067bce7420fe161cc/server/server_memory.c#L1009-L1090)属性全对，图像却预测为 `0x41c0`、带句柄的间接缓冲区预测为 `0x43`。从本次选取的 v0.5.3 到主线快照，二者都为 `0x1040`。同一间接缓冲区去掉外部句柄，或同时要求 `TRANSFER_DST`，模型就给出 `0x4100`。只要求 `TRANSFER_SRC` 时，有无句柄均为 `0x3`。这几项是上游的合成规则。

[M367FC 套件](https://github.com/collegeming/xring-o3-droidspaces-package/blob/6a61f397004fb9dfd47be5f7fc94a4111cbe2d51/README.md#L1-L18)的[构建文件](https://github.com/collegeming/xring-o3-droidspaces-package/blob/6a61f397004fb9dfd47be5f7fc94a4111cbe2d51/.github/workflows/build-malibridge.yml#L62-L64)锁定 `47ec18ea`，本次抽取片段和主线逐字相同。套件另有补丁，未运行打包脚本或客户端。[Anland 兼容分支](https://github.com/collegeming/anland-mali/blob/d70e11e72d324668e7e1a781bc228620c37483e4/README.md#L1-L39)负责共享画面的交付。[iDroid #5409](../allocation/README.md)处理 Metal 私有堆纹理不兼容或需要专用分配的问题。这里没有验证这两条路径、画面、帧率或零拷贝。

## 复核

从仓库根目录运行。默认只验收本地记录。若已持有 #5241 的原始 JSON，最后一条可选命令只接受固定摘要，仅读取内存表进行比较。

```sh
python3 -B -m continuity.memory_types
python3 -B -m unittest discover -s tests -p test_memory_types.py
python3 -B -m continuity.memory_types --vkjson-stdin < vkjson-xring-o3.json
```

实跑使用 Apple Silicon、Clang C11、NDK r30 的 Vulkan 头文件。准备 [15 个固定文件](sources.json)，无需 Vulkan 驱动。以下命令可在新目录只获取这些文本，也可用已有同结构的缓存。将 `VULKAN_INCLUDE` 指向含 `vulkan/vulkan_core.h` 的可信头文件目录。

```sh
inputs="$(mktemp -d)"
python3 -B -m continuity.memory_types --urls | while read -r name url; do
    mkdir -p "$inputs/$(dirname "$name")" || exit 1
    curl -fsSL -H 'Accept: application/vnd.github.raw+json' "$url" -o "$inputs/$name" || exit 1
done
python3 -B -m continuity.memory_types --sources "$inputs" --include "$VULKAN_INCLUDE" --output "$inputs/result.json"
python3 -B -m continuity.memory_types --verify "$inputs/result.json"
```

[提取器](replay.py)校验文件后只取选型函数。[C 测试](fixture.c)输入固定的四类掩码，禁用额外驱动查询和缓存策略，使用两堆编号、共享位与一致性提升的合成条件。每版运行 4 组条件各 8 个资源，5 版合计 160 次转换。测试未分配 GPU 内存，未启动安卓或 Linux 容器。
