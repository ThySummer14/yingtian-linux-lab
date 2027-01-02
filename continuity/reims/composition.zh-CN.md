# 把半透明窗口交到 Android，再核对像素

**同一张自制图案经 Reader 和直接 AHB 两条路径都能交到 Android。** 四组可运行的 ARM64 模拟器配置各测两条路、两个尺寸，每次交付四帧，共 64 帧。每组序列另外三次保留上一帧，同时重查来源与接收端，合计各 48 次。另两组 SwiftShader 在运行时要求检查处停止，没有画面。查看[完整记录](../evidence/composition.json)或执行以下命令离线核对。

```sh
python3 -B -m continuity.reims --compose
python3 -B -m unittest discover -s tests -p test_composition.py
```

[后续实验](../window/README.zh-CN.md)将这两条接收路径接到自己的安卓窗口，额外核对窗口截图和回收通知。两次实验的帧数分别统计。

## 比清屏多测了什么

[基础实验](README.zh-CN.md)检验命令、共享内存和大图回读。本轮用 Apple 编译器编译[自写 Metal 程序](layers.metal)，把 `metallib` 交给实验适配后的 HXNU 图形服务和 [iDroid v0.15.2](https://github.com/tiann/iDroid/releases/tag/v0.15.2) 的 ARM64 图形库。实验客户端自行安排绘制顺序，没有运行 Apple 的窗口服务。

- **透明度和旧画面**。先把半透明红色圆角图案存到一张新纹理，再修改原图。分别尝试直接复制、覆盖蓝底、停 40 毫秒再画、换成绿底。每个阶段用[独立的 CPU 计算](pattern.hpp)核对颜色及行尾。离屏尺寸为 163×99、3408×2272 和 2272×3408。等待 40 毫秒只是静止画面对照。
- **局部重绘**。在原附件保留已有内容，片元着色器从 `[[color(0)]]` 读取旧颜色。只在 99×67 的矩形内混合绿色，检查边缘与未更新区域。这个小场景直接覆盖“旧内容被清掉”及“画错区域”两种现象。
- **交付**。[连接程序](display.cpp)分别接入 iDroid 的 `AImageReader` 和直接 `AHardwareBuffer` 接收流程。320×192、3408×2272 各画蓝底、局部混合、换绿底、恢复蓝底。独立核对生产端和接收端的像素，再释放前一幅图。这里没有经过 CPU 截图再送去显示。另有一路故意经过 CPU 复制，交给[接收端探针](../present/README.zh-CN.md)交替测试两种方式，单独记录。

## 怎么知道检查器真的能发现错误

1. 将编译中间产物 AIR 直接当作库输入，预期在建库时因格式不对而被拒绝。
2. 把通道映射全部设为常数零。原图可写出，复制的快照出现 **6736 个错误像素**，验证器必须在这一步停下。实验修正的是我们自己创建的纹理描述。不能据此认定平板黑屏来自这个参数。
3. 对经 CPU 复制的输入只改变一处红色。接收端检查这一帧及保留的上一帧，区分红色、透明度、其余通道和行尾填充。结果各自与预先计算的计数匹配。没有把超时、驱动退出或其他失败算作通过。

**边界**。host 图形转发和 Lavapipe 分别在 4 KiB、16 KiB 内存页环境完成实验。SwiftShader 的两种页大小都缺少所需功能。全分辨率像素吻合不能证明硬件加速、零拷贝、帧率、真实唤醒或苹果系统已经可用。图标、窗口装饰和实际合成顺序还须由目标系统验证。参见[独立的 Android 窗口实验](../panel/README.zh-CN.md)、[私有纹理](../allocation/README.md)、[两份副本何时同步](../order/README.md)与[玄戒条件](../limits/README.zh-CN.md)。

## 复测

使用[基础实验的准备步骤](README.zh-CN.md#复现)。还需有可运行 `xcrun -sdk macosx metal` 和 `metallib` 的 Xcode 工具链。固定输入只在本地使用。脚本校验归档和图形库，从源码构建，在新建的临时模拟器内运行。对照数据只包含版本、摘要、固定步骤和结果。

```sh
python3 -B -m continuity.reims --compose --sources .work/hxnu \
  --headers .work/reims-inputs --apk .work/deploy/cache/iDroid-v0.15.2.apk \
  --image-16k "$image16" --output .work/reims-composition.json
python3 -B -m continuity.reims --compose --verify .work/reims-composition.json
```
