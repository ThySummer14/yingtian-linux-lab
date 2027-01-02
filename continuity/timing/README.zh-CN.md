# S12 拖窗时，编号跳了就算丢帧吗？

**不能只看编号。** [SwapBegin 每次分配新编号](https://github.com/TeslaZY/iDroid/blob/b74d379072901cfa5f8cdc8b2cf8b9b194696f6a/kernel/iokit.cpp#L8185-L8189)。macOS 只动光标时，即使仍指向上一张桌面图，[也可以留在本地更新](https://github.com/TeslaZY/iDroid/blob/b74d379072901cfa5f8cdc8b2cf8b9b194696f6a/kernel/iokit.cpp#L8244-L8310)。这里假设没有其他合成工作和同步事件。因此两张送给主机的画面编号可以不相邻。上游[主机在呈现锁内另取连续票号](https://github.com/TeslaZY/iDroid/blob/b74d379072901cfa5f8cdc8b2cf8b9b194696f6a/gpu/host/gpu-host.cpp#L5094-L5099)，[未拿到采样锁就跳过该次](https://github.com/TeslaZY/iDroid/blob/b74d379072901cfa5f8cdc8b2cf8b9b194696f6a/gpu/host/gpu-host.cpp#L5154-L5162)。

[测试程序](cursor.cpp)在临时目录编译上述编号、图层筛选和提交条件。每次都给出同一张有效桌面和一个光标，桌面图层固定有效，不读取真实 IOSurface。连续两次纯光标更新都未进入 `swap_end`。加上等待事件、发信号事件、混合图层、缺失掩码或改成非 Mac 路径时，测试中的相应请求会进入 `swap_end`。进入这个函数仍不能证明画面已上屏。

## 固定负载的回放

[测试服务](https://github.com/TeslaZY/iDroid/blob/b74d379072901cfa5f8cdc8b2cf8b9b194696f6a/tests/host/framehinttest.cpp#L2701-L2839)收到的合成数据每 32 ms 一张，末段 4 ms。下表每格依次给出合格窗口数和向假服务发送结构化 GPU 报告的次数。旧条件按[上游的相邻编号模型](https://github.com/TeslaZY/iDroid/blob/b74d379072901cfa5f8cdc8b2cf8b9b194696f6a/gpu/perf/compositor_swap_ids.py#L16-L43)计算，当前条件在固定版 C++ 中实跑。

| 送到主机的客体编号 | 要求客体编号每次加一 | 要求主机票号连续 |
|---|---:|---:|
| 1、2、3、4、5 | 4 / 3 | 4 / 3 |
| 1、5、7、12、13 | 1 / 0 | 4 / 3 |
| 1、2、3、6、7、8、9 | 5 / 3 | 6 / 5 |

[采集器](https://github.com/TeslaZY/iDroid/blob/b74d379072901cfa5f8cdc8b2cf8b9b194696f6a/gpu/host/compositor_gpu_work.hpp#L26-L69)拒绝客体编号为零、重复、逆序或模 2³² 差值达到 2³¹ 的情况。它略过第一笔完成记录，排除跨过交换时刻的工作。24 个边界样本覆盖票号漏采、刷新率切换、乱序、队列混用、时段重叠及以下限制。

- 32 笔完成记录可用，第 33 笔会让该窗口失效。间隔恰好 100 ms 可用，再多 1 ns 就拒绝。
- 32 ms 窗口中，8 ms GPU 忙时刚好够采样。计入 4 ms 末段后仍未超过本例的 12,499,999 ns 预算。[连续两次超预算才尝试结构化报告](https://github.com/TeslaZY/iDroid/blob/b74d379072901cfa5f8cdc8b2cf8b9b194696f6a/gpu/host/frame_hint.hpp#L438-L459)，缺少 API 或服务拒绝时保留原报告。
- 这项[可选提示默认关闭](https://github.com/TeslaZY/iDroid/blob/b74d379072901cfa5f8cdc8b2cf8b9b194696f6a/gpu/host/gpu-host.cpp#L273)，[由启动参数开启](https://github.com/TeslaZY/iDroid/blob/b74d379072901cfa5f8cdc8b2cf8b9b194696f6a/gpu/host/gpu-host.cpp#L6178-L6181)。上报数不能换算成帧率、GPU 利用率或提速幅度。[作者也区分了回放和设备实测](https://github.com/TeslaZY/iDroid/blob/b74d379072901cfa5f8cdc8b2cf8b9b194696f6a/docs/gpu/xring-o3-s12-gpu-duration.md#L36-L51)。

## 黑行能辨认是哪块缓冲区吗？

17 张静止亮页按 2 × 2 像素取平均，得到 256 × 40 的灰度图。[上游分析器](https://github.com/TeslaZY/iDroid/blob/b74d379072901cfa5f8cdc8b2cf8b9b194696f6a/gpu/perf/black_rows.py#L17-L48)和本地针对三档灰度写的检查都找出 6 段局部变黑。每段只看首帧，其中 2 段没有可定位的边缘。全黑帧不在计数中。

| 假设每行字节数 | 边缘落在 4 KiB 边界 | 边缘落在 16 KiB 边界 |
|---|---:|---:|
| 2048 | 0 / 6 | 0 / 6 |
| 2112 | 2 / 6 | 1 / 6 |
| 6208 | 2 / 6 | 1 / 6 |

不同的行距可以命中相同次数。这个检查只能筛选几何假设，不能确定内存归属、写入者或黑屏原因。对齐值是计算参数，没有切换硬件页大小。

## 复现

在仓库根目录用 Python 3.9 以上离线核对[记录](observed.json)。工具不读取真实画面或设备日志。

```sh
python3 -B -m continuity.timing
python3 -B -m unittest discover -s tests -p test_timing.py
```

源码回放另需 `clang++` 支持 C++17。把 `src` 指向[固定提交](https://github.com/TeslaZY/iDroid/tree/b74d379072901cfa5f8cdc8b2cf8b9b194696f6a)的源码根目录。工具先检查 16 个文件的 SHA-256，在临时目录提取假服务和已审核的测试函数。两个 Linux 线程调用改为触发即中止。共通过 GPU 23 条和合成 CPU 13 条 C++ 断言、6 个上游 Python 单测，未启动 Android 或 macOS 客体。

```sh
src=/path/to/iDroid
tmp=$(mktemp -d)
python3 -B -m continuity.timing --sources "$src" --output "$tmp/report.json"
python3 -B -m continuity.timing --verify "$tmp/report.json"
```

可选的整套黑行分析需要上游依赖 NumPy。本次用临时 NumPy 2.2.6 另跑了 4 个上游测试，并逐项比对上述两种对齐结果。常规回放只调用上游的几何匹配函数，边缘由本地检查计算。

```sh
python3 -B -m continuity.timing --gray8 "$tmp/test.gray"
(cd "$src/gpu/perf" && python3 -B -m unittest test_black_rows)
for page in 4096 16384
do
  python3 -B "$src/gpu/perf/black_rows.py" 256 40 2048 2112 6208 --alignment "$page" < "$tmp/test.gray"
done
```
