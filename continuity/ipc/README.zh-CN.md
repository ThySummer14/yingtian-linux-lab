# 绘图和显示分开运行，旧帧还会被误收吗？

**在这次安卓模拟器对照中，重复通知没有提前释放正在显示的图。** 用同一个小应用的两个进程分别绘图和显示，检查了 40 组、160 帧。另有 16 组在第二帧模拟暂停，回放已经处理过的第一帧回收通知，旋转四次，再恢复送图。全部收到第三、第四帧。和[单进程实验](../window/README.zh-CN.md)分开计数。

[逐次记录](observed.json) · [原始合成检查](../reims/composition.zh-CN.md) · [离线页使用说明](../../deploy/lab/README.md#display-companion)

## 用什么来辨认一张图

一帧有两个不同的编号。安卓的[缓冲区标识](https://developer.android.com/ndk/reference/group/a-hardware-buffer#ahardwarebuffer_getid)用来辨认同一块内存。iDroid 的[交付序号](https://github.com/tiann/iDroid/blob/416b5ad430f1c04372f9f898c2e93a744d14bb53/kernel/display_link.h)用来判断收到的是哪一次归还。内存可以复用，旧序号的通知不能归还新帧。两个进程里的指针不能直接比较。这些编号只在测试进程中使用，公开结果只保留计数。

1. [临时应用](AndroidManifest.xml)没有申请权限。[私有服务](Producer.java)在独立进程中运行，检查调用方属于同一应用且进程不同。Binder 交给两端两对私有套接字。一对传送画面和回收通知，另一对让测试代码逐步核对序号、内存和时序。没有公开监听端口。
2. 服务端继续使用自写 Metal 图案、适配后的 HXNU 图形服务和官方 iDroid v0.15.2 的 Reims 库。画面从 [DisplayOut](https://github.com/tiann/iDroid/blob/416b5ad430f1c04372f9f898c2e93a744d14bb53/gpu/host/display_out.hpp) 的 AImageReader 或直接 AHB 路径送出。界面进程用[提取的接收逻辑](../present/build.py)登记缓冲区，核对两边持有的内存标识、送达的序号和像素，确认传给 Java 的仍是同一块内存。
3. 安卓通过 [NDK 窗口回调](https://developer.android.com/ndk/reference/group/native-activity#asurfacetransaction_setbufferwithrelease)交回同步文件。回调线程只登记结果。测试线程用[上游发送函数](https://github.com/tiann/iDroid/blob/416b5ad430f1c04372f9f898c2e93a744d14bb53/app/jni/display.c#L241-L261)传回文件描述符。[绘图端](host.inc)检查收到了带信号的包，并确认相应序号已从持有表中移除。[界面端](viewer.inc)还要等待本地那份同步文件，检查操作正常完成。收到文件本身不能证明信号已经触发。
4. 转屏组先报告当前不再接收新画面，再把第一帧的回收包多发一次。验证第二帧仍被绘图端持有，旋转 90°、180°、270° 和 0°。每次都核对原窗口内的画面和边框。恢复送图时再检查一次原图。这里模拟了协议层的暂停，窗口一直存在，未执行整机休眠或销毁活动。

## 结果怎么读

4 KiB 和 16 KiB 内存页各用 host 与 Lavapipe 启动模拟器。SwiftShader 在之前的 Reims 检查中未通过，未计入这次对照。每个环境和每种接收方式各有五组。常规组覆盖 320 × 192、3408 × 2272、2272 × 3408，暂停转屏组覆盖前两个尺寸。每组交付四帧。相比单进程，选择同样的原图、NDK 接口、尺寸和渲染设置，分别核对窗口内变化的像素、边框和回收数。允许等待稳定期间的重试次数不同。

| 接收方式 | 正式交付 | 随帧交来的就绪信号 | 发回绘图进程的释放信号 | 旧通知对照 | 保持同一张图的转向次数 |
|---|---:|---:|---:|---:|---:|
| AImageReader | 80 帧 | 80 | 80 | 8 组 | 32 |
| 直接 AHB | 80 帧 | 80 | 80 | 8 组 | 32 |

40 组共采样 304 个窗口状态，每个状态连续两次与参考图一致。没有采样失败或过渡期图像不符。保留新图时重读上一帧共 120 次，像素仍正确。160 次正式交付各带一个新的缓冲区登记。没有观察到同一序列中重复使用已登记内存，也未收到额外重放的画面。重复的是第一帧的回收通知。未覆盖缓存复用、重连、没有就绪信号的交付或图像重放。

本实验只把自写应用的图像从绘图服务交给安卓窗口。只读取测试应用自己的窗口，未保存截图。另有 GLES 读回、调试握手和逐步等待，无法用来判断零拷贝、帧率、耗电或真实调度。未运行 Apple 的窗口服务、完整 iDroid 应用或玄戒 O3。需要在平板上另测锁屏、切回前台、窗口重建、进程意外退出及真实图形驱动。

## 复查与重跑

仓库中的默认运行只读已有文件，无需安卓设备。

```sh
python3 -B -m continuity.ipc
python3 -B -m unittest discover -s tests -p test_ipc.py
```

实际重跑使用[同一套受校验输入和工具](../window/README.zh-CN.md#复查)。程序从现有窗口检查生成临时应用，只向隔离环境内刚创建的模拟器安装。每轮前后只关闭测试包 `lab.yingtian.ipc`，避免沿用上一轮的渲染进程。输出要求使用新文件名。

```sh
python3 -B -m continuity.ipc \
  --sources .work/hxnu --headers .work/reims-inputs \
  --apk .work/deploy/cache/iDroid-v0.15.2.apk \
  --image-16k "$image16" --output .work/ipc-run.json
python3 -B -m continuity.ipc --verify .work/ipc-run.json
```

只测 4 KiB 时省去 `--image-16k`，复查新记录时加 `--only-4k`。工具不会把真实设备加入目标列表。
