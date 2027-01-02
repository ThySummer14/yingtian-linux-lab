# 画面交到 Android 后，颜色和透明度还对吗

**六组 ARM64 模拟器配置均能用 Reader 和直接 AHB 交付图像，也能在同一连接里交替使用两条路径。** [72 组记录](observed.json)中，18 组正常输入的原图、旋转、叠白底和行尾填充都没有差异。其余 54 组都准确发现了预先加入的错误。

[路由实验](../route/README.zh-CN.md)核对 [iDroid #6338](https://github.com/tiann/iDroid/pull/6338) 何时偏好 Reader。这里进一步测试收到的内容。使用官方 [v0.15.2](https://github.com/tiann/iDroid/releases/tag/v0.15.2) 源码，涉及的八个文件与 [#6338 当时的提交](https://github.com/TeslaZY/iDroid/tree/15dae1f757c5991162aa1a9c15cf6adc305ede4d) 逐一核对过，内容相同。

## 哪段代码真的跑了

1. [探针](probe.cpp)用 CPU 生成图案。Reader 路径向原始 [AImageReader](https://github.com/tiann/iDroid/blob/416b5ad430f1c04372f9f898c2e93a744d14bb53/gpu/host/display_out.hpp#L240-L269) 的窗口投递图像。直接路径为上游的 [AHB 回调](https://github.com/tiann/iDroid/blob/416b5ad430f1c04372f9f898c2e93a744d14bb53/gpu/host/display_out.hpp#L76-L92)分配两个硬件缓冲区，额外声明 CPU 可写。
2. 上游 [DisplayOut](https://github.com/tiann/iDroid/blob/416b5ad430f1c04372f9f898c2e93a744d14bb53/gpu/host/display_out.hpp#L647-L735) 取得画面，经进程内一对 UNIX 套接字[传递真实句柄和帧序号](https://github.com/tiann/iDroid/blob/416b5ad430f1c04372f9f898c2e93a744d14bb53/gpu/host/display_out.hpp#L475-L551)。接收端使用 [display.c 的数据包解析、缓存与查找代码](https://github.com/tiann/iDroid/blob/416b5ad430f1c04372f9f898c2e93a744d14bb53/app/jni/display.c#L1205-L1312)。[构建器](build.py)只在临时副本中增加测试入口，逐次调用上游的可见性与释放处理逻辑。
3. [GLES 消费端](pixels.hpp)通过 EGL 导入刚收到的硬件缓冲区，轮流旋转 0°、90°、180°、270°，分别读回原色和按预乘 alpha 混合到白底的结果。输入为 129×83，模拟器返回的行跨度是 129 像素。读回另设 131 或 85 像素的奇数行跨度，每行末尾 8 个字节必须保持原值。

每组投递 12 帧，收到新帧后再读一次尚未释放的上一帧，共 23 次取样，每次做两种读回。中途在两帧都被持有时模拟显示层隐藏、重复一条旧释放回执、恢复显示，确认两帧都还能读。结束时检查 12 次释放和未归还的缓冲区数。Reader 和直接 AHB 各注册 2 个句柄。交替模式每两帧换一次，切换 5 次，注册 4 个句柄。

| 第六帧的改动 | 原图出现差异的字节数 | 混合后出现差异的字节数 |
| --- | --- | --- |
| 无 | 0 | 0 |
| 一个像素的红色最低位 | 2 | 2 |
| 一个像素的 alpha 最低位 | 2 | 6 |
| 17×13 区域还在显示上一帧 | 442 | 442 |

第六帧会被读取两次。一个透明度字节改变时，白底对红、绿、蓝三通道的贡献都会变，因此混合后共发现 6 处不同。

本实验手动选择路径，接收端在 SurfaceControl 前停下。没有启动 iDroid、macOS 或 iPadOS，没有测 SurfaceFlinger 合成、物理转屏、真实屏幕显示、异步扫描释放时序或帧率。不能用它判断小米平板上哪条路径更快。模拟器后端名称只描述启动配置。

## 复现

从仓库根目录运行。默认只核对本地记录，不启动 ADB。

```sh
python3 -B -m continuity.present
python3 -B -m unittest discover -s tests -p test_present.py
```

重新运行需要 Apple Silicon、Python 3.12、Git、NDK r30、[模拟器环境](../../deploy/lab/README.md#android)和[两份固定源码归档](../reims/inputs.zh-CN.md)。脚本只使用自己启动的临时模拟器及专属 ADB 服务，依次测试 host、SwiftShader 和 Lavapipe。输出文件需尚不存在。

```sh
export ANDROID_HOME="$PWD/idroid/.work/phase2/tools/android"
export PATH="$ANDROID_HOME/platform-tools:$PATH"
image16="$ANDROID_HOME/system-images/android-37.2/google_apis_ps16k/arm64-v8a"
python3 -B -m continuity.present --sources .work/reims-inputs \
  --image-16k "$image16" --output .work/present.json
python3 -B -m continuity.present --verify .work/present.json
```

省略 `--image-16k` 时只测 4 KiB，复核该报告时加 `--only-4k`。每组数据的字段顺序见记录内的 `columns`，只保存归档与代码摘要、环境分类和计数。

## 接入独立的 Reims 读回

探针另支持 `reader metal`、`ahb metal` 和 `mixed metal`。这个接口独立于上面的 72 组记录。它在临时模拟器工作目录读取 `frames.bgra`，共 4 帧 163×99 的预乘 BGRA8，每行 1,024 字节，填充为 `0x5a`。首两帧应相同，其余画面应各不相同。数据经过 CPU 读回和通道转换。每组 4 帧、7 次取样，交替模式在第二帧后切换。用 `metal-red` 可对第三帧注入一处红色错误。[结果检查](checks.py)核对原图、混合结果和缓冲区归还情况。
